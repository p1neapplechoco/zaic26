"""Roster identities preserve recorded codes when names would collide."""
import re


class StaffIdentity:
    def __init__(self, src, roles, readme):
        from src.plan.semantic import _resolve, _text, fold
        self.fold = fold
        self.text = _text
        self.targets = {}
        self.aliases = {}
        self.codes = {}
        conventions = fold(readme.get('intro', '')) + ' ' + ' '.join(
            fold(c.get('text', '')) for c in readme.get('conventions', []))
        self.calling_names = bool(re.search(r'\bten goi\b|\bcalling names?\b', conventions))
        rows = []
        for table, columns in roles.items():
            if 'staff_id' not in columns.values() and not (
                    'staff' in columns.values() and set(columns.values()) & {'commission_pct', 'staff_aliases'}):
                continue
            try:
                roster = _resolve(src.data(table), columns, readme=readme)
            except Exception:
                continue  # The relation builder reports unreadable/invalid roster sources.
            rows.extend(roster.to_dict('records'))
        name_codes = {}
        code_names = {}
        reserved = {}
        for row in rows:
            name, code = _text(row.get('staff')), _text(row.get('staff_id'))
            if code:
                self.codes.setdefault(code, set())
                reserved.setdefault(self.key(code), set()).add(code)
            if name and code:
                name_codes.setdefault(self.key(name), set()).add(code)
                code_names.setdefault(code, set()).add(name)
        named = []
        for row in rows:
            name, code = _text(row.get('staff')), _text(row.get('staff_id'))
            if not name:
                continue
            codes = name_codes.get(self.key(name), set())
            # Canonical labels cannot take another recorded identity's code.
            collision = reserved.get(self.key(name), set()) - {code}
            target = code if code and (len(codes) > 1 or collision) else name
            if code:
                self.codes[code].add(target)
            named.append((row, name, code, target))
        for code, targets in self.codes.items():
            if len(code_names.get(code, set())) > 1:
                self.codes[code] = set(code_names[code])
            elif not targets:
                targets.add(code)
        for row, name, code, target in named:
            codes = name_codes.get(self.key(name), set())
            targets = {target} if code or not codes else set().union(*(self.codes[c] for c in codes))
            aliases = {name} | {x.strip() for x in re.split(r'[,;]', _text(row.get('staff_aliases')) or '') if x.strip()}
            if self.calling_names:
                aliases.add(name.split()[-1])
            for alias in aliases:
                self.targets.setdefault(self.key(alias), set()).update(targets)
                self.aliases.setdefault(alias, set()).update(targets)
        for code, targets in self.codes.items():
            self.targets.setdefault(self.key(code), set()).update(targets)
            self.aliases.setdefault(code, set()).update(targets)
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

    def code_matches(self, value):
        return self.codes.get(self.text(value), set())

    def canonical(self, value):
        matches = self.code_matches(value) or self.matches(value)
        return next(iter(matches)) if len(matches) == 1 else value

    def profile(self):
        return {alias: sorted(names) for alias, names in sorted(self.aliases.items())}

    def code_profile(self):
        return {code: sorted(names) for code, names in sorted(self.codes.items())}
