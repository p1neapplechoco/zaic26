"""Bounded declared-source diagnostics. Never an intent or absence certificate."""
import csv
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
from threading import Lock

from src.agent.data_layer import CACHE_VERSION
from src.agent.source_names import declared_files, resolve_sources
from src.plan.run_identity import digest, question_digest
from src.plan.semantic import SEM_VERSION

FILE_BYTES = 2 * 1024 * 1024
META_BYTES = 256 * 1024
SEMANTIC_META_BYTES = 16 * 1024 * 1024
METADATA_READ_BYTES = 2 * (META_BYTES + SEMANTIC_META_BYTES)
READ_BYTES = 16 * 1024 * 1024
PAYLOAD_BYTES = 2048
STAGES = {'scope', 'source', 'execute'}
_ORIGIN = {'sample_index', 'attempt_index', 'stage', 'candidate_sha256'}
_FIELDS = ('id', 'business_id', 'question', 'as_of_date')
_SUPPORTED = {'.md', '.txt', '.csv'}


class _Refused(Exception):
    pass


def _require(value, reason):
    if not value:
        raise _Refused(reason)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _wire(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii')


def _hex(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def _integer(value, low=0):
    return type(value) is int and value >= low


def _name(value):
    return isinstance(value, str) and value not in {'', '.', '..'} and not value.startswith('.') and '/' not in value and '\\' not in value


def _question(q):
    _require(isinstance(q, dict) and all(isinstance(q.get(k), str) and q[k] for k in _FIELDS), 'question_mismatch')
    return tuple(q[k] for k in _FIELDS)


def _origin(origin):
    return isinstance(origin, dict) and set(origin) == _ORIGIN and isinstance(origin['stage'], str) and origin['stage'] in STAGES \
        and _integer(origin['sample_index']) and _integer(origin['attempt_index']) and _hex(origin['candidate_sha256'])


@contextmanager
def _directory(path):
    path = Path(path)
    _require(path.is_absolute() and '..' not in path.parts, 'unsafe_path')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd); fd = child
        yield fd
    finally:
        os.close(fd)


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _read(fd, name, limit, counters=None, *, metadata=False):
    _require(_name(name), 'unsafe_path')
    declared = os.stat(name, dir_fd=fd, follow_symlinks=False)
    _require(stat.S_ISREG(declared.st_mode) and declared.st_nlink == 1, 'unsafe_path')
    _require(declared.st_size <= limit, 'unsupported_limit')
    file = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    try:
        before = os.fstat(file)
        _require(_identity(before) == _identity(declared), 'fingerprint_mismatch')
        _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, 'unsafe_path')
        _require(before.st_size <= limit, 'unsupported_limit')
        if counters is not None:
            report, opened = counters; opened.add(name)
            family = 'metadata' if metadata else 'source'
            report[family+'_files_read'] = len(opened)
            report[family+'_read_operations'] += 1
        chunks = []; size = 0
        while size < before.st_size:
            raw = os.read(file, min(65536, before.st_size - size))
            if not raw:
                break
            chunks.append(raw); size += len(raw)
            _require(size <= limit, 'unsupported_limit')
            if counters is not None:
                report[family+'_bytes_read'] += len(raw)
                _require(report[family+'_bytes_read'] <= (METADATA_READ_BYTES if metadata else READ_BYTES), 'unsupported_limit')
        _require(size == before.st_size and _identity(before) == _identity(os.fstat(file)), 'fingerprint_mismatch')
        return b''.join(chunks), _identity(before)
    finally:
        os.close(file)


def _metadata(path, counters=None, *, semantic=False, recheck=False):
    path = Path(path)
    with _directory(path.parent) as fd:
        raw, identity = _read(fd, path.name, SEMANTIC_META_BYTES if semantic else META_BYTES, counters, metadata=True)
    value = None
    if not recheck:
        value = json.loads(raw)
        _require(isinstance(value, dict), 'inventory_mismatch')
        fields = ('biz', 'status', 'version', 'fingerprint') if semantic else ('business_id', 'fingerprint')
        value = {key: value[key] for key in fields if key in value}
    return value, _sha(raw), identity


def _inventory(fd, meta, semantic, q, readme):
    _require(isinstance(meta, dict) and isinstance(semantic, dict), 'inventory_mismatch')
    _require(meta.get('business_id') == semantic.get('biz') == q['business_id']
        and semantic.get('status') == 'ok' and semantic.get('version') == SEM_VERSION, 'inventory_mismatch')
    fp = meta.get('fingerprint')
    _require(isinstance(fp, list) and fp and fp[0] == CACHE_VERSION and semantic.get('fingerprint') == fp, 'inventory_mismatch')
    _require(len(fp) >= 3 and isinstance(fp[-1], list) and len(fp[-1]) == 3 and fp[-1][0] == 'calendar.csv', 'inventory_mismatch')
    entries = fp[1:-1]
    _require(len(entries) <= 128, 'unsupported_limit')
    expected = {}
    for entry in entries:
        _require(isinstance(entry, list) and len(entry) == 3, 'inventory_mismatch')
        name, size, pin = entry
        _require(_name(name) and name not in expected and _integer(size) and _hex(pin), 'inventory_mismatch')
        expected[name] = (size, pin)
    _check_inventory(fd, expected)
    _require(expected.get('README.md') == (len(readme), _sha(readme)), 'fingerprint_mismatch')
    declared = declared_files(readme.decode('utf-8-sig'))
    _require(all(_name(n) for n in declared), 'unsafe_path')
    identities = resolve_sources(declared, expected)
    _require(set(declared) == {i['declared'] for i in identities.values() if i['declared'] is not None}, 'inventory_mismatch')
    identities['README.md'] = {'declared': 'README.md', 'extracted': 'README.md', 'identity': 'README.md', 'transform': 'exact'}
    return expected, identities


def _check_inventory(fd, expected):
    found = set()
    with os.scandir(fd) as entries:
        for entry in entries:
            _require(entry.name in expected and entry.name not in found, 'inventory_mismatch')
            found.add(entry.name)
    _require(found == set(expected), 'inventory_mismatch')
    for name, (size, _) in expected.items():
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'unsafe_path')
        _require(info.st_size == size, 'fingerprint_mismatch')


def _queries(q, intent):
    text = q['question']; entries = []
    if isinstance(intent, dict) and intent.get('origin') == 'deterministic':
        field = intent.get('fields', {}).get('entities', {})
        if field.get('state') == 'known':
            for e in field.get('evidence', []):
                if isinstance(e, dict) and e.get('source') == 'question':
                    a, b = e.get('start'), e.get('end')
                    if _integer(a) and _integer(b) and 0 <= a < b <= len(text) and text[a:b] == e.get('text'):
                        entries.append({'start': a, 'end': b, 'kind': 'independently_bound_entity'})
    quotes = re.finditer(r'''"([^"\n]+)"|“([^”\n]+)”|'([^'\n]+)'|‘([^’\n]+)’|`([^`\n]+)`|«([^»\n]+)»''', text)
    quoted = []
    for match in quotes:
        group = next(i for i in range(1, 7) if match[i] is not None)
        quoted.append({'start': match.start(group), 'end': match.end(group), 'kind': 'original_quoted_operand'})
    result = []
    for group in (entries, quoted):
        for item in sorted(group, key=lambda e: (-(e['end'] - e['start']), e['start'])):
            value = text[item['start']:item['end']]
            if 2 <= len(value.encode('utf-8')) <= 96 and not any(text[e['start']:e['end']] == value for e in result):
                result.append(item)
            if len(result) == 2:
                return result
    return result


def _window(raw):
    ends = []
    for match in re.finditer(br'\r\n|\r|\n', raw):
        ends.append(match.end())
        if len(ends) == 2048:
            break
    if len(ends) < 2048 and (not ends or ends[-1] < len(raw)):
        ends.append(len(raw))
    return ends


def _fragment(raw, start, end, first, last, record=None):
    value = raw[start:end]
    return {'byte_start': start, 'byte_end': end, 'line_start': first, 'line_end': last,
            'record': record, 'text': value.decode('utf-8'), 'sha256': _sha(value)}


def _text_view(raw, terms):
    raw.decode('utf-8'); ends = _window(raw); start = 0
    for line, end in enumerate(ends, 1):
        text = raw[start:end].decode('utf-8')
        hits = [text.find(term) for term in terms if term in text]
        if hits:
            left = start if end - start <= 256 else start + len(text[:min(hits)].encode('utf-8'))
            right = min(end, left + 256)
            while right > left:
                try:
                    fragment = _fragment(raw, left, right, line, line)
                    return [fragment], [], True, line
                except UnicodeDecodeError:
                    right -= 1
        start = end
    end = min(ends[min(7, len(ends)-1)] if ends else 0, 256)
    while end:
        try:
            last = sum(v < end for v in ends) + 1
            return [_fragment(raw, 0, end, 1, last)], [], False, len(ends)
        except UnicodeDecodeError:
            end -= 1
    return [], [], False, len(ends)


def _csv_view(raw, terms):
    raw.decode('utf-8'); ends = _window(raw)
    window = raw[:ends[-1]] if ends else raw
    reader = csv.reader(io.StringIO(window.decode('utf-8-sig'), newline=''), strict=True)
    header = None; selected = None; scanned = 0; previous = 0
    try:
        for number, row in enumerate(reader, 1):
            scanned += 1; end_line = reader.line_num
            _require(end_line <= len(ends), 'unsupported_limit')
            start = ends[previous-1] if previous else 0
            fragment = _fragment(raw, start, ends[end_line-1], previous+1, end_line, number)
            previous = end_line
            if header is None:
                _require(1 <= len(row) <= 8, 'unsupported_limit')
                header = (row, fragment)
            else:
                _require(len(row) == len(header[0]), 'invalid_csv')
                if selected is None and any(term in cell for term in terms for cell in row):
                    selected = fragment
            if scanned == 2048:
                break
    except csv.Error:
        raise _Refused('unsupported_limit' if len(window) < len(raw) else 'invalid_csv') from None
    if header is None:
        return [], [], False, scanned
    columns = [{'ordinal': i, 'header': value} for i, value in enumerate(header[0], 1)]
    return [header[1]] + ([selected] if selected else []), columns, selected is not None, scanned


def _valid_payload(value, q, origin, inventory):
    try:
        _require(set(value) == {'version', 'trust', 'question_sha256', 'business_sha256', 'inventory_sha256',
            'origin', 'queries', 'scan', 'partial', 'absence_evidence', 'observations'}, 'invalid_batch')
        _require(value['version'] == 1 and value['trust'] == 'UNTRUSTED' and value['partial'] is True
            and value['absence_evidence'] is False and value['question_sha256'] == question_digest(q)
            and value['business_sha256'] == digest(q['business_id']) and value['inventory_sha256'] == inventory
            and _hex(inventory) and _origin(origin) and value['origin'] == origin, 'invalid_batch')
        _require(isinstance(value['queries'], list) and len(value['queries']) <= 2, 'invalid_batch')
        for term in value['queries']:
            _require(set(term) == {'start', 'end', 'kind'} and term['kind'] in {'original_quoted_operand', 'independently_bound_entity'}
                and _integer(term['start']) and _integer(term['end']) and term['start'] < term['end'] <= len(q['question'])
                and 2 <= len(q['question'][term['start']:term['end']].encode()) <= 96, 'invalid_batch')
        scan = value['scan']
        _require(set(scan) == {'files', 'bytes', 'records'} and all(_integer(v) for v in scan.values())
            and scan['files'] <= 4 and scan['bytes'] <= READ_BYTES and scan['records'] <= 8192, 'invalid_batch')
        observations = value['observations']
        _require(isinstance(observations, list) and 1 <= len(observations) <= 2, 'invalid_batch')
        content = fragments = lines = columns = 0
        for observation in observations:
            _require(set(observation) == {'kind', 'source', 'sheet', 'columns', 'fragments'}
                and observation['kind'] in {'text', 'csv'} and observation['sheet'] is None, 'invalid_batch')
            source = observation['source']
            _require(set(source) == {'declared', 'extracted', 'identity', 'file_sha256', 'bytes'}
                and all(_name(source[k]) for k in ('declared', 'extracted', 'identity'))
                and _hex(source['file_sha256']) and _integer(source['bytes']) and source['bytes'] <= FILE_BYTES, 'invalid_batch')
            cols = observation['columns']; columns += len(cols)
            _require(isinstance(cols, list) and (observation['kind'] == 'csv' or not cols), 'invalid_batch')
            for i, column in enumerate(cols, 1):
                _require(set(column) == {'ordinal', 'header'} and column['ordinal'] == i and isinstance(column['header'], str), 'invalid_batch')
            parts = observation['fragments']; _require(isinstance(parts, list) and parts, 'invalid_batch')
            for part in parts:
                _require(set(part) == {'byte_start', 'byte_end', 'line_start', 'line_end', 'record', 'text', 'sha256'}, 'invalid_batch')
                _require(all(_integer(part[k], 1 if k.startswith('line') else 0) for k in ('byte_start', 'byte_end', 'line_start', 'line_end'))
                    and part['line_start'] <= part['line_end'] and part['byte_start'] < part['byte_end'] <= source['bytes']
                    and isinstance(part['text'], str), 'invalid_batch')
                raw = part['text'].encode('utf-8'); content += len(raw); fragments += 1
                lines += part['line_end'] - part['line_start'] + 1
                _require(part['byte_end'] - part['byte_start'] == len(raw) and part['sha256'] == _sha(raw), 'invalid_batch')
                _require(_integer(part['record'], 1) if observation['kind'] == 'csv' else part['record'] is None, 'invalid_batch')
            if observation['kind'] == 'csv':
                _require(parts[0]['record'] == 1 and parts[0]['line_start'] == 1 and cols, 'invalid_batch')
                header = list(csv.reader(io.StringIO(parts[0]['text'].lstrip('\ufeff'), newline=''), strict=True))
                _require(len(header) == 1 and header[0] == [c['header'] for c in cols], 'invalid_batch')
        _require(content <= 256 and fragments <= 2 and lines <= 8 and columns <= 8 and len(_wire(value)) <= PAYLOAD_BYTES, 'unsupported_limit')
        return True
    except (ValueError, TypeError, KeyError, UnicodeError, _Refused, csv.Error):
        return False


@dataclass(frozen=True)
class SourceObservationBatch:
    _question: tuple
    _origin: tuple
    _inventory: str
    _wire: bytes

    def payload(self, q, origin):
        try:
            if _question(q) != self._question or not _origin(origin) or tuple(origin[k] for k in sorted(_ORIGIN)) != self._origin:
                return None
            frozen = dict(zip(_FIELDS, self._question))
            value = json.loads(self._wire)
            return value if _valid_payload(value, frozen, dict(origin), self._inventory) else None
        except (ValueError, TypeError, _Refused):
            return None


class QuestionInspection:
    def __init__(self, q, *, business_root, db_meta_path, semantic_meta_path):
        self._question = _question(q)
        self._root, self._meta, self._semantic = (Path(p).absolute() for p in (business_root, db_meta_path, semantic_meta_path))
        self._lock = Lock(); self._used = False
        self._report = {'spent': False, 'status': 'unused'}

    @property
    def report(self):
        return json.loads(_wire(self._report))

    def bound_to(self, q, *, business_root, db_meta_path, semantic_meta_path):
        try:
            return _question(q) == self._question and _name(q['business_id']) and all(
                original.absolute() == Path(current).absolute() for original, current in zip(
                    (self._root, self._meta, self._semantic), (business_root, db_meta_path, semantic_meta_path)))
        except (ValueError, TypeError, _Refused):
            return False

    def collect(self, q, *, deterministic_intent, origin):
        if not _origin(origin):
            return None
        with self._lock:
            if self._used:
                return None
            self._used = True
        self._report = {'spent': True, 'status': 'refused', 'reason': 'inspection_error', 'origin': dict(origin),
            'unsupported_formats': {}, 'limitations': [], 'source_bytes_read': 0, 'source_files_read': 0,
            'source_read_operations': 0, 'records_scanned': 0,
            'metadata_files_read': 0, 'metadata_read_operations': 0, 'metadata_bytes_read': 0}
        try:
            _require(_question(q) == self._question, 'question_mismatch')
            _require(_name(q['business_id']) and self._root.name == q['business_id'] and self._root.parent.name == 'data'
                and self._meta.name == q['business_id']+'.meta.json' and self._semantic.name == q['business_id']+'.semantic.json', 'unsafe_path')
            batch = self._collect(dict(zip(_FIELDS, self._question)), deterministic_intent, dict(origin))
            _require(_question(q) == self._question, 'question_mismatch')
            return batch
        except _Refused as error:
            self._report.update(status='refused', reason=error.args[0])
        except (OSError, ValueError, TypeError, KeyError, UnicodeError, IndexError, AttributeError, RecursionError):
            pass
        return None

    def _collect(self, q, intent, origin):
        counters = self._report, set()
        metadata_counters = self._report, set()
        meta, meta_sha, meta_stat = _metadata(self._meta, metadata_counters)
        semantic, sem_sha, sem_stat = _metadata(self._semantic, metadata_counters, semantic=True)
        queries = _queries(q, intent); terms = [q['question'][e['start']:e['end']] for e in queries]
        with _directory(self._root) as fd:
            root_stat = os.fstat(fd)
            readme, readme_stat = _read(fd, 'README.md', FILE_BYTES, counters)
            expected, identities = _inventory(fd, meta, semantic, q, readme)
            inventory = digest({'business_id': q['business_id'], 'files': expected, 'identities': identities,
                'metadata': meta_sha, 'semantic_metadata': sem_sha})
            self._report['inventory_sha256'] = inventory
            buffers = {'README.md': (readme, readme_stat)}
            formats = self._report['unsupported_formats']
            names = []
            for name, identity in identities.items():
                if identity['declared'] is None:
                    continue
                suffix = Path(name).suffix.lower()
                if suffix not in _SUPPORTED:
                    key = suffix if suffix in {'.xlsx', '.xls', '.sqlite', '.sqlite3', '.db', '.pdf'} else 'other'
                    formats[key] = formats.get(key, 0) + 1
                elif name != 'README.md':
                    names.append(name)
            names.sort(key=lambda n: (not any(term in {identities[n]['declared'], identities[n]['identity'], n} for term in terms), identities[n]['identity']))
            for name in names:
                if len(buffers) == 4:
                    break
                if expected[name][0] > FILE_BYTES:
                    self._report['limitations'].append('unsupported_limit'); continue
                raw, info = _read(fd, name, FILE_BYTES, counters)
                _require((len(raw), _sha(raw)) == expected[name], 'fingerprint_mismatch')
                buffers[name] = raw, info
            candidates = []; previews = []
            for name, (raw, _) in buffers.items():
                try:
                    parts, columns, hit, scanned = (_csv_view if Path(name).suffix.lower() == '.csv' else _text_view)(raw, terms)
                    self._report['records_scanned'] += scanned
                    if parts:
                        identity = identities[name]
                        observation = {'kind': 'csv' if columns else 'text', 'sheet': None, 'columns': columns,
                            'source': {k: identity[k] for k in ('declared', 'extracted', 'identity')}, 'fragments': parts}
                        observation['source'].update(file_sha256=expected[name][1], bytes=len(raw))
                        (candidates if hit else previews).append(observation)
                except UnicodeError:
                    self._report['limitations'].append('invalid_utf8')
                except _Refused as error:
                    self._report['limitations'].append(error.args[0])
            for name, (raw, info) in buffers.items():
                checked, final_info = _read(fd, name, FILE_BYTES, counters)
                _require(checked == raw and info == final_info, 'fingerprint_mismatch')
            for path, before, info, is_semantic in [(self._meta, meta_sha, meta_stat, False), (self._semantic, sem_sha, sem_stat, True)]:
                _, after, final_info = _metadata(path, metadata_counters, semantic=is_semantic, recheck=True)
                _require(after == before and info == final_info, 'fingerprint_mismatch')
            _check_inventory(fd, expected)
            with _directory(self._root) as current:
                _require((os.fstat(current).st_dev, os.fstat(current).st_ino) == (root_stat.st_dev, root_stat.st_ino), 'fingerprint_mismatch')
            _require(self._report['source_bytes_read'] <= READ_BYTES, 'unsupported_limit')
            selected = []
            payload = {'version': 1, 'trust': 'UNTRUSTED', 'question_sha256': question_digest(q),
                'business_sha256': digest(q['business_id']), 'inventory_sha256': inventory, 'origin': dict(origin),
                'queries': queries, 'scan': {'files': len(buffers), 'bytes': self._report['source_bytes_read'], 'records': self._report['records_scanned']},
                'partial': True, 'absence_evidence': False, 'observations': selected}
            for observation in candidates or [o for o in previews if o['source']['extracted'] == 'README.md' or o['kind'] == 'csv']:
                payload['observations'] = selected + [observation]
                if _valid_payload(payload, q, origin, inventory):
                    selected.append(observation)
                else:
                    self._report['limitations'].append('unsupported_limit')
            self._report.update(status='observed' if selected else 'empty', reason='partial_view',
                selection='literal' if candidates else 'preview', limitations=sorted(set(self._report['limitations'])))
            payload['observations'] = selected
            if not selected or not _valid_payload(payload, q, origin, inventory):
                self._report['status'] = 'empty'
                return None
            raw = _wire(payload)
            self._report.update(payload_sha256=_sha(raw), payload_bytes=len(raw),
                source_sha256=[o['source']['file_sha256'] for o in selected],
                citation_sha256=[f['sha256'] for o in selected for f in o['fragments']])
            return SourceObservationBatch(self._question, tuple(origin[k] for k in sorted(_ORIGIN)), inventory, raw)
