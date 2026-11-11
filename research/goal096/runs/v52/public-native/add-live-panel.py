import marimo._code_mode as cm

_panel_code = '''setup_activity_refresh.value
_public_base = Path('/marimo/goal096-v52-public-evaluation')
_public_run = _public_base / 'run-v1'
_public_launch = json.loads((_public_base / 'inference-launch.json').read_text())
_public_journal = _public_run / 'attempt-records.jsonl'
_public_completed = sum(1 for _line in _public_journal.open('rb') if _line.endswith(b'\\n')) if _public_journal.exists() else 0
_public_process = Path('/proc') / str(_public_launch['pid'])
_public_live = False
if _public_process.exists():
    _public_stat = (_public_process / 'stat').read_text().rsplit(')', 1)[1].split()
    _public_live = int(_public_stat[19]) == _public_launch['start_ticks'] and _public_stat[0] not in {'Z', 'X'}
_public_verified = _public_base / 'root-verification.json'
if _public_verified.exists():
    _public_receipt = json.loads(_public_verified.read_text())
    _public_score = _public_receipt['all']
    mo.vstack([
        mo.callout(mo.md(f"**V52 public evaluation — verified PA {_public_score['PA']:.3f}**\\n\\n{_public_score['correct']} correct; {_public_score['wrong']} wrong; {_public_score['abstain']} abstain / {_public_score['n']} questions."), kind='success'),
        mo.download(data=(_public_run / 'submission.jsonl').read_bytes(), filename='v52-public1000-submission.jsonl', label='Download V52 evaluation answers'),
        mo.download(data=_public_verified.read_bytes(), filename='v52-public-verification.json', label='Download verification'),
    ])
else:
    _public_state = 'running' if _public_live else 'awaiting verification'
    mo.callout(mo.md(f"**V52 full public evaluation — {_public_state}**\\n\\n{_public_completed:,} completed attempt records / 1,000 questions. The score is pending full completion and independent verification.\\n\\nClosed intent response protocol; base model; zero optimizer updates. V52 matched V45 on DEV88 (87 correct, one wrong). Best verified public PA remains **V45 0.931**."), kind='info')
'''
async with cm.get_context() as ctx:
    _existing = [c for c in ctx.cells if c.name == 'goal096_v52_live_evaluation']
    assert not _existing, 'Read current cell before editing an existing panel'
    _cid = ctx.create_cell(_panel_code, name='goal096_v52_live_evaluation', hide_code=False)
    ctx.run_cell(_cid)
    print('V52_PUBLIC_PANEL_CREATED=' + _cid)
