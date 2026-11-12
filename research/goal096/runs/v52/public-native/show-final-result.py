import marimo._code_mode as cm

_code = '''setup_activity_refresh.value
_public_base = Path('/marimo/goal096-v52-public-evaluation')
_public_verified = _public_base / 'root-verification.json'
_public_receipt = json.loads(_public_verified.read_text())
_public_score = _public_receipt['all']
mo.vstack([
    mo.callout(mo.md(f"**V52 full public evaluation — verified PA {_public_score['PA']:.3f}, unselected**\\n\\n{_public_score['correct']} correct; {_public_score['wrong']} wrong; {_public_score['abstain']} abstain / {_public_score['n']} questions.\\n\\nIndependent scoring matches the runner. **V45 remains best at 0.931**; the 0.96 goal remains unmet. Base model; zero optimizer updates."), kind='info'),
    mo.hstack([
        mo.download(data=(_public_base / 'run-v1/submission.jsonl').read_bytes(), filename='v52-76df6424-public1000-submission.jsonl', label='Download V52 answers (0.928, unselected)'),
        mo.download(data=_public_verified.read_bytes(), filename='v52-76df6424-verification.json', label='Download verification'),
    ]),
    mo.md('PA = (correct − wrong) / questions. See the verified public downloads panel for the selected V45 submission.'),
])
'''
async with cm.get_context() as ctx:
    _current = ctx.cells['QhcQ'].code
    assert "_public_base = Path('/marimo/goal096-v52-public-evaluation')" in _current
    ctx.edit_cell('QhcQ', code=_code)
    ctx.run_cell('QhcQ')
mo.status.toast('🏁 All 1,000 answers verified! V45 keeps the crown: 0.931; V52 scored 0.928.', kind='info')
print('V52_FINAL_PANEL_UPDATED')
