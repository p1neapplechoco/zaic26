"""Source-independent counterexamples to merging plate/model graph components."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / 'research/goal096/frozen-v45'))
from src.plan.model_identity import observed_model_aliases


def shared(labels):
    return [(label, plate) for label in labels for plate in ('59A-111.11', '59B-222.22')]


cases = [
    ('permitted_initialism', shared(['SL', 'Sky Lark']), {'SL': 'Sky Lark', 'Sky Lark': 'Sky Lark'}),
    ('displacements', shared(['Nova 125', 'Nova 150']), {'Nova 125': 'Nova 125', 'Nova 150': 'Nova 150'}),
    ('missing_displacement', shared(['Nova', 'Nova 125']), {'Nova': 'Nova', 'Nova 125': 'Nova 125'}),
    ('letter_suffix', shared(['Nova', 'Nova X']), {'Nova': 'Nova', 'Nova X': 'Nova X'}),
    ('word_suffix', shared(['Nova', 'Nova Sport']), {'Nova': 'Nova', 'Nova Sport': 'Nova Sport'}),
    ('symbol_spelling', shared(['Nova α', 'Nova Alpha']), {'Nova α': 'Nova α', 'Nova Alpha': 'Nova Alpha'}),
    ('ambiguous_short_token', shared(['SL', 'Sky Lark', 'Silver Line']),
        {'SL': 'SL', 'Sky Lark': 'Sky Lark', 'Silver Line': 'Silver Line'}),
    ('reused_plates_unrelated', shared(['Cedar', 'Orchid']), {'Cedar': 'Cedar', 'Orchid': 'Orchid'}),
    ('third_model_counterevidence', shared(['SL', 'Sky Lark']) + [('Orchid', '59B-222.22')],
        {'SL': 'SL', 'Sky Lark': 'Sky Lark', 'Orchid': 'Orchid'}),
    ('single_plate_not_repetition', [('SL', '59A-111.11'), ('Sky Lark', '59A-111.11')],
        {'SL': 'SL', 'Sky Lark': 'Sky Lark'}),
    ('transitive_reused_plate_bridge', [('Cedar', '59A-111.11'), ('Nova', '59A-111.11'),
        ('Nova', '59B-222.22'), ('Orchid', '59B-222.22')],
        {'Cedar': 'Cedar', 'Nova': 'Nova', 'Orchid': 'Orchid'}),
]

if __name__ == '__main__':
    receipts = []
    for name, observations, expected in cases:
        actual, evidence = observed_model_aliases(observations)
        assert actual == expected, (name, actual)
        reverse, _ = observed_model_aliases(reversed(observations))
        assert reverse == actual, name
        receipts.append(dict(case=name, synthetic_observations=observations, aliases=actual,
                             witnessed_alias_count=len(evidence)))
    (HERE / 'model-counterexamples.json').write_text(json.dumps({
        'purpose': 'Source-independent identity-policy counterexamples; not question/answer teaching rows.',
        'checked_cases': len(receipts), 'receipts': receipts,
    }, ensure_ascii=False, indent=2) + '\n')
    print(f'{len(receipts)} model-identity counterexamples/controls passed')
