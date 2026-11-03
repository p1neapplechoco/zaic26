"""Dataset Exploratory Data Analysis (EDA) Script.

Scans train and public_test datasets, reporting:
- Business types and files
- Row counts, column schemas
- Question type distribution
"""

import json
import sys
from collections import Counter
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.legacy.data_loader import DataLoader


def inspect_split(split_name: str, split_path: Path):
    print("=" * 70)
    print(f"SPLIT INSPECTION: {split_name.upper()} ({split_path})")
    print("=" * 70)

    loader = DataLoader(split_path)
    biz_ids = loader.list_business_ids()
    questions = loader.get_questions()
    answers = loader.get_answers()

    print(f"Total Businesses: {len(biz_ids)}")
    print(f"Total Questions : {len(questions)}")
    if answers:
        print(f"Total Answers   : {len(answers)}")

    # Answer distribution
    if answers:
        type_counts = Counter(a.get("type") for a in answers.values())
        print("\nAnswer Types:")
        for t, c in type_counts.most_common():
            print(f"  - {t:<15}: {c:>5} ({c/len(answers)*100:>5.1f}%)")

    # Business file inventory
    print("\nBusiness File Inventory (Sample first 5):")
    for b_id in biz_ids[:5]:
        b = loader.load_business(b_id, load_tables=False)
        print(f"  • {b.summary()}")


if __name__ == "__main__":
    base = Path(__file__).resolve().parent.parent / "data"
    inspect_split("train", base / "train")
    print("\n")
    inspect_split("public_test", base / "public_test")
