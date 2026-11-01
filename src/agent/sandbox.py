"""Read-only execution of model-written SQL (in-process DuckDB) and Python (subprocess) with timeouts and output limits."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Sequence

from src.agent.data_layer import connect_ro

_RUNNER = r"""
import contextlib, io, json, resource, sys
cfg = json.loads(sys.stdin.read())
mem = cfg["mem_bytes"]
resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
resource.setrlimit(resource.RLIMIT_CPU, (cfg["timeout"], cfg["timeout"] + 1))
import duckdb, numpy as np, pandas as pd
pd.set_option("display.width", 200); pd.set_option("display.max_columns", 30); pd.set_option("display.max_rows", cfg["max_rows"])
con = duckdb.connect(cfg["db"], read_only=True, config={"enable_external_access": False, "threads": 2})
def sql(query):
    return con.execute(query).fetch_df()
env = {"con": con, "sql": sql, "pd": pd, "np": np, "__name__": "__main__"}
out = io.StringIO()
ok, err = True, ""
try:
    with contextlib.redirect_stdout(out):
        exec(compile(cfg["code"], "<agent>", "exec"), env)
        if "result" in env:
            print("result =", repr(env["result"]))
except BaseException as e:
    ok, err = False, f"{type(e).__name__}: {e}"
sys.__stdout__.write(json.dumps({"ok": ok, "stdout": out.getvalue(), "error": err}))
"""


def _cell(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, float):
        return repr(value)
    return str(value).replace("\n", " ")


def format_rows(
    columns: Sequence[str], rows: Sequence[Sequence[Any]], max_rows: int
) -> str:
    lines = [" | ".join(columns)]
    lines += [" | ".join(_cell(v) for v in r) for r in rows[:max_rows]]
    if len(rows) > max_rows:
        lines.append(
            f"... (more than {max_rows} rows; only the first {max_rows} shown)"
        )
    return "\n".join(lines)


def _truncate(text: str, limit: int) -> str:
    return (
        text
        if len(text) <= limit
        else text[:limit] + f"\n... [truncated, {len(text)} chars total]"
    )


class Sandbox:
    def __init__(
        self,
        db_path: Path,
        timeout_s: int = 30,
        max_rows: int = 50,
        max_chars: int = 4000,
        mem_mb: int = 3072,
    ):
        self.db_path = str(db_path)
        self.timeout_s = timeout_s
        self.max_rows = max_rows
        self.max_chars = max_chars
        self.mem_mb = mem_mb

    def run_sql(self, query: str) -> Dict[str, Any]:
        con = connect_ro(self.db_path)
        timer = threading.Timer(self.timeout_s, con.interrupt)
        timer.start()
        try:
            cur = con.execute(query)
            if cur.description is None:
                return {"ok": True, "output": "(no result set)", "empty": True}
            columns = [d[0] for d in cur.description]
            rows: List = cur.fetchmany(self.max_rows + 1)
            output = format_rows(columns, rows, self.max_rows)
            return {
                "ok": True,
                "output": _truncate(output, self.max_chars),
                "empty": len(rows) == 0,
                "n_rows": len(rows),
            }
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"
            if timer.finished.is_set():
                msg = f"Timeout after {self.timeout_s}s. " + msg
            return {
                "ok": False,
                "output": _truncate(msg, self.max_chars),
                "empty": True,
            }
        finally:
            timer.cancel()
            con.close()

    def run_python(self, code: str) -> Dict[str, Any]:
        payload = json.dumps(
            {
                "code": code,
                "db": self.db_path,
                "timeout": self.timeout_s,
                "max_rows": self.max_rows,
                "mem_bytes": self.mem_mb * 2**20,
            }
        )
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": "/tmp",
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
        }
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-c", _RUNNER],
                input=payload,
                capture_output=True,
                text=True,
                timeout=self.timeout_s + 10,
                env=env,
                cwd="/tmp",
            )
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "output": f"Timeout after {self.timeout_s}s",
                "empty": True,
            }
        try:
            res = json.loads(proc.stdout)
        except json.JSONDecodeError:
            tail = (proc.stderr or proc.stdout)[-1500:]
            return {
                "ok": False,
                "output": f"Python process failed (exit {proc.returncode}): {tail}",
                "empty": True,
            }
        stdout = res["stdout"].strip()
        if not res["ok"]:
            text = (stdout + "\n" if stdout else "") + res["error"]
            return {
                "ok": False,
                "output": _truncate(text, self.max_chars),
                "empty": True,
            }
        return {
            "ok": True,
            "output": _truncate(
                stdout or "(no output; print the values you need)", self.max_chars
            ),
            "empty": not stdout,
        }
