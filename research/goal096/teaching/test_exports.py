"""Check the small generated corpus and immutable base projection."""
import hashlib
import json
from pathlib import Path

from research.goal096.teaching.build_teachers import ROOT, digest, has_answer_fields, retrieval_row


HERE = Path(__file__).resolve().parent


def rows(name):
    return [json.loads(line) for line in (HERE / name).read_text().splitlines() if line.strip()]


def test_certified_exports_have_exact_shapes_hashes_and_disjoint_allowlists():
    manifest = json.loads((HERE / "manifest.json").read_text())
    teachers, validation = rows("teachers.jsonl"), rows("validation.jsonl")
    retrieval, combined = rows("examples.synthetic.jsonl"), rows("examples.combined.jsonl")
    certificates = json.loads((HERE / "certification.json").read_text())
    assert (len(teachers), len(validation), len(retrieval), len(combined)) == (18, 6, 18, 256)
    assert manifest["quarantined"] == 0 and manifest["source_bytes_stable"]
    assert manifest["model_calls"] == manifest["network_calls"] == 0
    assert manifest["runtime_capability_filter_added"] is False
    allow = manifest["fictional_business_allowlist"]
    assert len(allow["train"]) == len(allow["validation"]) == 3
    assert not set(allow["train"]) & set(allow["validation"])
    assert {row["business_id"] for row in teachers} == set(allow["train"])
    assert {row["business_id"] for row in validation} == set(allow["validation"])
    assert retrieval == [retrieval_row(row) for row in teachers]
    assert all(set(row) == {"business_id", "question", "as_of_date", "plan"} for row in retrieval)
    for row in teachers + validation:
        payload = {key: value for key, value in row.items() if key != "teacher_pair_sha256"}
        assert digest(payload) == row["teacher_pair_sha256"]
        assert digest(row["source_profile"]) == row["profile_sha256"]
        assert row["origin_kind"] == "synthetic" and row["source_file_pins"]
        assert row["as_of_date"] >= "2040-01-01"
        assert not has_answer_fields(row)
    assert len(certificates) == 24 and all(row["decision"] == "certified" for row in certificates)
    assert sum(row["executable_distinct_mutants"] for row in certificates) == 48
    assert all({item["relation"] for item in row["perturbations"]} == {"changed", "unchanged"} for row in certificates)
    assert all(row["raw_reference_matches"] and row["raw_identity_witnesses"] for row in certificates)
    assert not has_answer_fields(retrieval)
    base_path = ROOT / "src/plan/examples.jsonl"
    base = [json.loads(line) for line in base_path.read_text().splitlines() if line.strip()]
    assert len(base) == manifest["base_rows"] == 238
    assert hashlib.sha256(base_path.read_bytes()).hexdigest() == manifest["base_sha256"]
    assert combined == base + retrieval
    for name, expected in manifest["files"].items():
        assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == expected
