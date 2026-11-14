"""Label-free ranking alternatives; source plans score retrieval proxies only."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
from statistics import mean

from src.plan import examples
from src.plan.examples import ExamplePool, plan_tags
from src.plan.intent import walk_plans
from reranker import NormalizedPool


def signature(plan):
    tags = plan_tags(plan)
    return {"measure": sorted(tags["measure"]), "operation": sorted(tags["operation"]),
            "output": sorted([list(value) for value in tags["output"]]),
            "grouping": sorted({leaf["by"] for _, leaf in walk_plans(plan) if leaf.get("by")})}


def summarize(cases):
    def metrics(rows):
        return {dimension: {
            "neighbor_agreement_at2": mean(mean(row["matches"][dimension]) for row in rows),
            "hit_at2": mean(any(row["matches"][dimension]) for row in rows),
            "top1_agreement": mean(row["matches"][dimension][0] for row in rows),
        } for dimension in rows[0]["matches"]}
    groups = defaultdict(list)
    for case in cases:
        groups[case["operation"]].append(case)
    by_operation = {operation: {"count": len(rows), "metrics": metrics(rows)}
                    for operation, rows in sorted(groups.items())}
    micro = metrics(cases)
    macro = {dimension: {metric: mean(group["metrics"][dimension][metric] for group in by_operation.values())
                         for metric in values} for dimension, values in micro.items()}
    return {"count": len(cases), "micro": micro, "macro_by_operation": macro, "by_operation": by_operation}


def hashes(root):
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob("*")) if path.is_file() and "__pycache__" not in path.parts}


def run(pool_path):
    source = Path(examples.__file__).resolve().parents[1]
    before = hashes(source)
    rows = [json.loads(line) for line in pool_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    pools = {"original_lexical": ExamplePool(rows), "normalized_jaccard": NormalizedPool(rows),
             "normalized_idf_jaccard": NormalizedPool(rows, weighting="idf")}
    tags = [signature(row["plan"]) for row in rows]
    queries = [index for index, row in enumerate(rows)
               if not any(leaf.get("type") in {"unsupported", "unanswerable"}
                          for _, leaf in walk_plans(row["plan"]))]
    methods = {}
    for name, pool in pools.items():
        cases = []
        for index in queries:
            row, expected, audit = rows[index], tags[index], []
            pool.pick(row["question"], row["business_id"], k=2, policy="lexical", audit=audit)
            assert len(audit) == 2 and all(entry["business_id"] != row["business_id"] for entry in audit)
            neighbors = [tags[entry["row_index"]] for entry in audit]
            matches = {dimension: [neighbor[dimension] == value for neighbor in neighbors]
                       for dimension, value in expected.items()}
            matches["all_dimensions"] = [neighbor == expected for neighbor in neighbors]
            cases.append({"row_index": index, "business_id": row["business_id"],
                          "operation": "+".join(expected["operation"]), "matches": matches,
                          "neighbors": audit})
        methods[name] = {"summary": summarize(cases), "queries": cases}
    after = hashes(source)
    assert before == after, "frozen source changed during screen"
    return {"study": "original R0 leave-one-business-out retrieval proxy", "pool_path": str(pool_path.resolve()),
            "pool_sha256": hashlib.sha256(pool_path.read_bytes()).hexdigest(), "rows": len(rows),
            "supported_queries": len(queries), "businesses": len({row["business_id"] for row in rows}),
            "query_masking": "original numeric masking only; no source-plan-derived query entities or intent",
            "idf_corpus": "all original pool questions; row entity masks unchanged; no query updates",
            "eligibility": "original ExamplePool; same-business and unsupported/unanswerable exclusions; no receiving-profile tool gate available",
            "metrics": "exact source-plan tag-set agreement; all_dimensions matches all four sets; no answer correctness metric",
            "source_root": str(source), "source_before": before, "source_after": after, "methods": methods}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", type=Path, default=Path(examples.__file__).with_name("examples.jsonl"))
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("results.json"))
    args = parser.parse_args()
    result = run(args.pool)
    args.output.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({name: {key: value["summary"][key] for key in ("count", "micro", "macro_by_operation")}
                      for name, value in result["methods"].items()}, sort_keys=True, indent=2))
