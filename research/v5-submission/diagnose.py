"""Read-only aggregate diagnostics for completed DEV arms; never opens HOLDOUT."""
import argparse
import ast
from collections import Counter
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import sys
import time
import unicodedata

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.evaluator import score_single_prediction
from src.plan.run_identity import digest, file_digest
from src.plan.schema import COMPARE, FIELDS, OPS, PERIOD_KEYS, TYPES, validate
from src.plan.periods import resolve


@lru_cache(maxsize=1)
def template_catalog():
    """Only source-authored text can enter exported error templates."""
    def pattern(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value, re.escape(node.value), len(node.value)
        if isinstance(node, ast.JoinedStr):
            parts = [pattern(value) if isinstance(value, ast.Constant) else ("<value>", ".*?", 0) for value in node.values]
            return "".join(p[0] for p in parts), "".join(p[1] for p in parts), sum(p[2] for p in parts)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = pattern(node.left)
            if left:
                return left[0] + "<value>", left[1] + ".*?", left[2]
        return None
    templates = {}
    for path in sorted((ROOT / "src").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            message = None
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_req" and len(node.args) > 1:
                message = node.args[1]
            elif isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args:
                message = node.exc.args[0]
            parsed = pattern(message)
            if parsed and parsed[2] >= 4:
                label, expression, specific = parsed
                templates[label] = (specific, re.compile(expression, re.DOTALL))
    return sorted(((specific, label, regex) for label,(specific,regex) in templates.items()), reverse=True, key=lambda row: row[0])


def safe_template(error):
    for _, label, regex in template_catalog():
        if regex.fullmatch(str(error)):
            return label
    return bucket(error) + " (unmatched source template)"


def matched_plan(record, *, correct=False):
    for sample in record["samples"]:
        answer = sample.get("answer")
        if not answer:
            continue
        matches = (outcome(answer, record["gold"]) == "C" if correct else
                   score_single_prediction(answer, {**record["prediction"], "alias": []}) == 1)
        if matches and sample.get("plans") and isinstance(sample["plans"][-1], dict):
            return sample["plans"][-1]
    return {}


def shape_issues(plan, template):
    if not isinstance(plan, dict):
        return []
    nodes = [plan]
    for child in plan.get("items") or []:
        if isinstance(child, dict):
            nodes.append(child)
    issues = []
    for node in nodes:
        if template == "where must be a list" and node.get("where") is not None and not isinstance(node["where"], list):
            issues.append("where_is_" + type(node["where"]).__name__)
        if template == "bad where <value>" and isinstance(node.get("where"), list):
            for clause in node["where"]:
                if not isinstance(clause, dict):
                    issues.append("where_entry_is_" + type(clause).__name__)
                    continue
                for key in ("field", "value"):
                    if key not in clause:
                        issues.append("where_entry_missing_" + key)
                if "field" in clause and (not isinstance(clause["field"], str) or clause["field"] not in FIELDS):
                    issues.append("where_entry_unknown_field")
                if not isinstance(clause.get("op", "eq"), str) or clause.get("op", "eq") not in OPS:
                    issues.append("where_entry_unknown_operator")
        if template == "bad compare <value>" and node.get("compare") is not None:
            compare = node["compare"]
            if not isinstance(compare, dict):
                issues.append("compare_is_" + type(compare).__name__)
            elif "kind" not in compare:
                issues.append("compare_missing_kind")
            elif not isinstance(compare["kind"], str) or compare["kind"] not in COMPARE:
                issues.append("compare_unknown_kind")
        if template == "bad period <value>" and node.get("period") is not None:
            period = node["period"]
            if not isinstance(period, dict):
                issues.append("period_is_" + type(period).__name__)
            elif "kind" not in period:
                issues.append("period_missing_kind")
            elif not isinstance(period["kind"], str) or period["kind"] not in PERIOD_KEYS:
                issues.append("period_unknown_kind")
        if template == "bad type <value>" and (not isinstance(node.get("type"), str) or node["type"] not in TYPES):
            issues.append("plan_missing_type" if "type" not in node else "plan_type_is_" + type(node["type"]).__name__)
    return issues


def regression_report(before, after, outcomes_before, outcomes_after):
    result = {}
    for transition in ("C->A", "C->W"):
        records = [after[qid] for qid in before if f"{outcomes_before[qid]}->{outcomes_after[qid]}" == transition]
        templates, question_templates, reproduced, statuses = (Counter() for _ in range(4))
        differences, periods, year_policies, where_fields, arg_keys = (Counter() for _ in range(5))
        shapes, answer_types, measures, omitted_filters, omitted_units = (Counter() for _ in range(5))
        verified_explicit_year_mismatch = no_candidate = only_one_answer = 0
        for rec in records:
            seen = set()
            answers = [s["answer"] for s in rec["samples"] if s.get("answer")]
            no_candidate += not answers
            only_one_answer += len(answers) == 1
            for sample in rec["samples"]:
                statuses[sample["status"]] += 1
                raw_errors = sample.get("errors") or []
                labels = [safe_template(error) for error in raw_errors]
                templates.update(labels)
                seen.update(labels)
                for index, plan in enumerate(sample.get("plans") or []):
                    try:
                        validate(plan)
                    except (ValueError, TypeError, KeyError, IndexError) as error:
                        if index < len(raw_errors) and str(error) == raw_errors[index]:
                            label = safe_template(error)
                            reproduced[label] += 1
                            shapes.update(shape_issues(plan, label))
            question_templates.update(seen)
            if transition == "C->W":
                old, new = matched_plan(before[rec["id"]], correct=True), matched_plan(rec)
                for key in ("type", "measure", "args", "where", "period", "by", "pick", "compare", "having", "items"):
                    default = {} if key == "args" else [] if key == "where" else None
                    differences[key] += (old.get(key) or default) != (new.get(key) or default)
                answer_types[f"{rec['gold']['type']}->{rec['prediction']['type']}"] += 1
                measures[f"{old.get('measure')}->{new.get('measure')}"] += 1
                a, b = old.get("period") or {}, new.get("period") or {}
                periods[f"{a.get('kind')}->{b.get('kind')}"] += 1
                explicit = lambda p: p.get("year") is not None or isinstance(p.get("month"), str) and "-" in p["month"] or p.get("kind") in {"day", "range", "until"}
                year_policies[f"{'explicit' if explicit(a) else 'default/relative'}->{'explicit' if explicit(b) else 'default/relative'}"] += 1
                fields = lambda p: sorted({w.get("field") for w in p.get("where") or []})
                where_fields[f"{','.join(fields(old))}->{','.join(fields(new))}"] += 1
                arg_keys[f"{','.join(sorted((old.get('args') or {})))}->{','.join(sorted((new.get('args') or {})))}"] += 1
                question = "".join(c for c in unicodedata.normalize("NFD", rec["question"].lower()) if unicodedata.category(c) != "Mn")
                years = set(re.findall(r"\bnam\s+((?:19|20)\d{2})\b", question))
                years.update(re.findall(r"\b(?:thang|t)\s*(?:0?[1-9]|1[0-2])\s*[/.-]\s*((?:19|20)\d{2})\b", question))
                years.update(re.findall(r"\b((?:19|20)\d{2})-(?:0?[1-9]|1[0-2])(?:-\d{1,2})?\b", question))
                def text_present(value):
                    if not isinstance(value, str) or not value.strip():
                        return False
                    normalized = "".join(c for c in unicodedata.normalize("NFD", value.lower()) if unicodedata.category(c) != "Mn")
                    return bool(re.search(r"(?<!\w)" + re.escape(normalized) + r"(?!\w)", question))
                for clause in old.get("where") or []:
                    if clause["field"] not in fields(new) and text_present(clause.get("value")):
                        omitted_filters[clause["field"]] += 1
                for key in ("unit", "base_unit"):
                    value = (old.get("args") or {}).get(key)
                    if value != (new.get("args") or {}).get(key) and text_present(value):
                        omitted_units[key] += 1
                if len(years) == 1 and a and b:
                    try:
                        old_bounds, new_bounds = resolve(a, rec["as_of_date"]), resolve(b, rec["as_of_date"])
                        year = int(next(iter(years)))
                        verified_explicit_year_mismatch += (all(d and d.year == year for d in old_bounds)
                                                           and any(d and d.year != year for d in new_bounds))
                    except (ValueError, TypeError, KeyError):
                        pass
        result[transition] = {"questions": len(records), "sample_statuses": dict(statuses),
                              "questions_without_answer_candidate": no_candidate, "questions_with_one_answer_candidate": only_one_answer,
                              "error_template_events": dict(templates.most_common()), "questions_with_error_template": dict(question_templates.most_common()),
                              "schema_failure_events_reproduced_from_saved_plans": dict(reproduced.most_common()),
                              "reproduced_invalid_shape_instances": dict(shapes)}
        if transition == "C->W":
            result[transition].update(plan_fields_differ=dict(differences), period_kind_transitions=dict(periods),
                                      period_year_policy_transitions=dict(year_policies), where_field_set_transitions=dict(where_fields),
                                      argument_key_set_transitions=dict(arg_keys),
                                      final_answer_type_transitions=dict(answer_types), measure_transitions=dict(measures),
                                      explicitly_named_question_filter_omitted=dict(omitted_filters), explicitly_named_question_unit_omitted=dict(omitted_units),
                                      explicit_question_year_not_honored_after_control_honored=verified_explicit_year_mismatch)
    return result


def bucket(error):
    text = str(error).lower()
    for name, words in (
        ("cutoff", ("cut off", "token limit", "cutoff")),
        ("intent_contradiction", ("intent contradiction",)),
        ("source_fact_unproven", ("source fact not proven",)),
        ("rulebook_guard", ("rulebook_guard",)),
        ("normalization", ("norm_fail",)),
        ("transport", ("connection", "timeout", "ratelimit", "apiconnection", "apierror")),
        ("parse_or_schema", ("json", "schema", "unexpected", "required", "invalid", "allowed", "unknown key")),
        ("name_or_execution", ("ambiguous", "name", "no match", "empty", "unknown", "column", "sql", "execute")),
    ):
        if any(word in text for word in words):
            return name
    return "other_repair_error"


def quantile(values, p):
    values = sorted(v for v in values if type(v) in (int, float) and math.isfinite(v))
    return values[round((len(values) - 1) * p)] if values else None


def outcome(prediction, gold):
    return {1: "C", -1: "W", 0: "A"}[score_single_prediction(prediction, gold)]


def arm_report(path, outcome_store=None, detail_store=None):
    validation_path = path.with_name("dev_validation.json")
    if not validation_path.is_file():
        return None
    validation = json.loads(validation_path.read_text())
    if (validation.get("expected_questions") != 1897 or validation.get("recorded_questions") != 1897
            or any(validation.get(k) != 0 for k in ("missing", "prepare_failed", "solve_failed"))):
        return None
    manifest = json.loads(path.with_suffix(".run.json").read_text())
    if digest(validation["identity"]) != digest(manifest):
        raise ValueError("DEV validation/manifest mismatch")
    rows = {}
    with path.open() as stream:
        for line in stream:
            if not line.endswith("\n"):
                continue
            raw = json.loads(line)
            if raw.get("run_id") != manifest["run_id"]:
                raise ValueError("DEV record identity mismatch")
            row = {key: raw.get(key) for key in ("id", "question_hash", "gold", "prediction", "category", "status", "latency_s", "question", "as_of_date")}
            row["samples"] = [{key: sample.get(key) for key in ("status", "answer", "errors", "attempts", "intent_findings", "source_fact_certificates", "plans")}
                              for sample in raw.get("samples", [])]
            row["intent_extraction"] = raw.get("intent_extraction")
            rows[row["id"]] = row
    if len(rows) != 1897 or {r["question_hash"] for r in rows.values()} != set(manifest["questions"]):
        raise ValueError("DEV population mismatch")
    if detail_store is not None:
        detail_store.update(rows)
    statuses, abstentions, categories, samples, errors, findings, facts, finish = (Counter() for _ in range(8))
    sample_by_outcome = {key: Counter() for key in ("C", "W", "A")}
    errors_by_outcome = {key: Counter() for key in ("C", "W", "A")}
    templates = Counter()
    mode_usage = {}
    outcomes = Counter()
    token_keys = ("prompt_tokens", "completion_tokens", "reasoning_tokens")
    usage = {key: {"sum_known": 0, "known_calls": 0, "unknown_calls": 0} for key in token_keys}
    calls = repairs = transport_errors = cut_questions = any_correct = selector_regret = early_stop = 0
    sample_count = 0
    regret_by_outcome = Counter()
    latencies = []
    first_prompts = []
    latency_cutoffs = {"with_cutoff": [], "without_cutoff": []}
    tail_cutoffs = []
    for rec in rows.values():
        final = outcome(rec["prediction"], rec["gold"])
        if outcome_store is not None:
            outcome_store[rec["id"]] = final
        outcomes[final] += 1
        statuses[rec["status"]] += 1
        if final == "A":
            abstentions[rec["status"]] += 1
        categories[f"{rec['category']}:{final}"] += 1
        latencies.append(rec["latency_s"])
        if rec["samples"] and rec["samples"][0].get("attempts"):
            value = rec["samples"][0]["attempts"][0].get("prompt_tokens")
            if type(value) in (int, float):
                first_prompts.append(value)
        answer_pool = [s["answer"] for s in rec["samples"] if s.get("answer")]
        has_correct = any(outcome(answer, rec["gold"]) == "C" for answer in answer_pool)
        any_correct += has_correct
        selector_regret += has_correct and final != "C"
        if has_correct and final != "C":
            regret_by_outcome[final] += 1
        early_stop += len(rec["samples"]) == 2
        cut = False
        for sample in rec["samples"]:
            sample_count += 1
            samples[sample["status"]] += 1
            sample_by_outcome[final][sample["status"]] += 1
            sample_errors = [bucket(e) for e in sample.get("errors") or []]
            errors.update(sample_errors)
            errors_by_outcome[final].update(sample_errors)
            templates.update(safe_template(error) for error in sample.get("errors") or [])
            findings.update(f"{f.get('field')}:{f.get('state')}" for f in sample.get("intent_findings") or [])
            facts.update(f"{f.get('fact')}:{f.get('decision')}" for f in sample.get("source_fact_certificates") or [])
            for attempt in sample.get("attempts") or []:
                calls += 1
                repairs += attempt.get("mode") == "repair"
                transport_errors += bool(attempt.get("call_error"))
                finish[str(attempt.get("finish_reason"))] += 1
                cut |= attempt.get("finish_reason") == "length"
                mode = mode_usage.setdefault(attempt.get("mode"), {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "unknown_prompt_calls": 0, "unknown_completion_calls": 0})
                mode["calls"] += 1
                for key in ("prompt_tokens", "completion_tokens"):
                    if type(attempt.get(key)) in (int, float):
                        mode[key] += attempt[key]
                    else:
                        mode["unknown_" + key.replace("_tokens", "_calls")] += 1
                for key in token_keys:
                    value = attempt.get(key)
                    if type(value) in (int, float) and math.isfinite(value):
                        usage[key]["sum_known"] += value
                        usage[key]["known_calls"] += 1
                    else:
                        usage[key]["unknown_calls"] += 1
        cut_questions += cut
        latency_cutoffs["with_cutoff" if cut else "without_cutoff"].append(rec["latency_s"])
        tail_cutoffs.append((rec["latency_s"], cut))
        if rec["intent_extraction"] is not None:
            raise ValueError("unexpected extra model intent extraction in frozen deterministic protocol")
    if outcomes["C"] != validation["correct"] or outcomes["W"] != validation["wrong"]:
        raise ValueError("DEV recomputed outcomes differ from validation")
    return {"run_id": manifest["run_id"], "records_sha256": file_digest(path), "config": manifest["config"],
            "metrics": {key: validation.get(key) for key in ("n", "correct", "wrong", "abstained", "PA", "precision", "coverage")},
            "outcomes": dict(outcomes), "terminal_statuses": dict(statuses), "abstention_statuses": dict(abstentions),
            "question_category_outcomes": dict(categories), "sample_statuses": dict(samples), "repair_error_buckets": dict(errors),
            "sanitized_error_template_events": dict(templates.most_common()),
            "sample_statuses_by_outcome": {key: dict(value) for key,value in sample_by_outcome.items()},
            "repair_error_buckets_by_outcome": {key: dict(value) for key,value in errors_by_outcome.items()},
            "intent_findings": dict(findings), "source_fact_certificates": dict(facts),
            "candidate_pool": {"questions_with_correct_candidate": any_correct, "selector_regret_questions": selector_regret,
                               "selector_regret_by_outcome": dict(regret_by_outcome)},
            "runtime": {"planner_calls": calls, "repair_calls": repairs, "actual_samples": sample_count,
                        "two_sample_early_stops": early_stop, "call_errors": transport_errors, "finish_reasons": dict(finish),
                        "questions_with_token_cutoff": cut_questions, "usage": usage,
                        "usage_by_mode": mode_usage,
                        "first_sample_initial_prompt_tokens": {"questions_known": len(first_prompts), "sum": sum(first_prompts),
                                                               "mean": sum(first_prompts) / len(first_prompts) if first_prompts else None},
                        "latency_p50_s": quantile(latencies, .5), "latency_p95_s": quantile(latencies, .95),
                        "latency_max_s": quantile(latencies, 1),
                        "latency_by_cutoff": {key: {"questions": len(values), "p50_s": quantile(values, .5),
                                                   "p95_s": quantile(values, .95), "max_s": quantile(values, 1)}
                                               for key,values in latency_cutoffs.items()},
                        "slowest_ten_questions_with_cutoff": sum(cut for _,cut in sorted(tail_cutoffs, reverse=True)[:10])}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/v5-submission")
    args = parser.parse_args()
    reports, pending, paired_outcomes, details = {}, [], {}, {}
    for path in sorted((args.output_dir / "dev-study").glob("*/*/dev.jsonl")):
        arm = path.parent.parent.name
        arm_outcomes = {}
        arm_details = {}
        report = arm_report(path, arm_outcomes, arm_details)
        if report is None:
            pending.append(arm)
        elif arm in reports:
            raise ValueError("multiple completed identities for one DEV arm")
        else:
            reports[arm] = report
            paired_outcomes[arm] = arm_outcomes
            details[arm] = arm_details
    transitions = {}
    if "control" in paired_outcomes:
        before = paired_outcomes["control"]
        for arm, after in paired_outcomes.items():
            if arm == "control":
                continue
            if before.keys() != after.keys():
                raise ValueError("paired DEV question IDs differ")
            counts = Counter(f"{before[qid]}->{after[qid]}" for qid in before)
            net = lambda row: row["metrics"]["correct"] - row["metrics"]["wrong"]
            transitions[arm] = {"transitions": dict(counts), "net_points_vs_control": net(reports[arm]) - net(reports["control"]),
                                "regression_diagnosis": regression_report(details["control"], details[arm], before, after)}
    payload = {"generated_at": time.time(), "diagnostic_script_sha256": file_digest(Path(__file__)),
               "scope": "completed DEV arms only; no HOLDOUT read; error buckets are lexical diagnostics",
               "arms": reports, "paired_vs_control": transitions, "pending": pending}
    destination = args.output_dir / "dev-diagnostics.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")
    temporary.replace(destination)
    print(json.dumps(payload, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
