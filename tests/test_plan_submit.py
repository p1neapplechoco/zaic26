import json
from src.plan import submit

def test_stub_writes_abstain_for_every_question(tmp_path):
    out, logs = tmp_path / "submission.jsonl", tmp_path / "logs"
    assert submit.main(["--data-dir", "data/public_test", "--output", str(out), "--log-dir", str(logs), "--stub"]) == 0
    lines = [json.loads(l) for l in out.read_text().splitlines()]
    qids = [json.loads(l)["id"] for l in open("data/public_test/questions.jsonl")]
    assert [l["id"] for l in lines] == qids
    assert all(l == {"id": l["id"], "type": "abstain"} for l in lines)
    assert len(list(logs.glob("*.json"))) == len(qids)
