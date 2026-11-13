"""One question -> N seeded LLM samples (plan + bounded repair rounds) -> typed answer, in the old runner's record shape."""
import hashlib
import json
import threading
import time
import zlib
from dataclasses import dataclass
from pathlib import Path

from duckdb import Error as DuckDBError

from src.agent.answers import coerce_answer
from src.agent.grounding import Grounder
from src.agent.runner import question_category
from src.plan import periods
from src.plan.compiler import ExecError, Unanswerable
from src.plan.engine import evaluate
from src.plan.examples import ExamplePool
from src.plan.intent import check_intent, extraction_messages, question_evidence, source_plan, unknown_contract, validate_evidence, walk_plans
from src.plan.json_schema import CORE_BY, surface_fields, surface_measures, build_decoder_json_schema, validate_surface
from src.plan.names import NameIndex
from src.plan.prompt import build_messages, extract_plan, profile_for_surface, repair_message, repair_context_message, repair_diagnostic
from src.plan.rules import approved_ranking_criteria, enabled_comparisons, enabled_fields, enabled_measures
from src.plan.schema import validate
from src.plan.semantic import Semantic, load_semantic
from src.plan.vote import decide
from src.plan.source_facts import FACTS, RATING_FACTS, REASON_FACTS, requested_source_facts, verify_source_fact
from src.plan.scope import check_scope

REPAIRABLE = (ValueError, TypeError, KeyError, IndexError, ExecError)


@dataclass
class PlanConfig:
    n_samples: int = 3
    temperature: float = 0.6
    thinking: bool = True
    max_tokens: int = 4096
    max_repairs: int = 2
    n_examples: int = 2
    early_stop: bool = True
    extended_tools: bool = False
    cutoff_recovery: str = "legacy"
    retrieval: str = "lexical"
    intent_checks: bool = False
    intent_source: str = "deterministic"
    structured_output: bool = False
    source_fact_checks: bool = False
    tool_docs: str = "legacy"
    value_hints: bool = False
    allowed_example_businesses: tuple[str, ...] | None = None
    repair_context: bool = False
    repair_source_inspection: bool = False
    thinking_token_budget: int | None = None

    def __post_init__(self):
        if self.thinking_token_budget is not None and (
                type(self.thinking_token_budget) is not int or self.thinking_token_budget < 0 or self.thinking is not True
                or type(self.max_tokens) is not int or self.thinking_token_budget >= self.max_tokens):
            raise ValueError("thinking_token_budget requires thinking=True and an integer between zero and max_tokens-1")
        for field, choices in (("cutoff_recovery", {"legacy", "short", "larger"}),
                               ("retrieval", {"lexical", "intent"}), ("intent_source", {"deterministic", "model"}),
                               ("tool_docs", {"legacy", "compact"})):
            if getattr(self, field) not in choices:
                raise ValueError(f"invalid {field}")
        if not isinstance(self.max_repairs, int) or not 0 <= self.max_repairs <= 2:
            raise ValueError("max_repairs must be between zero and two")
        if type(self.repair_context) is not bool:
            raise ValueError("repair_context must be a boolean")
        if type(self.repair_source_inspection) is not bool or self.repair_source_inspection and (
                self.repair_context is not True or self.intent_checks is not True or self.source_fact_checks is not True
                or self.intent_source != "deterministic" or type(self.max_repairs) is not int or self.max_repairs < 1):
            raise ValueError("repair_source_inspection requires scoped repair, deterministic intent/source checks and a repair")
        if self.allowed_example_businesses is not None:
            if not isinstance(self.allowed_example_businesses, (tuple, list)) or not all(
                    isinstance(b, str) for b in self.allowed_example_businesses):
                raise ValueError("allowed_example_businesses must be a sorted sequence or null")
            self.allowed_example_businesses = tuple(sorted(set(self.allowed_example_businesses)))


def _err(e: Exception) -> str:
    return str(e) if isinstance(e, (ValueError, ExecError)) and str(e) else f"{type(e).__name__}: {e}"


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _attempt(index, mode, messages, thinking, max_tokens, temperature, structured):
    return {"attempt_index": index, "mode": mode, "thinking": thinking, "requested_max_tokens": max_tokens,
            "temperature": temperature, "output_mode": "json_schema" if structured else "fenced",
            "message_hash": _hash(messages), "finish_reason": None, "prompt_tokens": None,
            "completion_tokens": None, "reasoning_tokens": None, "latency_s": None, "call_error": None,
            "request_id": None, "plan_hash": None, "intent_findings": []}


def _usage(attempt, reply):
    for field in ("finish_reason", "prompt_tokens", "completion_tokens", "reasoning_tokens", "latency_s", "request_id"):
        attempt[field] = reply.get(field)


def _bounded_source_message(llm, base, legacy, proposed, max_tokens, thinking, detail):
    """Use existing transport only; an unavailable counter leaves repair unchanged."""
    if proposed == legacy:
        detail['status'] = 'payload_omitted'
        return legacy
    counts = []; started = time.monotonic()
    try:
        for message in (legacy, proposed):
            detail['token_counter_calls'] += 1
            value = llm.context_budget(base + [message], max_tokens, thinking=thinking, request_timeout=2.0)
            if not isinstance(value, dict) or any(type(value.get(k)) is not int for k in ('input_tokens', 'max_model_len', 'max_tokens')) \
                    or value['input_tokens'] < 0 or value['max_model_len'] <= 0:
                detail['status'] = 'counter_invalid'
                return legacy
            counts.append(value)
        before, after = counts
        added = after['input_tokens'] - before['input_tokens']
        if before['max_model_len'] != after['max_model_len']:
            detail['status'] = 'counter_invalid'
        elif not 0 <= added <= 512 or any(v['max_tokens'] != max_tokens or v['input_tokens'] + max_tokens > v['max_model_len'] for v in counts):
            detail['status'] = 'token_limit'
        else:
            detail.update(status='attached', added_tokens=added)
            return proposed
    except Exception:
        detail['status'] = 'counter_failed'
    finally:
        detail['counter_time_s'] = round(time.monotonic() - started, 6)
    return legacy


class PlanPipeline:
    def __init__(self, split_dir: Path, db_paths: dict, sem_dir: Path, llm, examples: ExamplePool, metadata_dir: Path | None = None):
        self.split_dir, self.db_paths, self.sem_dir = Path(split_dir), db_paths, Path(sem_dir)
        self.llm, self.examples = llm, examples
        self.metadata_dir = Path(metadata_dir) if metadata_dir else None
        self.rulebook = (self.split_dir / "rulebook.md").read_text(encoding="utf-8")
        # the shop's own data decides availability in the engine; the prompt shows every rulebook-enabled measure
        self.enabled = enabled_measures(self.rulebook)
        self.comparisons = enabled_comparisons(self.rulebook)
        self.cal = periods.load_calendar(str(self.split_dir / "calendar.csv"))
        self._sems: dict[str, tuple[Semantic, NameIndex]] = {}
        self._grounders: dict[str, Grounder] = {}
        self._lock = threading.Lock()

    def _sem_names(self, biz: str):
        with self._lock:
            if biz not in self._sems:
                sem = load_semantic(self.sem_dir, biz)
                self._sems[biz] = (sem, NameIndex.from_semantic(sem) if sem.status == "ok" else None)
            return self._sems[biz]

    def semantic(self, biz: str) -> Semantic:
        return self._sem_names(biz)[0]

    def candidates(self, q: dict) -> list[dict]:
        biz = q["business_id"]
        if biz not in self.db_paths:
            return []
        with self._lock:
            if biz not in self._grounders:
                self._grounders[biz] = Grounder.from_db(self.db_paths[biz])
            grounder = self._grounders[biz]
        return grounder.find([q["question"]])

    def _intent(self, q, cfg):
        sem, names = self._sem_names(q["business_id"])
        if not (cfg.intent_checks or cfg.retrieval == "intent") or not enabled_measures(self.rulebook, sem.profile):
            return None, None
        enabled = surface_measures(enabled_measures(self.rulebook, sem.profile), sem.profile, cfg.extended_tools)
        rankings = {label: plan for label, plan in approved_ranking_criteria(self.rulebook).items() if plan["measure"] in enabled}
        deterministic = question_evidence(q["question"], names, sem.profile, as_of=q["as_of_date"], calendar=self.cal,
                                          shift_policy="pct_vs" in self.comparisons, ranking_criteria=rankings)
        if cfg.intent_source == "deterministic" or sem.status != "ok":
            return deterministic, None
        fields = enabled_fields(self.rulebook, sem.profile) & surface_fields(sem.profile, cfg.extended_tools)
        visible = profile_for_surface(sem.profile, fields=fields, extended_tools=cfg.extended_tools)
        messages = extraction_messages(q["question"], q["as_of_date"], visible)
        if not cfg.extended_tools:
            payload = json.loads(messages[1]["content"])
            payload["measures"] = sorted(surface_measures(payload["measures"], sem.profile))
            payload["groupings"] = sorted(set(payload["groupings"]) & CORE_BY)
            messages[1]["content"] = json.dumps(payload, ensure_ascii=False)
        telemetry = _attempt(0, "intent_extraction", messages, False, 1024, 0, False)
        telemetry["output_mode"] = "bare_json"
        try:
            reply = self.llm.chat(messages, temperature=0, max_tokens=1024, thinking=False)
            _usage(telemetry, reply)
            if reply.get("finish_reason") == "length":
                raise ValueError("intent extraction cut off")
            raw = extract_plan(reply["content"], structured_output=True)
            contract = validate_evidence(q["question"], raw, origin="model", profile=sem.profile, names=names,
                                         as_of=q["as_of_date"], calendar=self.cal,
                                         shift_policy="pct_vs" in self.comparisons, ranking_criteria=rankings)
            # Entity roles can only come from the independently bound source slice.
            contract["fields"]["entities"] = deterministic["fields"]["entities"]
            return contract, telemetry
        except Exception as e:
            telemetry["call_error"] = f"{type(e).__name__}: {e}"
            return unknown_contract("model"), telemetry

    def run_sample(self, q: dict, i: int, cfg: PlanConfig, candidates: list[dict] | None = None,
                   *, intent=None, source_inspection=None) -> dict:
        seed = zlib.crc32(f"{q['id']}|{i}".encode())
        rec = {"i": i, "seed": seed, "status": "failed", "answer": None, "plans": [], "errors": [], "sql": [],
               "messages": [], "llm_time_s": 0.0, "completion_tokens": 0, "attempts": [], "intent_findings": [],
               "example_audit": [], "source_fact_certificates": [], "scope_findings": [], "token_accounting_complete": True}
        sem, names = self._sem_names(q["business_id"])
        if sem.status != "ok":
            rec["errors"].append("norm_fail")
            return rec
        enabled = surface_measures(enabled_measures(self.rulebook, sem.profile), sem.profile, cfg.extended_tools)
        fields = enabled_fields(self.rulebook, sem.profile) & surface_fields(sem.profile, cfg.extended_tools)
        if not enabled:
            rec["status"] = "guarded"
            rec["errors"].append("rulebook_guard")
            return rec
        if intent is None and (cfg.intent_checks or cfg.retrieval == "intent"):
            intent, rec["intent_extraction"] = self._intent(q, cfg)
        deterministic_intent = question_evidence(q["question"], names, sem.profile,
            as_of=q["as_of_date"], calendar=self.cal, shift_policy="pct_vs" in self.comparisons,
            ranking_criteria={label: plan for label, plan in approved_ranking_criteria(self.rulebook).items()
                              if plan["measure"] in enabled}) if cfg.intent_checks else None
        if candidates is None:
            candidates = self.candidates(q)
        examples = self.examples.pick(q["question"], q["business_id"], cfg.n_examples, enabled,
                                      candidates=candidates, comparisons=self.comparisons, policy=cfg.retrieval,
                                      intent=intent, allowed_businesses=cfg.allowed_example_businesses, audit=rec["example_audit"],
                                      fields=fields, extended_tools=cfg.extended_tools, profile=sem.profile)
        base_messages = build_messages(q["question"], q["as_of_date"], sem, enabled, candidates, examples,
                                       self.comparisons, structured_output=cfg.structured_output, fields=fields,
                                       extended_tools=cfg.extended_tools, tool_docs=cfg.tool_docs,
                                       source_fact_checks=cfg.source_fact_checks, intent=deterministic_intent,
                                       ranking_criteria=approved_ranking_criteria(self.rulebook) if cfg.tool_docs == "compact" else None)
        messages = base_messages
        response_format = None
        if cfg.structured_output:
            response_format = {"type": "json_schema", "json_schema": {"name": "plan_v4", "schema":
                build_decoder_json_schema(enabled, self.comparisons, extended_tools=cfg.extended_tools, fields=fields,
                                          profile=sem.profile, source_fact_checks=cfg.source_fact_checks)}}
        rec["messages"] = messages
        mode, thinking, max_tokens = "initial", cfg.thinking, cfg.max_tokens
        recovery_used, budget = False, None
        last_validated_plan=None
        feedback_enabled = cfg.repair_context and cfg.intent_checks
        repair_errors, last_parsed_plan, last_parsed_attempt = [], None, None
        for attempt in range(cfg.max_repairs + 1):
            telemetry = _attempt(attempt, mode, messages, thinking, max_tokens, cfg.temperature, cfg.structured_output)
            telemetry.update({"sample_index": i, "seed": seed, "schema_hash": _hash(response_format) if response_format else None,
                              "context_budget": budget, "cutoff_recovery": cfg.cutoff_recovery})
            rec["attempts"].append(telemetry)
            kwargs = dict(temperature=cfg.temperature, max_tokens=max_tokens, thinking=thinking, seed=seed)
            if cfg.thinking_token_budget is not None:
                telemetry["thinking_token_budget"] = cfg.thinking_token_budget if thinking else None
            if response_format is not None:
                kwargs["response_format"] = response_format
            try:
                if cfg.thinking_token_budget is not None and thinking:
                    if cfg.thinking_token_budget >= max_tokens:
                        raise ValueError("thinking_token_budget must be less than effective max_tokens")
                    kwargs["thinking_token_budget"] = cfg.thinking_token_budget
                reply = self.llm.chat(messages, **kwargs)
            except Exception as e:
                telemetry["call_error"] = f"{type(e).__name__}: {e}"
                rec["token_accounting_complete"] = False
                rec["status"] = "llm_error"
                rec["errors"].append(telemetry["call_error"])
                return rec
            _usage(telemetry, reply)
            if reply.get("completion_tokens") is None or reply.get("prompt_tokens") is None:
                rec["token_accounting_complete"] = False
            rec["llm_time_s"] = round(rec["llm_time_s"] + (reply.get("latency_s") or 0), 3)
            rec["completion_tokens"] += reply.get("completion_tokens") or 0
            content = reply["content"]
            plan, trace = None, []
            failure_stage = "cutoff"
            try:
                if reply.get("finish_reason") == "length":
                    raise ValueError("the reply was cut off at the token limit; answer with a shorter reasoning and one complete ```json block"
                                     if not cfg.structured_output else "the reply was cut off at the token limit; return one complete bare JSON object")
                failure_stage = "parse"
                plan = extract_plan(content, structured_output=cfg.structured_output)
                if feedback_enabled:
                    last_parsed_plan, last_parsed_attempt = plan, attempt
                failure_stage = "schema"
                validate(plan, enabled, self.comparisons, fields=fields)
                failure_stage = "surface"
                validate_surface(plan, cfg.extended_tools, profile=sem.profile)
                previous_plan,last_validated_plan=last_validated_plan,plan
                telemetry["plan_hash"] = _hash(plan)
                # A standalone bounded request needs independent original-question/source proof.
                if plan["type"] == "unanswerable" and cfg.source_fact_checks:
                    failure_stage = "source"
                    if set(plan) != {"type", "fact"} or not isinstance(plan.get("fact"), str) or plan["fact"] not in FACTS:
                        raise ValueError("unanswerable requires only type and a supported fact")
                    readme_path = self.split_dir / "data" / q["business_id"] / "README.md"
                    try:
                        readme_text = readme_path.read_text(encoding="utf-8")
                    except (OSError, UnicodeError):
                        readme_text = ""
                    certificate = verify_source_fact(q["question"], plan["fact"],
                        db_path=self.db_paths.get(q["business_id"]), readme_text=readme_text, profile=sem.profile)
                    rec["source_fact_certificates"].append(certificate)
                    telemetry["source_fact_certificate"] = certificate
                    if certificate["decision"] != "absent":
                        raise ValueError("source fact not proven absent: " + certificate["reason"])
                    answer, error = coerce_answer("unanswerable", "Source does not record " + plan["fact"])
                    if error:
                        raise ExecError(error)
                    rec["plans"].append(plan)
                    rec["answer"], rec["status"] = answer, "answered"
                    return rec
                # Nested model abstention and unsupported requests remain non-answers.
                if any(leaf["type"] in {"unsupported", "unanswerable"} for _, leaf in walk_plans(plan)):
                    rec["plans"].append(plan)
                    rec["status"] = "unsupported"
                    return rec
                if cfg.intent_checks and intent is not None:
                    failure_stage = "intent"
                    findings = [dict(f, origin=intent.get("origin")) for f in check_intent(plan, intent,
                        as_of=q["as_of_date"], calendar=self.cal)]
                    # Keep model hypotheses for audit, but independently enforce the original
                    # question on every repair. Extraction failure cannot erase these facts.
                    if intent != deterministic_intent:
                        findings += [dict(f, origin="deterministic") for f in check_intent(plan, deterministic_intent,
                            as_of=q["as_of_date"], calendar=self.cal)]
                    telemetry["intent_findings"] = findings
                    rec["intent_findings"].extend(findings)
                    # Blind same-model interpretations are hypotheses, never independent proof.
                    conflicts = [f for f in findings if f["state"] == "contradiction" and
                                 (f.get("origin") != "model" or f["field"] == "entities")]
                    if conflicts:
                        if attempt == cfg.max_repairs:
                            rec["status"] = "intent_conflict"
                        raise ValueError("intent contradiction: " + json.dumps(conflicts, ensure_ascii=False))
                    failure_stage = "scope"
                    scope=check_scope(plan,q['question'],names,previous=previous_plan,
                                      deterministic_intent=deterministic_intent)
                    telemetry['scope_findings']=scope
                    rec['scope_findings'].extend(scope)
                    if scope:
                        if attempt==cfg.max_repairs:rec['status']='scope_conflict'
                        raise ValueError('scope contradiction: '+json.dumps(scope,ensure_ascii=False))
                if cfg.source_fact_checks:
                    certificates = self._source_preflight(q)
                    required = [c for c in certificates if c.get("fact") in RATING_FACTS | REASON_FACTS
                                and c.get("question_matches") is True]
                    operations = [{"path": path, "measure": leaf["measure"]}
                                  for path, leaf in walk_plans(plan) if "measure" in leaf]
                    # Raw presence cannot make a quantitative proxy consume a
                    # required rating or reason that the query language cannot select.
                    if required and operations:
                        failure_stage = "source"
                        rec["source_fact_certificates"].extend(c for c in required if c not in rec["source_fact_certificates"])
                        finding = {"required_facts": sorted({c["fact"] for c in required}),
                                   "selected_operations": operations, "decision": (
                                       "missing_rating_dependency" if all(c["fact"] in RATING_FACTS for c in required)
                                       else "missing_reason_dependency")}
                        telemetry["source_requirement_findings"] = [finding]
                        raise ExecError("quantitative plan does not consume the original source requirement: "
                                        + json.dumps(finding, ensure_ascii=False))
                failure_stage = "execute"
                try:
                    answer = evaluate(plan, sem, names, q["as_of_date"], self.cal, trace)
                except Unanswerable as e:
                    answer, err = coerce_answer("unanswerable", str(e))
                    if err:
                        raise ExecError(err)
                if cfg.source_fact_checks and answer["type"] == "unanswerable":
                    failure_stage = "source"
                    certificates = self._source_preflight(q)
                    rec["source_fact_certificates"].extend(certificates)
                    telemetry["source_fact_certificates"] = certificates
                    if not any(c.get("decision") == "absent" for c in certificates):
                        raise ExecError("executor unanswerable needs original-question source absence proof: "
                                        + answer.get("reason", ""))
                rec["sql"].extend(trace)
                rec["plans"].append(plan)
                rec["answer"], rec["status"] = answer, "answered"
                return rec
            except REPAIRABLE as e:
                rec["sql"].extend(trace)
                rec["plans"].append(plan)
                rec["errors"].append(_err(e))
                telemetry["repair_error"] = _err(e)
                if feedback_enabled:
                    diagnostic = repair_diagnostic(failure_stage, _err(e), plan, attempt_index=attempt)
                    repair_errors.append(diagnostic)
                    repair_errors = repair_errors[-2:]
                if attempt == cfg.max_repairs:
                    break
                mode, thinking, max_tokens, budget = "repair", cfg.thinking, cfg.max_tokens, None
                if reply.get("finish_reason") == "length" and not recovery_used and cfg.cutoff_recovery != "legacy":
                    recovery_used = True
                    form = "one bare JSON object" if cfg.structured_output else "one complete ```json block"
                    fresh = base_messages + [{"role": "user", "content": f"Return a concise complete plan in {form}."}]
                    if cfg.cutoff_recovery == "short":
                        messages, mode, thinking, max_tokens = fresh, "cutoff_fresh", False, 1024
                        rec["messages"] = messages
                        continue
                    try:
                        budget = self.llm.context_budget(fresh, 8192, thinking=True)
                        fits = (type(budget.get("input_tokens")) is int and type(budget.get("max_model_len")) is int
                                and budget["input_tokens"] >= 0 and budget["input_tokens"] + 8192 <= budget["max_model_len"]
                                and budget.get("max_tokens") == 8192)
                    except Exception as context_error:
                        budget = {"error": f"{type(context_error).__name__}: {context_error}"}
                        fits = False
                    telemetry["large_recovery_context"] = budget
                    if fits:
                        messages, mode, thinking, max_tokens = fresh, "cutoff_fresh", True, 8192
                        rec["messages"] = messages
                        continue
                    rec["errors"].append("cutoff_large_skipped_context")
                    budget = None
                hint = names.repair_hint(_err(e)) if cfg.value_hints else ""
                if hint:
                    telemetry["value_hint"] = hint
                error=_err(e) + ("\n" + hint if hint else "")
                if feedback_enabled:
                    message = repair_context_message(repair_errors, last_parsed_plan,
                        candidate_attempt=last_parsed_attempt, structured_output=cfg.structured_output)
                    if cfg.repair_source_inspection and failure_stage in {'scope', 'source', 'execute'} and diagnostic['candidate_sha256']:
                        detail = {'eligible': True, 'status': 'unbound', 'token_counter_calls': 0, 'added_tokens': 0, 'counter_time_s': 0.0}
                        telemetry['source_inspection'] = detail
                        if source_inspection is not None:
                            from src.plan.source_inspection import QuestionInspection
                            biz = q['business_id']; db = self.db_paths.get(biz)
                            bound = isinstance(source_inspection, QuestionInspection) and db is not None and source_inspection.bound_to(q,
                                business_root=self.split_dir/'data'/biz, db_meta_path=Path(db).with_suffix('.meta.json'),
                                semantic_meta_path=self.sem_dir/(biz+'.semantic.json'))
                            if not bound:
                                detail['status'] = 'foreign_binding'
                                source_inspection = None
                        if source_inspection is not None:
                            spent = source_inspection.report['spent']
                            origin = {"sample_index": i, "attempt_index": attempt, "stage": failure_stage,
                                      "candidate_sha256": diagnostic['candidate_sha256']}
                            batch = source_inspection.collect(q, deterministic_intent=deterministic_intent, origin=origin)
                            detail['status'] = 'already_spent' if spent else source_inspection.report['status']
                            if batch is not None:
                                proposed = repair_context_message(repair_errors, last_parsed_plan,
                                    candidate_attempt=last_parsed_attempt, structured_output=cfg.structured_output,
                                    source_observations=batch, question=q, sample_index=i)
                                message = _bounded_source_message(self.llm, base_messages, message, proposed, max_tokens, thinking, detail)
                    messages = base_messages + [message]
                elif cfg.intent_checks:
                    # Earlier failed model text is not evidence for a new scope.
                    messages=base_messages+[repair_message(error,structured_output=cfg.structured_output,
                        question=q['question'],as_of=q['as_of_date'])]
                else:
                    messages = messages + [{"role": "assistant", "content": content},
                                           repair_message(error, structured_output=cfg.structured_output)]
                rec["messages"] = messages
        return rec

    def _source_preflight(self, q):
        certificates, fact = [], None
        try:
            facts = requested_source_facts(q["question"])
            if not facts:
                return certificates
            fact = facts[0]
            sem = self.semantic(q["business_id"])
            db_path = self.db_paths.get(q["business_id"])
            if sem.status != "ok" or not db_path or not Path(db_path).is_file():
                reason = "normalization_not_ok" if sem.status != "ok" else "missing_source_db"
                return [{"fact": requested, "decision": "unknown", "reason": reason} for requested in facts]
            readme = (self.split_dir / "data" / q["business_id"] / "README.md").read_text(encoding="utf-8")
            for fact in facts:
                try:
                    certificate = verify_source_fact(q["question"], fact, db_path=db_path,
                                                     readme_text=readme, profile=sem.profile)
                    if not isinstance(certificate, dict):
                        raise ValueError("source verifier returned a malformed certificate")
                except Exception as error:
                    certificate = {"fact": fact, "decision": "unknown", "reason": "preflight_error",
                                   "error": f"{type(error).__name__}: {error}"}
                certificates.append(certificate)
                if certificate.get("decision") == "absent":
                    break
        except Exception as error:
            certificates.append({"fact": fact, "decision": "unknown", "reason": "preflight_error",
                                 "error": f"{type(error).__name__}: {error}"})
        return certificates

    def _execute_source_plan(self, q, cfg, intent, certificates):
        sem, names = self._sem_names(q["business_id"])
        if sem.status != "ok":
            return None
        plan = source_plan(q["question"], names, intent)
        if plan is None:
            return None
        facts = {predicate["field"] for _, leaf in walk_plans(plan) for predicate in leaf.get("where", ())}
        verified_facts = facts & {"channel", "payment_method"}
        if any(c.get("decision") != "present" or c.get("fact") not in verified_facts for c in certificates):
            return None
        result = {"plan": plan, "sql": []}
        try:
            enabled = surface_measures(enabled_measures(self.rulebook, sem.profile), sem.profile, cfg.extended_tools)
            fields = enabled_fields(self.rulebook, sem.profile) & surface_fields(sem.profile, cfg.extended_tools)
            validate(plan, enabled, self.comparisons, fields=fields)
            validate_surface(plan, cfg.extended_tools, profile=sem.profile)
            findings = check_intent(plan, intent, as_of=q["as_of_date"], calendar=self.cal)
            if any(f["state"] == "contradiction" for f in findings):
                raise ExecError("source plan contradicts the question contract")
            if check_scope(plan, q["question"], names, deterministic_intent=intent):
                raise ExecError("source plan contradicts the original scope")
            answer = evaluate(plan, sem, names, q["as_of_date"], self.cal, result["sql"])
            if answer["type"] != plan["type"]:
                raise ExecError("source plan returned a different answer type")
            if answer["type"] == "list":
                expected_length = len(plan["items"]) if "items" in plan else plan["pick"]["k"]
                if len(answer["answer"]) != expected_length:
                    raise ExecError("source plan returned a different number of list entries")
            result["answer"] = answer
        except (*REPAIRABLE, DuckDBError) as error:
            result["error"] = _err(error)
        return result

    def solve(self, q: dict, cfg: PlanConfig, enc: dict, n_samples: int, temperature2: float) -> dict:
        t0 = time.time()
        inspection = None
        if cfg.repair_source_inspection and q.get('business_id') in self.db_paths:
            from src.plan.source_inspection import QuestionInspection
            biz = q['business_id']
            try:
                inspection = QuestionInspection(q, business_root=self.split_dir/'data'/biz,
                    db_meta_path=Path(self.db_paths[biz]).with_suffix('.meta.json'),
                    semantic_meta_path=self.sem_dir/(biz+'.semantic.json'))
            except Exception:
                pass
        certificates = self._source_preflight(q) if cfg.source_fact_checks else []
        intent, extraction, cands, samples, direct = None, None, [], [], None
        if any(c.get("decision") == "absent" for c in certificates):
            pred, reason = {"type": "unanswerable"}, "source_verified"
        else:
            intent, extraction = self._intent(q, cfg)
            if cfg.source_fact_checks and cfg.intent_checks and cfg.intent_source == "deterministic":
                direct = self._execute_source_plan(q, cfg, intent, certificates)
            if direct and "answer" in direct:
                pred, reason = direct["answer"], "source_plan"
            else:
                cands = self.candidates(q)
                for i in range(n_samples):
                    if cfg.repair_source_inspection:
                        samples.append(self.run_sample(q, i, cfg, cands, intent=intent, source_inspection=inspection))
                    else:
                        samples.append(self.run_sample(q, i, cfg, cands, intent=intent))
                    if cfg.early_stop and n_samples == 3 and len(samples) == 2:
                        # With no answer yet, one remaining sample cannot meet the two-answer quorum.
                        if not any(s.get("answer") is not None for s in samples) or \
                                decide(samples, self.semantic(q["business_id"]).status)[0] is not None:
                            break
                pred, reason = decide(samples, self.semantic(q["business_id"]).status)
        features = {
            "exec_failure": pred is None and reason in ("all_failed", "norm_fail"),
            "invalid": False,
            "empty_result": False,
            "disagree": reason == "no_agreement",
            "enc_min_conf": 1.0,
            "zero_answer": bool(pred and pred["type"] in ("number", "percent") and pred["answer"] == 0),
        }
        inspection_report = {}
        if cfg.repair_source_inspection:
            details = [a['source_inspection'] for s in samples for a in s['attempts'] if 'source_inspection' in a]
            inspection_report = {'source_inspection': {
                **(inspection.report if inspection is not None else {'spent': False, 'status': 'unbound'}),
                'eligible_failures': len(details), 'collection_attempts': int(inspection is not None and inspection.report['spent']),
                'attached_batches': sum(d['status'] == 'attached' for d in details),
                'token_counter_calls': sum(d['token_counter_calls'] for d in details),
                'token_counter_time_s': round(sum(d['counter_time_s'] for d in details), 6),
                'added_tokens': sum(d['added_tokens'] for d in details)}}
        return {
            "id": q["id"],
            "business_id": q["business_id"],
            "as_of_date": q["as_of_date"],
            "question": q["question"],
            "question_normalized": None,
            "category": question_category(q["question"]),
            "encoder": {},
            "entities": cands,
            "links": [],
            "prediction": pred,
            "status": reason,
            "features": features,
            "samples": samples,
            "intent": intent,
            "intent_extraction": extraction,
            "source_fact_certificates": certificates,
            **({"source_plan": direct} if direct is not None else {}),
            "latency_s": round(time.time() - t0, 2),
            **inspection_report,
        }
