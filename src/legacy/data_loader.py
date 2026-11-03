"""Data loading utilities for DataMate competition datasets."""

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
import pandas as pd


@dataclass
class BusinessData:
    business_id: str
    directory: Path
    readme_content: str = ""
    csv_files: Dict[str, pd.DataFrame] = field(default_factory=dict)
    excel_sheets: Dict[str, Dict[str, pd.DataFrame]] = field(default_factory=dict)
    sqlite_dbs: Dict[str, str] = field(default_factory=dict)

    def summary(self) -> str:
        files = []
        if self.csv_files:
            files.append(f"{len(self.csv_files)} CSV(s): {list(self.csv_files.keys())}")
        if self.excel_sheets:
            files.append(f"{len(self.excel_sheets)} Excel file(s): {list(self.excel_sheets.keys())}")
        if self.sqlite_dbs:
            files.append(f"{len(self.sqlite_dbs)} SQLite DB(s): {list(self.sqlite_dbs.keys())}")
        return f"Business [{self.business_id}] in {self.directory.name} -> " + ", ".join(files)


class DataLoader:
    def __init__(self, split_dir: Union[str, Path]):
        self.split_dir = Path(split_dir)
        self.data_dir = self.split_dir / "data"
        self.rulebook_path = self.split_dir / "rulebook.md"
        self.calendar_path = self.split_dir / "calendar.csv"
        self.questions_path = self.split_dir / "questions.jsonl"
        self.answers_path = self.split_dir / "answers.jsonl"

    def get_rulebook(self) -> str:
        """Reads rulebook.md for the split."""
        if self.rulebook_path.exists():
            return self.rulebook_path.read_text(encoding="utf-8")
        return ""

    def get_calendar(self) -> pd.DataFrame:
        """Loads calendar.csv (solar-lunar conversions)."""
        if self.calendar_path.exists():
            return pd.read_csv(self.calendar_path)
        return pd.DataFrame()

    def get_questions(self) -> List[Dict[str, Any]]:
        """Loads questions.jsonl."""
        questions = []
        if self.questions_path.exists():
            with open(self.questions_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        questions.append(json.loads(line))
        return questions

    def get_answers(self) -> Dict[str, Dict[str, Any]]:
        """Loads answers.jsonl if available (training split)."""
        answers = {}
        if self.answers_path.exists():
            with open(self.answers_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        item = json.loads(line)
                        answers[item["id"]] = item
        return answers

    def list_business_ids(self) -> List[str]:
        """Lists all business IDs in data/."""
        if not self.data_dir.exists():
            return []
        return sorted([d.name for d in self.data_dir.iterdir() if d.is_dir()])

    def load_business(self, business_id: str, load_tables: bool = False) -> BusinessData:
        """Discovers and optionally loads tables for a specific business."""
        biz_dir = self.data_dir / business_id
        if not biz_dir.exists():
            raise FileNotFoundError(f"Business directory {biz_dir} does not exist.")

        readme_text = ""
        readme_file = biz_dir / "README.md"
        if readme_file.exists():
            readme_text = readme_file.read_text(encoding="utf-8", errors="replace")

        b_data = BusinessData(
            business_id=business_id,
            directory=biz_dir,
            readme_content=readme_text,
        )

        for p in biz_dir.iterdir():
            if p.suffix.lower() == ".csv":
                if load_tables:
                    try:
                        b_data.csv_files[p.name] = pd.read_csv(p)
                    except Exception:
                        b_data.csv_files[p.name] = pd.DataFrame()
                else:
                    b_data.csv_files[p.name] = pd.DataFrame()
            elif p.suffix.lower() in (".xlsx", ".xls"):
                if load_tables:
                    try:
                        xls = pd.ExcelFile(p)
                        sheets = {s_name: xls.parse(s_name) for s_name in xls.sheet_names}
                        b_data.excel_sheets[p.name] = sheets
                    except Exception:
                        b_data.excel_sheets[p.name] = {}
                else:
                    b_data.excel_sheets[p.name] = {}
            elif p.suffix.lower() in (".sqlite", ".db", ".sqlite3"):
                b_data.sqlite_dbs[p.name] = str(p)

        return b_data
