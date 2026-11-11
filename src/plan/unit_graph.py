"""Resolve fixed unit ratios without choosing an implicit base for the caller."""
from collections import deque
from fractions import Fraction
import math
import re

from src.agent.canonical import parse_number


def parse_factor_cell(value) -> tuple[float, str | None]:
    """Read a positive ratio and its optional immediate target, e.g. ``25 vỉ``."""
    target = None
    if isinstance(value, str):
        match = re.fullmatch(r"\s*(\d[\d.,]*)(?:\s+([^\W\d_]\w*(?:\s+\w+)*))?\s*", value)
        if not match or not (parsed := parse_number(match[1])):
            raise ValueError(f"invalid conversion factor {value!r}")
        number, target = parsed[0], match[2]
    else:
        if value is None or isinstance(value, (bool, bytes)):
            raise ValueError(f"invalid conversion factor {value!r}")
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid conversion factor {value!r}") from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError("conversion factors must be positive finite numbers")
    return number, target.strip() if target else None


def parse_conversion_cell(value) -> list[tuple[str, str, float]]:
    """Parse every complete ``1 source = factor target`` clause in one cell."""
    if not isinstance(value, str):
        raise ValueError(f"invalid conversion cell {value!r}")
    edges = []
    for clause in value.split(";"):
        clause = re.sub(r"^\s*1(?=[^\W\d_])", "1 ", clause)
        clause = re.sub(r"(=\s*\d[\d.,]*)(?=[^\W\d_])", r"\1 ", clause)
        match = re.fullmatch(r"\s*1\s+([^=;]+?)\s*=\s*(\d[\d.,]*)\s+([^=;]+?)\s*", clause)
        if not match or not match[1].strip() or not match[3].strip():
            raise ValueError(f"invalid conversion clause {clause!r}")
        factor, _ = parse_factor_cell(match[2])
        edges.append((match[1].strip(), match[3].strip(), factor))
    return edges


def conversion_factors(edges, base_unit) -> dict[str, float]:
    """Return base units per unit for edges ``(a, b, n)`` meaning ``1 a = n b``.

    Validate every component, including disconnected ones. Unit spelling is already
    canonical; the caller handles normalization and missing required conversions.
    """
    def valid_unit(unit):
        if not isinstance(unit, str) or not unit.strip():
            raise ValueError('unit names must be nonempty strings')

    valid_unit(base_unit)
    graph = {base_unit: []}
    for edge in edges:
        try:
            a, b, number = edge
        except (TypeError, ValueError) as exc:
            raise ValueError('conversion edges must contain two units and a factor') from exc
        valid_unit(a)
        valid_unit(b)
        if isinstance(number, (bool, str, bytes)):
            raise ValueError('conversion factors must be positive finite numbers')
        try:
            number = float(number)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError('conversion factors must be positive finite numbers') from exc
        if not math.isfinite(number) or number <= 0:
            raise ValueError('conversion factors must be positive finite numbers')
        ratio = Fraction(number)
        graph.setdefault(a, []).append((b, 1 / ratio))
        graph.setdefault(b, []).append((a, ratio))

    # Exact intermediate ratios avoid overflow/underflow from an arbitrary anchor.
    visited = set()
    result = {base_unit: 1.0}
    for root in [base_unit] + sorted(set(graph) - {base_unit}):
        if root in visited:
            continue
        values = {root: Fraction(1)}
        queue = deque([root])
        while queue:
            unit = queue.popleft()
            visited.add(unit)
            for neighbor, multiplier in sorted(graph[unit]):
                predicted = values[unit] * multiplier
                if neighbor not in values:
                    values[neighbor] = predicted
                    queue.append(neighbor)
                    continue
                try:
                    relative = float(predicted / values[neighbor])
                except OverflowError as exc:
                    raise ValueError(f'inconsistent conversion cycle at {unit!r}, {neighbor!r}') from exc
                if not math.isclose(relative, 1.0, rel_tol=1e-9, abs_tol=1e-12):
                    raise ValueError(f'inconsistent conversion cycle at {unit!r}, {neighbor!r}')
        if root == base_unit:
            for unit, value in values.items():
                try:
                    factor = float(value)
                except OverflowError as exc:
                    raise ValueError(f'conversion to {base_unit!r} overflows for {unit!r}') from exc
                if not math.isfinite(factor) or factor <= 0:
                    raise ValueError(f'conversion to {base_unit!r} is not representable for {unit!r}')
                result[unit] = factor
    return result
