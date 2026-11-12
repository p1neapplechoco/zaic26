"""Build one bounded private-HF checkpoint locally; never authenticate or upload."""
import argparse
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import tarfile

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
SOURCE = "607b8243bbbe4ed92d7d254b27f321f18e98d0050b0c03cf9d5062e81cb1229d"
RUN_ID = "db22d4ff7f98cd04e352e05fd3d88981b35602205831e0125c5384e5e43a2e2f"
MAX_BYTES = 5 * 1024**2


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2,
                       allow_nan=False) + "\n").encode()


def safe_name(name):
    path = PurePosixPath(name)
    assert name and not path.is_absolute() and ".." not in path.parts
    assert not set(path.parts) & {".git", ".env", "credentials", "__pycache__"}
    return name


def packed(members):
    output = BytesIO()
    with gzip.GzipFile(fileobj=output, filename="", mode="wb", mtime=0, compresslevel=6) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as archive:
            for name, data in sorted(members.items()):
                safe_name(name)
                member = tarfile.TarInfo(name)
                member.size, member.mode, member.mtime = len(data), 0o644, 0
                archive.addfile(member, BytesIO(data))
    return output.getvalue()


def read_input(pin):
    name = safe_name(pin["source"])
    assert name.startswith("research/") and not name.startswith("research/goal096/frozen-")
    assert Path(name).name not in {"questions.jsonl", "answers.jsonl", "reference.jsonl", "gold.jsonl"}
    assert not Path(name).name.endswith(".private.json")
    path = ROOT / name
    assert path.is_file() and not path.is_symlink() and path.stat().st_size <= 32 * 1024**2
    data = path.read_bytes()
    assert len(data) == pin["bytes"] and sha(data) == pin["sha256"], name
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, default=HERE / "SELECTION.json")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    selection_bytes = args.selection.read_bytes()
    selection = json.loads(selection_bytes)
    assert selection["ready_to_stage"] is True, "terminal/control/receipt paths must be reviewed first"
    assert selection["source_freeze_sha256"] == SOURCE and selection["bank_run_id"] == RUN_ID
    assert selection["candidate_fresh_accuracy_measured"] is True
    assert selection["score_scope"] == "historically_enriched_diagnostic_DEV24_only"
    assert selection["bank_status"] == "terminal_scored_DEV24"
    verification = json.loads((ROOT / "research/goal096/runs/v53-structural-r2/VERIFICATION.json").read_bytes())
    assert verification["revision"] == 2 and verification["source_freeze_sha256"] == SOURCE
    assert verification["status"] == "PASS_full_CPU_gate_exact_V45_plus_two_reviewed_fixes"
    payload, inputs, groups = {}, {}, {}

    def collect(pin):
        data = read_input(pin)
        prior = inputs.setdefault(pin["source"], pin)
        assert prior == pin
        return data

    for name, pin in selection["copies"].items():
        safe_name(name)
        assert name not in payload
        payload[name] = collect(pin)
    for name, members in selection["bundles"].items():
        safe_name(name)
        assert name.endswith(".tar.gz") and name not in payload and 0 < len(members) <= 100
        raw = {safe_name(member): collect(pin) for member, pin in members.items()}
        payload[name] = packed(raw)
        groups[name] = {member: {"bytes": len(data), "sha256": sha(data)} for member, data in raw.items()}
    assert 0 < len(inputs) <= 200
    for name, data in payload.items():
        if not name.endswith((".tar.gz", ".tar.xz")):
            continue
        with tarfile.open(fileobj=BytesIO(data), mode="r:*") as archive:
            seen = set()
            for member in archive:
                safe_name(member.name)
                assert member.isreg() and member.name not in seen
                seen.add(member.name)
            assert len(seen) <= 1024
    payload["control/build_stage.py"] = Path(__file__).read_bytes()
    payload["control/SELECTION.json"] = selection_bytes
    scope = dict(status="locally_staged_private_HF_essentials_no_upload", source_freeze_sha256=SOURCE,
                 bank_run_id=RUN_ID, bank_status=selection["bank_status"], candidate_fresh_accuracy_measured=True,
                 score_scope=selection["score_scope"], fresh_public_PA_measured=False,
                 input_files=inputs, compressed_groups=groups, selection_sha256=sha(selection_bytes),
                 source_builder_sha256=sha(Path(__file__).read_bytes()),
                 existing_large_native_cache=selection["existing_large_native_cache"],
                 raw_business_rows_weights_checkouts_credentials_or_reference_answers_added=False,
                 approved_QA_scope="unchanged R0 source corpus and approved DEV24 native/terminal packet only; no standalone questions file",
                 staging_model_network_auth_upload_calls=0)
    payload["STAGING_SCOPE.json"] = encoded(scope)
    payload["README.md"] = selection["readme"].encode() + b"\n"
    manifest = encoded(dict(kind="V53_R2_CPU_PASS_native_DEV24_scored_diagnostic_essentials",
                            candidate_fresh_accuracy_measured=True,
                            score_scope=selection["score_scope"],
                            files={n: {"bytes": len(b), "sha256": sha(b)} for n, b in sorted(payload.items())}))
    digest = sha(manifest)
    payload["ARTIFACT_MANIFEST.json"] = manifest
    assert len(payload) <= 40 and sum(map(len, payload.values())) <= MAX_BYTES
    stage = HERE / ("stage-" + digest[:12])
    config = dict(stage=str(stage), repo_id="pineapplechoco/zaic26-molab-outputs",
                  prefix="experiments/goal096/2026-11-12/v53-r2-dev24-scored-essentials-" + digest[:12],
                  manifest_sha256=digest, commit_message="Preserve tested V53 R2, diagnostic DEV24 score and negative fictional calibration",
                  candidate_fresh_accuracy_measured=True,
                  evaluation_checkpoint_status="V53_R2_CPU_PASS_DEV24_diagnostic_PA_0p5_no_fresh_public_score",
                  verified_results=selection["verified_results"])
    proof = dict(status="checked_not_staged" if args.check_only else "staged_no_upload", stage=str(stage),
                 manifest_sha256=digest, prefix=config["prefix"], files=len(payload),
                 bytes=sum(map(len, payload.values())), input_files=len(inputs),
                 compressed_groups=len(groups), compressed_group_members=sum(map(len, groups.values())),
                 candidate_fresh_accuracy_measured=True, score_scope=selection["score_scope"],
                 model_network_auth_upload_calls=0)
    if not args.check_only:
        assert not stage.exists() and not (HERE / "hf-upload-config.json").exists()
        stage.mkdir()
        for name, data in sorted(payload.items()):
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            assert target.read_bytes() == data
        (HERE / "hf-upload-config.json").write_bytes(encoded(config))
        (HERE / "PROOF.json").write_bytes(encoded(proof))
    print(json.dumps(proof))


if __name__ == "__main__":
    main()
