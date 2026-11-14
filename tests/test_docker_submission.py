import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "docker/predict.py"

# The frozen revenue guard requires these 23 published policy references.
REVENUE_POLICY = """Mọi đáp án chuẩn tính theo các luật dưới đây. Câu hỏi nói khác thì làm theo câu hỏi; không nói thì áp luật mặc định ở đây.

**Hôm nay** của mỗi câu là trường `as_of_date` trong `questions.jsonl`. Mọi cách nói tương đối tính theo ngày này. File có thể có bản ghi ngày sau hôm nay: với câu hỏi theo hôm nay, những bản ghi đó coi như chưa xảy ra. Riêng trạng thái huỷ, trả hàng của đơn lấy theo trạng thái ghi trên đơn, kể cả khi phiếu trả ghi ngày sau hôm nay.

## 1. Đơn hàng và doanh thu
| Bán được bao nhiêu tiền, thu về bao nhiêu tiền | là **doanh thu** theo mục này, không phải tiền khách đã trả |
| Doanh thu một đơn | tổng **thành tiền các dòng hàng** (đã trừ giảm giá trên từng dòng). **Không** trừ giảm giá trên cả đơn (khuyến mãi theo tổng tiền đơn, voucher shop), **không** cộng thuế VAT, **không** gồm phí giao hàng. **Tiền hàng**, **tiền bán** của đơn bán cùng nghĩa với doanh thu |
| Đơn thuộc kỳ nào | theo **ngày đặt**, không theo ngày giao hay ngày thu tiền |
| Đơn tính vào doanh thu | đơn **không huỷ** và **không trả hàng**. Đơn có trả hàng, **kể cả chỉ trả một phần**, là đơn trả hàng: bỏ **cả đơn**. Đơn đang giao vẫn tính |

## 2. Thời gian
| N ngày gần nhất | N ngày liền nhau **kể cả hôm nay**, ngày cuối là hôm nay |
| Ngày X, hôm nay, hôm qua | hỏi số phát sinh (doanh thu, số đơn, giá bán…): chỉ **trong** ngày đó |
| Tháng M, quý Q không ghi năm | của **năm nay** nếu không sau hôm nay; sau hôm nay thì của **năm trước**. Quý theo dương lịch, mỗi quý 3 tháng tính từ tháng 1 |
| Tháng M/Y | cả tháng, từ ngày 1 đến hết ngày cuối tháng |
| Tháng này | từ ngày 1 đến **hết hôm nay**. So với tháng trước thì lấy **cùng số ngày** của tháng trước: từ ngày 1 đến hết ngày trùng số với hôm nay; tháng trước không có ngày đó thì đến hết tháng trước |
| Tuần | bắt đầu **thứ Hai**. **Tuần này**: từ thứ Hai của tuần chứa hôm nay đến hết hôm nay. **Tuần trước, tuần rồi**: **cả** tuần liền trước, thứ Hai đến Chủ nhật |
| Tết năm Y, dịp Tết, mùa Tết | từ ngày dương của **23 tháng Chạp** (năm âm Y − 1) đến **hết** ngày dương của **mùng 10 tháng Giêng** (năm âm Y). **So với trước Tết** = cùng số ngày ngay trước 23 tháng Chạp. Tra lịch âm trong `calendar.csv` cùng thư mục. |
| Từ X đến Y, nhóm X–Y | gồm cả X và Y |
| Từ đầu năm, từ đầu năm tới nay | từ 01/01 của năm nay đến **hết hôm nay** |
| Đến hết ngày X, tính đến hôm nay | hỏi số còn lại (còn nợ, còn tồn, còn hàng…): **tình trạng lúc hết ngày đó**, tính mọi phát sinh **từ đầu dữ liệu** đến hết ngày đó; không phải kỳ **tháng này** |

## 3. Xếp hạng
| Mặt hàng | **Món**, hàng, sản phẩm cùng nghĩa với mặt hàng. Dòng **Phí phục vụ** không phải mặt hàng: không xếp hạng, không đếm. Vẫn tính vào doanh thu, kể cả mẫu số tỉ trọng nhóm hàng |

## 8. Cách ghi trong file
| Bảng không ghi theo đơn | mỗi dòng là một lần ghi; hai dòng giống nhau trong cùng file vẫn tính cả hai |
| Hai dòng của **cùng một đơn** giống nhau ở mọi ô | lỗi xuất file, tính một lần. Hai dòng giống nhau của hai đơn khác nhau là hai lần bán, tính cả hai |
| Ngày không ghi năm | năm của sheet chứa dòng đó |
| Trạng thái đơn | mỗi đơn có đúng một trong bốn trạng thái: **hoàn thành**, **huỷ**, **trả hàng**, **đang giao** |
| Tên gọi, nhãn | các tên cùng chỉ một thứ, trong file hay trong câu hỏi, là cùng một thứ. File có mã thì theo mã |
| Ô để trống ở các dòng sau của cùng một nhóm dòng | giống ô đó ở dòng đầu nhóm: khách, ghi chú, trạng thái của đơn áp cho mọi dòng của đơn. Không phải thiếu dữ liệu, không có nghĩa là khách lẻ hay đơn hoàn thành |

## 10. Từ ngữ
| Đơn vị cơ bản, đơn vị lớn | mỗi mặt hàng có một **đơn vị cơ bản** (đơn vị nhỏ nhất shop đếm) và có thể có **đơn vị lớn**. Hệ số quy đổi khác nhau theo shop và theo mặt hàng, luôn đọc ở bảng quy đổi hoặc README của shop; đơn vị không có dòng quy đổi nào là đơn vị cơ bản, hệ số 1 |
"""


def wrapper():
    assert SCRIPT.is_file(), "Docker runtime wrapper is missing"
    spec = importlib.util.spec_from_file_location("docker_predict_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def questions(path, rows=None):
    path.mkdir(parents=True, exist_ok=True)
    rows = rows if rows is not None else [
        {"id": "q2", "business_id": "fictional", "question": "Fictional second?", "answer": "DO_NOT_COPY"},
        {"id": "q1", "business_id": "fictional", "question": "Fictional first?"},
    ]
    (path / "questions.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    return path


def cli(data, result, *, stub=True):
    assert SCRIPT.is_file(), "Docker runtime wrapper is missing"
    env = {**os.environ, "PLAN_STUB": "1" if stub else "0", "MODEL_PATH": str(result / "missing-weights")}
    return subprocess.run([sys.executable, "-I", "-S", str(SCRIPT), "--data-dir", str(data),
                           "--result-dir", str(result)], env=env, text=True, capture_output=True, timeout=15)


@pytest.mark.parametrize("split", [None, "private_test", "public_test"])
def test_discover_direct_and_single_nested_split(tmp_path, split):
    data = questions(tmp_path / split if split else tmp_path)
    assert wrapper().discover_data(tmp_path) == data


def test_discover_rejects_ambiguous_splits(tmp_path):
    questions(tmp_path / "private_test")
    questions(tmp_path / "public_test")
    with pytest.raises(ValueError):
        wrapper().discover_data(tmp_path)


@pytest.mark.parametrize("bad", [{"id": "../escape", "business_id": "b", "question": "x"},
                                    {"id": "safe", "business_id": "", "question": "x"},
                                    {"id": "safe", "business_id": "b", "question": " "}, []])
def test_invalid_question_rows_are_rejected(tmp_path, bad):
    with pytest.raises((ValueError, TypeError)):
        wrapper().load_questions(questions(tmp_path, [bad]))


def test_duplicate_ids_refuse_before_overwriting_output(tmp_path):
    row = {"id": "same", "business_id": "b", "question": "Fictional?"}
    data = questions(tmp_path / "data", [row, row])
    result = tmp_path / "result"
    result.mkdir()
    output = result / "submission.jsonl"
    output.write_text("existing output\n")
    assert cli(data, result).returncode != 0
    assert output.read_text() == "existing output\n"


def test_stub_cli_needs_only_stdlib_and_emits_ordered_abstentions(tmp_path):
    result = tmp_path / "result"
    process = cli(questions(tmp_path / "data/private_test"), result)
    assert process.returncode == 0, process.stderr
    assert [json.loads(line) for line in (result / "submission.jsonl").read_text().splitlines()] == [
        {"id": "q2", "type": "abstain"}, {"id": "q1", "type": "abstain"}]
    assert (result / "logs/q1.json").is_file() and (result / "logs/q2.json").is_file()
    assert isinstance(json.loads((result / "logs/timings.json").read_text()), dict)
    assert "DO_NOT_COPY" not in (result / "submission.jsonl").read_text()


def test_missing_weights_refuse_before_source_import(tmp_path):
    result = tmp_path / "result"
    process = cli(questions(tmp_path / "data"), result, stub=False)
    assert process.returncode != 0 and "weights" in process.stderr.lower()
    assert not (result / "submission.jsonl").exists()


def test_shared_runner_uses_separate_notebook_output(tmp_path):
    result = tmp_path / "result"
    output = wrapper().run(stub=True, data_dir=questions(tmp_path / "data"), result_dir=result,
                           output_name="jupyter_submission.jsonl")
    assert output == result / "jupyter_submission.jsonl" and output.is_file()
    assert not (result / "submission.jsonl").exists()


def test_notebook_calls_shared_runner_with_separate_output():
    notebook = json.loads((ROOT / "predict_notebook.ipynb").read_text())
    code = "\n".join("".join(cell["source"]) for cell in notebook["cells"] if cell["cell_type"] == "code")
    calls = [node for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Call)]
    assert any((getattr(call.func, "id", None) == "run" or getattr(call.func, "attr", None) == "run")
               and any(kw.arg == "output_name" and isinstance(kw.value, ast.Constant)
                       and kw.value.value == "jupyter_submission.jsonl" for kw in call.keywords) for call in calls)


def test_release_archive_contains_only_exact_frozen_source():
    freeze = json.loads((ROOT / "research/v45-goal/source-freeze.json").read_text())
    expected = {name: digest for name, digest in freeze.items() if name.startswith("src/")}
    with tarfile.open(ROOT / "docker/v45-source.tar.gz") as archive:
        members = [member for member in archive.getmembers() if not member.isdir()]
        assert len(expected) == 58 and len(members) == 60 and all(member.isfile() for member in members)
        assert {member.name for member in members} == set(expected) | {"RELEASE.json", "candidate-config.json"}
        actual = {member.name: hashlib.sha256(archive.extractfile(member).read()).hexdigest()
                  for member in members if member.name.startswith("src/")}
        assert hashlib.sha256(archive.extractfile("candidate-config.json").read()).hexdigest() == \
            "29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8"
    assert actual == expected


def test_nonstub_runs_frozen_planner_on_fictional_sales(tmp_path):
    from tests.conftest import _write_calendar

    data = questions(tmp_path / "data", [{"id": "fictional", "business_id": "fictional",
                      "question": "Doanh thu tháng này là bao nhiêu?", "as_of_date": "2026-06-30"}])
    business = data / "data/fictional"
    business.mkdir(parents=True)
    (business / "BanHang.csv").write_text("Mã đơn,Ngày bán,Tên hàng,Số lượng,Thành tiền\n"
                                         "A,01/06/2026,Bánh,1,100\nB,02/06/2026,Trà,1,250\n")
    (business / "README.md").write_text("# Fictional\n## Cột trong `BanHang.csv`\n"
        "- **Mã đơn**: mã đơn\n- **Ngày bán**: ngày bán\n- **Tên hàng**: tên hàng\n"
        "- **Số lượng**: số lượng\n- **Thành tiền**: thành tiền sau giảm\n"
        "## Quy ước\n- Dữ liệu có đến hết 30/06/2026.\n")
    (data / "rulebook.md").write_text(REVENUE_POLICY, encoding="utf-8")
    _write_calendar(data / "calendar.csv")
    release, result = tmp_path / "release", tmp_path / "result"
    subprocess.run([sys.executable, str(ROOT / "docker/extract_release.py"),
                    str(ROOT / "docker/v45-source.tar.gz"), str(release)], check=True)
    code = '''
import importlib.util,json,sys
from dataclasses import asdict
from pathlib import Path
script,release,data,result = map(Path,sys.argv[1:])
sys.path.insert(0,str(release))
spec=importlib.util.spec_from_file_location("docker_predict",script)
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p);p.ROOT=release
from src.plan import submit
assert Path(submit.__file__).resolve().is_relative_to(release)
original_prepare,original_plan=submit.prepare,submit.plan
def prepare(*a,**k):
    assert k["llm"] is None
    return original_prepare(*a,**k)
def plan(pipe,todo,cfg,*a,**k):
    assert asdict(cfg)==json.loads((release/"candidate-config.json").read_text())
    return original_plan(pipe,todo,cfg,*a,**k)
submit.prepare,submit.plan=prepare,plan
class Client:
    calls=0
    def context_budget(self,messages,max_tokens,thinking=False):
        return {"input_tokens":100,"max_model_len":32768,"max_tokens":max_tokens}
    def chat(self,messages,**kw):
        self.calls+=1
        assert kw["thinking"] is True and kw["temperature"]==.6 and kw["max_tokens"]==4096
        assert kw["response_format"]["type"]=="json_schema"
        return {"content":'{"type":"number","measure":"revenue","period":{"kind":"this_month"}}',
                "finish_reason":"stop","latency_s":.01,"completion_tokens":10}
client=Client();p.run(data_dir=data,result_dir=result,resources=(client,0))
assert client.calls==2
'''
    process = subprocess.run([sys.executable, "-I", "-c", code, str(SCRIPT), str(release), str(data), str(result)],
                             text=True, capture_output=True, timeout=30)
    assert process.returncode == 0, process.stderr
    assert json.loads((result / "submission.jsonl").read_text()) == {"id": "fictional", "type": "number", "answer": 350}
    assert json.loads((result / "logs/timings.json").read_text())["infrastructure_failure"] is False
