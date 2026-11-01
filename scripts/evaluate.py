#!/usr/bin/env python3
"""CLI utility to evaluate a submission JSONL against ground truth answers."""

import argparse
import json
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.evaluator import evaluate_dataset


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate submission.jsonl against reference answers.jsonl"
    )
    parser.add_argument(
        "--pred",
        "-p",
        required=True,
        help="Path to prediction JSONL file (e.g. results/submission.jsonl)",
    )
    parser.add_argument(
        "--ref",
        "-r",
        default="data/train/answers.jsonl",
        help="Path to reference answers JSONL file (default: data/train/answers.jsonl)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output raw JSON summary instead of text table",
    )

    args = parser.parse_args()

    results = evaluate_dataset(args.pred, args.ref)

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return

    print("=" * 65)
    print("             ZALO AI CHALLENGE 2026: DATAMATE EVALUATION")
    print("=" * 65)
    print(f"Total Questions Evaluated: {results['total_questions']}")
    print(
        f"Correct Answers (+1)    : {results['correct']} ({results['correct_rate']*100:.2f}%)"
    )
    print(
        f"Abstained/Missing (0)    : {results['abstain']} ({results['abstain_rate']*100:.2f}%)"
    )
    print(
        f"Wrong Answers (-1)       : {results['wrong']} ({results['wrong_rate']*100:.2f}%)"
    )
    print("-" * 65)
    print(f"PENALIZED ACCURACY (PA)  : {results['penalized_accuracy']:.4f}")
    print("=" * 65)
    print(
        f"{'Question Type':<16} | {'Total':<6} | {'Correct':<8} | {'Wrong':<6} | {'Abstain':<8}"
    )
    print("-" * 65)
    for q_type, stats in sorted(results["per_type_stats"].items()):
        print(
            f"{q_type:<16} | {stats['total']:<6} | {stats['correct']:<8} | {stats['wrong']:<6} | {stats['abstain']:<8}"
        )
    print("=" * 65)


if __name__ == "__main__":
    main()
