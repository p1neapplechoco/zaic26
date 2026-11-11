"""Formatting and source-witnessed abbreviations; model qualifiers stay literal."""
import re
import unicodedata

from src.evaluator import normalize_string


def model_key(value: str) -> str:
    return normalize_string(value.casefold() if isinstance(value, str) else value).replace(' ', '')


def canonical_models(values) -> dict[str, str]:
    groups = {}
    aliases = {}
    for value in values:
        key = model_key(value)
        if key:
            groups.setdefault(key, set()).add(value)
        else:
            aliases[value] = value
    for labels in groups.values():
        # Choose an observed NFC display form, deterministically across row order.
        canonical = min((unicodedata.normalize('NFC', label) for label in labels),
                        key=lambda label: (normalize_string(label), label.casefold(), label))
        aliases.update((label, canonical) for label in labels)
    return aliases


def observed_model_aliases(observations):
    """Bind a unique observed initialism only with repeated plate witnesses.

    A shared plate alone cannot equate model names. Numeric/letter variants,
    competing expansions and unrelated labels on the same plates stay separate.
    Formatting aliases need no plate evidence and retain their existing behavior.
    """
    observations = list(observations)
    aliases = canonical_models(model for model, _ in observations)
    labels, plates, on_plate, plate_spellings = {}, {}, {}, {}
    for model, plate in observations:
        canonical = aliases[model]
        labels.setdefault(canonical, set()).add(model)
        if isinstance(plate, str) and plate.strip():
            identity = re.sub(r'[\W_]+', '', plate.upper())
            if identity:
                plates.setdefault(canonical, set()).add(identity)
                on_plate.setdefault(identity, set()).add(canonical)
                plate_spellings.setdefault(identity, set()).add(plate)

    def compatible(short, full):
        short_key, full_key = model_key(short), model_key(full)
        if (not short_key.isalpha() or not 2 <= len(short_key) <= 3 or
                len(full_key) <= len(short_key) or not any(label.isupper() for label in labels[short])):
            return False
        for display in labels[full]:
            words = re.findall(r'[^\W\d_]+|\d+', normalize_string(display))
            if (len(words) >= 2 and all(word.isalpha() for word in words) and
                    ''.join(word[0] for word in words) == short_key):
                return True
        return False

    proposals = {}
    for short in sorted(labels):
        candidates = [full for full in sorted(labels) if compatible(short, full)]
        if len(candidates) != 1:
            continue
        full = candidates[0]
        shared = plates.get(short, set()) & plates.get(full, set())
        if len(shared) < 2:
            continue
        # Another model on an abbreviation's plates is counterevidence. Do not
        # form transitive plate components or resolve an ambiguous identity.
        if any(on_plate[p] - {short, full} for p in plates[short]):
            continue
        proposals[short] = (full, sorted(shared))
    evidence = []
    for short, (full, shared) in sorted(proposals.items()):
        if full in proposals:
            continue
        for label in labels[short]:
            aliases[label] = full
        evidence.append({'alias': short, 'canonical': full, 'shared_plates': shared,
                         'shared_plate_spellings': {plate: sorted(plate_spellings[plate]) for plate in shared},
                         'basis': 'compatible_observed_abbreviation_and_repeated_plate_identity'})
    return aliases, evidence
