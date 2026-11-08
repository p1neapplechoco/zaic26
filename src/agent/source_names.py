"""Verified README identities; physical paths are never renamed or guessed."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable


def declared_files(readme: str) -> list[str]:
    names = re.findall(r"^## Cột trong `([^`]+)`", readme, re.M)
    sections = re.split(r"^## (.*)$", readme, flags=re.M)
    for title, body in zip(sections[1::2], sections[2::2]):
        if title.strip() == "File":
            names.extend(re.findall(r"^- `([^`]+)`", body, re.M))
    return sorted(set(names))


def _variants(physical: str) -> dict[str, str]:
    variants = {unicodedata.normalize("NFC", physical): "NFC"}
    for encoding in ("cp437", "cp850"):
        try:
            decoded = physical.encode(encoding).decode("utf-8")
            if decoded.encode("utf-8").decode(encoding) == physical:
                variants.setdefault(unicodedata.normalize("NFC", decoded), f"{encoding}→utf-8; NFC")
        except UnicodeError:
            pass
    return variants


def resolve_sources(declared: Iterable[str], physical: Iterable[str]) -> dict[str, dict]:
    """Refuse both multiple README candidates and multiple extracted identities per declaration."""
    declared = sorted(set(declared))
    out, bound = {}, {}
    for name in sorted(set(physical)):
        candidates = {}
        for candidate, transform in _variants(name).items():
            for template in declared:
                pattern = r"\d+".join(re.escape(p) for p in re.split(r"<[^>]+>", unicodedata.normalize("NFC", template)))
                if re.fullmatch(pattern, candidate):
                    candidates.setdefault(template, (candidate, transform))
        if len(candidates) > 1:
            raise ValueError(f"Ambiguous source identity {name!r}: {sorted(candidates)!r}")
        if not candidates:
            out[name] = {"extracted": name, "declared": None, "identity": name, "transform": None}
            continue
        template, (identity, transform) = next(iter(candidates.items()))
        # Templates permit several months, but two paths representing the same month do not.
        key = (template, identity)
        if key in bound and bound[key] != name:
            raise ValueError(f"Ambiguous source identity {template!r}: {bound[key]!r}, {name!r}")
        bound[key] = name
        out[name] = {"extracted": name, "declared": template, "identity": identity,
                     "transform": "exact" if name == identity else transform}
    return out
