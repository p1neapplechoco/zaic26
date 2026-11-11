"""Native fictional-source certification; no model, gold, or production writes."""
from copy import deepcopy
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path

import pandas as pd

from src.agent.data_layer import build_business_db
from src.plan.engine import evaluate
from src.plan.examples import ExamplePool
from src.plan.intent import check_intent, question_evidence
from src.plan.json_schema import surface_fields, surface_measures, validate_surface
from src.plan.names import NameIndex
from src.plan.prompt import profile_for_surface
from src.plan.rules import enabled_comparisons, enabled_fields, enabled_measures
from src.plan.schema import validate
from src.plan.semantic import build_semantic

ROOT = Path(__file__).resolve().parents[3]
POLICY_PATH = ROOT / "data/public_test/rulebook.md"
ORIGIN = "provided_public_policy_fictional_source"


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def digest(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def has_answer_fields(value):
    if isinstance(value, dict):
        return bool(set(value) & {"answer", "gold", "prediction", "expected_answer", "sql_results"}) or any(has_answer_fields(v) for v in value.values())
    return isinstance(value, list) and any(has_answer_fields(v) for v in value)


def source_digest(world):
    return digest({key: world[key] for key in ("id", "tables", "readme", "calendar_start", "calendar_end")})


def request_digest(case):
    return digest({key: case.get(key) for key in ("question", "as_of_date", "request_spec", "reference_scope", "semantics")})


def seal_request(case, spec):
    """Pin the curated request and independently authored semantic slots."""
    case = deepcopy(case)
    case["request_spec"] = deepcopy(spec)
    case["authored_request_sha256"] = request_digest(case)
    return case


def check_request_spec(case):
    spec = case.get("request_spec")
    if not spec or case.get("authored_request_sha256") != request_digest(case):
        raise ValueError("authored request or semantic constraints changed without review")
    question = case["question"].casefold()
    for mention in spec.get("mentions", []):
        if mention.casefold() not in question:
            raise ValueError("required request identity/phrase missing: " + mention)
    position = 0
    for mention in spec.get("ordered_mentions", []):
        start = question.find(mention.casefold(), position)
        if start < 0 or question.count(mention.casefold()) != 1:
            raise ValueError("ordered request operands missing, repeated, or reversed")
        position = start + len(mention)
    plan = case["plan"]
    if plan["type"] != spec["type"]:
        raise ValueError("request output type mismatch")
    leaves = plan.get("items", [plan])
    if len(leaves) != len(spec["measures"]) or any("items" in leaf for leaf in leaves):
        raise ValueError("request clause count or nesting mismatch")
    filters = lambda values: sorted(encoded({"op": "eq", **value}) for value in values or [])
    def comparison(value):
        value = deepcopy(value or {})
        for field in ("where", "denom_where"):
            if field in value or field == "denom_where" and value.get("kind") == "share":
                value[field] = filters(value.get(field))
        return value
    for i, leaf in enumerate(leaves):
        expected_type = spec.get("leaf_types", ["number"] * len(leaves))[i] if spec["type"] == "list" else spec["type"]
        if (leaf.get("measure") != spec["measures"][i] or leaf.get("type") != expected_type
                or leaf.get("period") != spec["periods"][i]
                or filters(leaf.get("where")) != filters(spec.get("where", [[]] * len(leaves))[i])
                or (leaf.get("args") or {}) != spec.get("args", [{}] * len(leaves))[i]
                or comparison(leaf.get("compare")) != comparison(spec.get("compare", [{}] * len(leaves))[i])
                or any(leaf.get(key) for key in ("by", "pick", "having"))):
            raise ValueError("request measure/scope/period/operation mismatch in clause " + str(i))


def build_native(world, workdir):
    workdir = Path(workdir)
    source = workdir / "source"
    source.mkdir(parents=True, exist_ok=True)
    for name, rows in world["tables"].items():
        pd.DataFrame(rows).to_csv(source / name, index=False)
    (source / "README.md").write_text(world["readme"], encoding="utf-8")
    start, end = date.fromisoformat(world["calendar_start"]), date.fromisoformat(world["calendar_end"])
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    calendar = workdir / "calendar.csv"
    pd.DataFrame({"date": [str(day) for day in days], "weekday": [day.isoweekday() for day in days],
                  "holiday": [""] * len(days)}).to_csv(calendar, index=False)
    db = build_business_db(source, workdir / "raw", calendar)
    sem = build_semantic(world["id"], db, world["readme"], workdir / "semantic", llm=None)
    if sem.status != "ok":
        raise ValueError("source preparation: " + encoded(sem.checks))
    return sem, NameIndex.from_semantic(sem)


def check_requirements(sem, case):
    required = case["requirements"]
    for key in ("measures", "fields"):
        missing = set(required.get(key, [])) - set(sem.profile.get(key) or [])
        if missing:
            raise ValueError("missing recorded " + key + ": " + str(sorted(missing)))
    for name in required.get("capabilities", []):
        cap = (sem.profile.get("capabilities") or {}).get(name, {})
        if cap.get("status") not in {"available", "empty"}:
            raise ValueError("missing capability " + name + ": " + str(cap.get("status")))
    for key, value in required.get("profile_flags", {}).items():
        if sem.profile.get(key) != value:
            raise ValueError("missing profile flag " + key)
    if sem.profile.get("source_errors") or sem.profile.get("unmatched_declared_sources"):
        raise ValueError("source errors or unbound declared sources")
    bindings = sem.profile.get("source_bindings") or []
    if not bindings or any(not binding.get("source_identities") for binding in bindings):
        raise ValueError("source provenance incomplete")


def execute(plan, sem, names, as_of):
    policy = POLICY_PATH.read_text()
    measures = surface_measures(enabled_measures(policy, sem.profile), sem.profile, True)
    fields = enabled_fields(policy, sem.profile) & surface_fields(sem.profile, True)
    validate(plan, measures, enabled_comparisons(policy), fields=fields)
    validate_surface(plan, True, profile=sem.profile)
    value = evaluate(plan, sem, names, as_of, None)
    if value["type"] in {"unsupported", "unanswerable"}:
        raise ValueError("non-answer execution")
    return value


def retrieval_row(teacher):
    return {key: teacher[key] for key in ("business_id", "question", "as_of_date", "plan")}


def certify_case(world, case, reference, perturbations, workdir):
    certificate = {"case_id": case["id"], "family": case["family"], "business_id": world["id"],
                   "source_bundle_sha256": source_digest(world), "decision": "quarantined"}
    try:
        check_request_spec(case)
        sem, names = build_native(world, Path(workdir) / "base")
        check_requirements(sem, case)
        actual = execute(case["plan"], sem, names, case["as_of_date"])
        intent = question_evidence(case["question"], names, sem.profile, as_of=case["as_of_date"])
        if any(row["state"] == "contradiction" for row in check_intent(case["plan"], intent, as_of=case["as_of_date"])):
            raise ValueError("target contradicts independently extracted original-question facts")
        expected, witnesses = reference(case["id"], world["tables"], case["as_of_date"], scope=case.get("reference_scope"))
        if actual != expected or not witnesses:
            raise ValueError("independent raw reference mismatch or missing identity witnesses")
        if len(case.get("mutants", [])) < 2:
            raise ValueError("at least two executable wrong-plan mutants required")
        if len({digest(row["plan"]) for row in case["mutants"]}) != len(case["mutants"]):
            raise ValueError("wrong-plan mutants must have distinct plan hashes")
        mutations = []
        for mutant in case["mutants"]:
            wrong = execute(mutant["plan"], sem, names, case["as_of_date"])
            if wrong == actual:
                raise ValueError("mutant accidentally matches target: " + mutant["id"])
            mutations.append({"id": mutant["id"], "plan_sha256": digest(mutant["plan"]), "execution_sha256": digest(wrong),
                              "executable": True, "differs": True})
        variants = []
        changes = perturbations(case["id"], world["tables"], scope=case.get("reference_scope"))
        if {row["expect"] for row in changes} != {"change", "same"}:
            raise ValueError("relevant and irrelevant source perturbations required")
        for variant in changes:
            modified = {**world, "tables": variant["tables"]}
            variant_sem, variant_names = build_native(modified, Path(workdir) / variant["id"])
            check_requirements(variant_sem, case)
            result = execute(case["plan"], variant_sem, variant_names, case["as_of_date"])
            want, _ = reference(case["id"], variant["tables"], case["as_of_date"], scope=case.get("reference_scope"))
            if result != want or (result != actual) != (variant["expect"] == "change"):
                raise ValueError("source perturbation dependency mismatch: " + variant["id"])
            variants.append({"id": variant["id"], "source_bundle_sha256": source_digest(modified),
                             "execution_sha256": digest(result), "reference_matches": True,
                             "relation": "changed" if result != actual else "unchanged"})
        profile = profile_for_surface(sem.profile, fields=enabled_fields(POLICY_PATH.read_text(), sem.profile), extended_tools=True)
        teacher = {"teacher_id": world["id"] + ":" + case["id"], "origin_kind": "synthetic", "provenance_tag": ORIGIN,
            "business_id": world["id"], "family_id": case["family"], "question": case["question"],
            "as_of_date": case["as_of_date"], "plan": deepcopy(case["plan"]), "source_profile": profile,
            "requirements": case["requirements"], "semantic_requirements": case["semantics"],
            "request_spec": case["request_spec"], "reference_scope": case.get("reference_scope"),
            "authored_request_sha256": case["authored_request_sha256"],
            "semantic_review": "Source-authored request and explicit requirements, native known-fact checks, raw reference and scope mutations; unknown intent fields are not certified NLP facts.",
            "source_bundle_sha256": source_digest(world), "profile_sha256": digest(profile),
            "source_file_pins": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                                 for path in sorted((Path(workdir) / "base/source").iterdir()) if path.is_file()},
            "policy_sha256": hashlib.sha256(POLICY_PATH.read_bytes()).hexdigest()}
        if has_answer_fields(teacher):
            raise ValueError("answer field in teaching payload")
        teacher["teacher_pair_sha256"] = digest(teacher)
        certificate.update(decision="certified", teacher_id=teacher["teacher_id"], teacher_pair_sha256=teacher["teacher_pair_sha256"],
            executable_distinct_mutants=len(mutations), mutants=mutations, perturbations=variants,
            target_execution_sha256=digest(actual), raw_reference_matches=True, raw_identity_witnesses=witnesses,
            native_known_intent_fields=[key for key, value in intent["fields"].items() if value.get("state") == "known"],
            authored_request_constraints_checked=True)
        return certificate, teacher
    except Exception as error:
        certificate["reason"] = type(error).__name__ + ": " + str(error)
        return certificate, None


def write_jsonl(path, rows):
    Path(path).write_text("".join(json.dumps(row, ensure_ascii=False, default=str) + "\n" for row in rows))


def main():
    from research.goal096.teaching import phone, worlds
    out = Path(__file__).resolve().parent
    work = ROOT / "local/goal096-teaching"
    before = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in sorted((ROOT / "src").rglob("*")) if path.is_file() and "__pycache__" not in path.parts}
    teachers, validation, certificates = [], [], []
    allowlist = {"train": [], "validation": []}
    for module in (phone, worlds):
        for variant in ("train", "validation"):
            for world in ([module.make_world(variant)] if module is phone else module.make_worlds(variant)):
                allowlist[variant].append(world["id"])
                for case in world["cases"]:
                    receipt, teacher = certify_case(world, case, module.reference, module.perturbations,
                                                   work / world["id"] / case["id"])
                    certificates.append(receipt)
                    if teacher:
                        (teachers if variant == "train" else validation).append(teacher)
    after = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in sorted((ROOT / "src").rglob("*")) if path.is_file() and "__pycache__" not in path.parts}
    if before != after:
        raise RuntimeError("source code changed during certification; rerun against stable source")
    base_path = ROOT / "src/plan/examples.jsonl"
    base = ExamplePool.load(base_path).rows
    rows = [retrieval_row(teacher) for teacher in teachers]
    assert not set(allowlist["train"]) & set(allowlist["validation"])
    assert not ({(r["question"], r["as_of_date"], r["business_id"]) for r in teachers}
                & {(r["question"], r["as_of_date"], r["business_id"]) for r in validation})
    write_jsonl(out / "teachers.jsonl", teachers)
    write_jsonl(out / "validation.jsonl", validation)
    write_jsonl(out / "examples.synthetic.jsonl", rows)
    write_jsonl(out / "examples.combined.jsonl", base + rows)
    (out / "certification.json").write_text(json.dumps(certificates, ensure_ascii=False, indent=2, default=str) + "\n")
    manifest = {"origin_kind": "synthetic", "provenance_tag": ORIGIN, "policy_path": str(POLICY_PATH.relative_to(ROOT)),
        "policy_sha256": hashlib.sha256(POLICY_PATH.read_bytes()).hexdigest(), "base_rows": len(base),
        "base_sha256": hashlib.sha256(base_path.read_bytes()).hexdigest(), "synthetic_rows": len(rows),
        "validation_rows": len(validation), "quarantined": sum(row["decision"] != "certified" for row in certificates),
        "fictional_business_allowlist": allowlist, "source_files": before, "source_bytes_stable": True,
        "runtime_capability_filter_added": False, "n_examples_treatment": 2, "model_calls": 0, "network_calls": 0,
        "future_SFT_input_fields": ["question", "as_of_date", "source_profile"], "future_SFT_target_field": "plan",
        "validation_scope": "distinct fictional sources/entities/values/wording; concepts may overlap training",
        "files": {name: hashlib.sha256((out / name).read_bytes()).hexdigest() for name in
                  ("teachers.jsonl", "validation.jsonl", "examples.synthetic.jsonl", "examples.combined.jsonl", "certification.json")}}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({key: manifest[key] for key in ("synthetic_rows", "validation_rows", "quarantined")}))


if __name__ == "__main__":
    main()
