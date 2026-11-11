"""Roster-backed staff identities; output labels retain the recorded full name."""
import re


class StaffIdentity:
    def __init__(self, src, roles, readme):
        from src.plan.semantic import _resolve, _text, fold
        self.fold = fold
        self.targets = {}
        self.aliases = {}
        conventions = fold(readme.get('intro', '')) + ' ' + ' '.join(
            fold(c.get('text', '')) for c in readme.get('conventions', []))
        self.calling_names = bool(re.search(r'\bten goi\b|\bcalling names?\b', conventions))
        for table, columns in roles.items():
            if 'staff' not in columns.values() or not set(columns.values()) & {'commission_pct', 'staff_aliases', 'staff_id'}:
                continue
            try:
                roster = _resolve(src.data(table), columns, readme=readme)
            except Exception:
                continue  # The relation builder reports unreadable/invalid roster sources.
            for row in roster.to_dict('records'):
                name = _text(row.get('staff'))
                if not name:
                    continue
                aliases = {name} | {x.strip() for x in re.split(r'[,;]', _text(row.get('staff_aliases')) or '') if x.strip()}
                if code := _text(row.get('staff_id')):
                    aliases.add(code)
                if self.calling_names:
                    aliases.add(name.split()[-1])
                for alias in aliases:
                    self.targets.setdefault(self.key(alias), set()).add(name)
                    self.aliases.setdefault(alias, set()).add(name)
        # A bare ledger calling name anchors the fixed Vietnamese address forms.
        observed = set()
        for table, columns in roles.items():
            if 'staff' not in columns.values():
                continue
            try:
                values = _resolve(src.data(table), columns, readme=readme).get('staff', [])
            except Exception:
                continue
            for value in values:
                name = _text(value)
                if name:
                    observed.add(name)
        bare = set()
        for table, columns in roles.items():
            if 'staff' not in columns.values() or set(columns.values()) & {'commission_pct', 'staff_aliases', 'staff_id'}:
                continue
            try:
                bare.update(self.key(name) for name in _resolve(src.data(table), columns, readme=readme).get('staff', [])
                            if _text(name))
            except Exception:
                continue
        if self.calling_names:
            for name in observed:
                key = self.key(name)
                plain = re.sub(r'^(?:a(?:\.\s*|\s+)|anh\s+)', '', key)
                if plain != key and plain in bare and plain in self.targets:
                    self.targets.setdefault(key, set()).update(self.targets[plain])
        # Keep observed spellings resolvable even after their group value changes.
        for name in set(self.aliases) | observed:
            if self.key(name) in self.targets:
                self.aliases[name] = set(self.targets[self.key(name)])

    def key(self, value):
        return self.fold(value)

    def matches(self, value):
        return self.targets.get(self.key(value), set())

    def canonical(self, value):
        matches = self.matches(value)
        return next(iter(matches)) if len(matches) == 1 else value

    def profile(self):
        return {alias: sorted(names) for alias, names in sorted(self.aliases.items())}
