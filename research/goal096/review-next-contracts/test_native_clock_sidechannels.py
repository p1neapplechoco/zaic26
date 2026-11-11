"""Review repro: original clock text must prevent an absence certificate.

Runs only fictional CPU fixtures. All fixture files are created under TMPDIR,
which must be below /home/pineapple/.cache/zaic26-tests. The author prototype
and production source are never edited. Three cases intentionally fail on the
reviewed prototype; the colon-clock and clockless controls pass.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

import duckdb
import openpyxl

ROOT = Path(__file__).resolve().parents[3]
AUTHOR = ROOT / "research/goal096/v45-residual-abstain"
sys.path.insert(0, str(ROOT / "research/goal096/frozen-v45"))
spec = importlib.util.spec_from_file_location("author_native_tests", AUTHOR / "test_native_date_prototype.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
from src.plan.source_facts import verify_source_fact


class NativeClockSidechannels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = Path(os.environ["TMPDIR"]).resolve()
        allowed = Path("/home/pineapple/.cache/zaic26-tests")
        if tmp != allowed and allowed not in tmp.parents:
            raise RuntimeError("TMPDIR must be below " + str(allowed))
        cls.scratch = tempfile.TemporaryDirectory(prefix="native-clock-review-", dir=tmp)
        fixture.P = Path(cls.scratch.name)
        shutil.copyfile(AUTHOR / "native_date_prototype.py", fixture.P / "native_date_prototype.py")

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def certificate(self, customer):
        kw = fixture.NativeDateProof().source(["12/02/2044"])
        path = kw["source_dir"] / "journal.xlsx"
        wb = openpyxl.load_workbook(path)
        wb.active.cell(2, 3).value = customer
        wb.save(path)
        wb.close()
        con = duckdb.connect(str(kw["db_path"]))
        con.execute('UPDATE journal SET "Tên khách" = ?', [customer])
        con.close()
        meta_path = kw["db_path"].with_suffix(".meta.json")
        meta = json.loads(meta_path.read_text())
        for fingerprint in meta["fingerprint"]:
            if fingerprint[0] == path.name:
                fingerprint[1:] = [path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest()]
        meta_path.write_text(json.dumps(meta))
        baseline = verify_source_fact("Tiệm đông khách nhất mấy giờ?", "order_time",
            **{key: value for key, value in kw.items() if key != "source_dir"})
        self.assertEqual(baseline["reason"], "raw_order_date_may_include_clock_values", baseline)
        return fixture.verify(**kw)

    def test_clockless_control_still_closes(self):
        self.assertEqual(self.certificate("Cedar")["decision"], "absent")

    def test_colon_clock_control_blocks(self):
        self.assertEqual(self.certificate("Cedar - đặt lúc 18:10")["decision"], "unknown")

    def test_non_colon_clock_text_blocks_absence(self):
        for customer in ("Cedar - đặt lúc 18h10", "Cedar - đặt lúc 18 giờ 10", "Cedar - đặt lúc 6 pm"):
            with self.subTest(customer=customer):
                certificate = self.certificate(customer)
                self.assertEqual(certificate["decision"], "unknown", certificate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
