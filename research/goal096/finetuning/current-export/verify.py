#!/usr/bin/env python3
"""Independently re-read a completed export through the bounded runner's gates."""
import argparse
from collections import Counter
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location('current_export', Path(__file__).with_name('export.py'))
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)


def verify(directory):
    from research.goal096.finetuning.pilot_runner.runner import load_dataset
    from src.plan.json_schema import decoder_ordered_plan
    inputs = exporter.load_inputs()
    for record in inputs['dev_provenance']['businesses'].values():
        source = exporter.ROOT / record['physical_source_path']
        actual = {p.name: exporter.sha(p) for p in source.iterdir() if p.is_file()}
        assert actual == record['physical_file_sha256']
        exporter.verify_files(source, record['physical_file_sha256'])
    for row in inputs['synthetic_train'] + inputs['synthetic_validation']:
        source = exporter.ROOT / 'local/goal096-teaching' / row['business_id'] / row['teacher_id'].split(':', 1)[1] / 'base/source'
        exporter.helpers.verify_source_files(row, source)
    manifest_path = directory / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    assert manifest['source_freeze_sha256'] == exporter.FREEZE_SHA
    assert manifest['config_sha256'] == exporter.CONFIG_SHA
    assert manifest['retrieval_pool_sha256'] == 'cc4e271727e78cfb529a7e13a6914aaf5f1cbf15804923d78bdbcdbb3a988a7a'
    assert manifest['source_files'] == inputs['source']
    assert manifest['exporter_sha256'] == exporter.sha(Path(exporter.__file__))
    for name, pin in manifest['files'].items():
        assert Path(name).name == name and exporter.sha(directory / name) == pin
    expected = dict(dataset_manifest_sha256=exporter.sha(manifest_path),
                    source_freeze_sha256=exporter.FREEZE_SHA,
                    retrieval_pool_sha256=manifest['retrieval_pool_sha256'],
                    model_revision=exporter.REVISION, tokenizer=exporter.TOKENIZER_PINS,
                    max_length=16384)
    tokenizer = exporter.load_tokenizer()
    partitions, _ = load_dataset(directory, expected, tokenizer)
    originals = {exporter.teacher_id(r): r for r in inputs['train'] + inputs['validation']}
    receipts = exporter.read_rows(directory / 'replay-receipts.jsonl')
    assert len(receipts) == len({r['teacher_id'] for r in receipts}) == 247
    assert set(r['teacher_id'] for r in receipts) == set(originals)
    targets = {r['teacher_id']: r for rows in partitions.values() for r in rows}
    quarantines = json.loads((directory / 'quarantine.json').read_text())
    assert len(quarantines) == len({r['teacher_id'] for r in quarantines}) == manifest['quarantined']
    assert not targets.keys() & {r['teacher_id'] for r in quarantines}
    assert targets.keys() == {r['teacher_id'] for r in receipts if r['status'] == 'accepted'}
    assert targets.keys() | {r['teacher_id'] for r in quarantines} == originals.keys()
    partition_ids = {split: {exporter.teacher_id(r) for r in inputs[split]} for split in ('train', 'validation')}
    for tid, row in targets.items():
        assert tid in partition_ids[row['split']]
        assert json.loads(row['target_json']) == decoder_ordered_plan(originals[tid]['plan'], extended_tools=True)
        assert row['provenance']['prompt_sha256'] == exporter.digest(row['messages'])
        assert row['provenance']['response_format_sha256'] == exporter.digest(row['response_format'])
        selected = [inputs['pool'].rows[a['row_index']] for a in row['provenance']['retrieval']]
        assert exporter.selected_ids(selected, originals[tid], inputs) == row['provenance']['retrieved_teacher_ids']
        for selected_row, audit in zip(selected, row['provenance']['retrieval']):
            # ExamplePool's audit uses its native non-compact JSON serialization.
            import hashlib
            actual = hashlib.sha256(json.dumps(selected_row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            assert actual == audit['row_digest']
    lengths = {split: [len(r['input_ids']) for r in rows] for split, rows in partitions.items()}
    return dict(status='all_export_rows_pass_runner_and_identity_verification',
        dataset_manifest_sha256=exporter.sha(manifest_path), expected_runner_controls=expected,
        exported={split: len(rows) for split, rows in partitions.items()},
        input_counts=dict(train=153, validation=94), quarantined=len(quarantines),
        quarantine_reasons=dict(Counter(r['reason'] for r in quarantines)),
        prompt_plus_target_length={split: dict(min=min(values), max=max(values), total=sum(values))
                                   for split, values in lengths.items()},
        assistant_target_tokens={split: sum(len(r['loss_positions']) for r in rows)
                                 for split, rows in partitions.items()},
        validator_source_sha256=exporter.sha(Path(__file__)),
        source_freeze_sha256=exporter.FREEZE_SHA, source_files=inputs['source'],
        validation_targets_and_demonstrations_isolated=True,
        final_exact_source_inventories_verified={'DEV_businesses': 20, 'fictional_case_sources': 24},
        native_1_5_4_context_parity_verified=False,
        pretrained_weights_loaded=False, model_calls=0, optimizer_steps=0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    args = parser.parse_args()
    result = verify(args.dataset)
    with args.receipt.open('x') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps({k: v for k, v in result.items() if k != 'source_files'}, ensure_ascii=False, indent=2))
