"""Pytest collection-only plugin: preserve the exact candidate JUnit identities."""
import json
import os
from pathlib import Path
from _pytest.junitxml import bin_xml_escape, mangle_test_address


def pytest_collection_finish(session):
    assert session.config.option.collectonly and not session.testsfailed
    cases = []
    for item in session.items:
        names = mangle_test_address(item.nodeid)
        cases.append(['.'.join(names[:-1]), bin_xml_escape(names[-1])])
    assert len(cases) == len({tuple(x) for x in cases})
    target = Path(os.environ['ZAIC26_CASE_CAPTURE'])
    with target.open('x') as stream:
        json.dump({'status': 'COLLECTED_FULL_CANDIDATE_CPU_SELECTION', 'cases': cases}, stream, indent=2)
        stream.write('\n')
