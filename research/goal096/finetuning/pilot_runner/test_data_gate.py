import importlib.util
import json
from pathlib import Path

import pytest


def test_filtered_view_excludes_validation_and_does_not_invent_tokens(tmp_path):
    spec = importlib.util.spec_from_file_location('pilot_data_gate', Path(__file__).with_name('data_gate.py'))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    result = mod.prepare(tmp_path / 'view')
    assert result['prospective_train_targets'] == result['retrieval_pool_rows'] == 153
    assert result['prospective_validation_targets'] == 94
    assert result['all_reserved_DEV_contexts_excluded'] == 96
    assert result['pretokenized_current_source_targets'] == 0
    assert result['old_R1_256_allowed'] is False
    with pytest.raises(ValueError, match='validation_in_demonstrations'):
        mod.check_isolation([], [{'business_id': 'b', 'question': 'q', 'as_of_date': 'd'}],
                            [{'business_id': 'b', 'question': 'q', 'as_of_date': 'd'}])
