"""Source-only packet boundary controls; no native job or dataset values."""
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import uuid

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def api():
    path = HERE/'build.py'
    assert path.exists(), 'V68 parent-derived builder is missing'
    spec = importlib.util.spec_from_file_location('v68_builder_controls', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('kind', ['duplicate', 'symlink'])
def test_unpack_refuses_nonunique_or_linked_members(kind):
    builder = api(); packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode='w:gz') as archive:
        member = tarfile.TarInfo('code.py'); member.size = 1
        archive.addfile(member, io.BytesIO(b'x'))
        if kind == 'duplicate': archive.addfile(member, io.BytesIO(b'x'))
        else:
            link = tarfile.TarInfo('linked.py'); link.type = tarfile.SYMTYPE; link.linkname = 'code.py'
            archive.addfile(link)
    with pytest.raises(AssertionError): builder.unpack(packed.getvalue())


@pytest.mark.parametrize('kind', ['missing', 'substituted_parent'])
def test_case_loss_or_substitution_refuses_before_packet_publication(tmp_path, kind):
    builder = api()
    selected = json.loads((ROOT/'research/goal096/runs/v68-source-wire/EXPECTED_CASES.json').read_bytes())
    if kind == 'missing': selected['cases'].pop(0)
    else: selected['cases'][0] = ['tests.test_plan_source_wire', 'fictional_substitution']
    collection = tmp_path/'COLLECTION.json'; collection.write_text(json.dumps(selected))
    output = HERE/('must-not-publish-'+uuid.uuid4().hex)
    with pytest.raises(AssertionError):
        builder.build(ROOT/'outputs/worktrees/v68-source-wire',
            'c86e7f798f9efa9908b4ff3621127f2a521d67de', collection, output)
    assert not output.exists()
