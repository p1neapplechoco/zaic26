"""Offline token-ID and opaque-wire audit. No src imports, prompt decoding or HTTP."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import statistics

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT/'research/goal096/runs/clean-dev-full-length-hf/actual-length-full'
INPUT = ROOT/'research/goal096/runs/clean-dev-full-input-hf/actual-input-full/out/full'
HERE = Path(__file__).resolve().parent
STRING = re.compile(rb'"(?:[^"\\]|\\.)*"')
TOKEN = re.compile(rb'"(?:[^"\\]|\\.)*"|[^\s]')


def require(ok, reason):
    if not ok: raise ValueError(reason)


def sha_bytes(raw): return hashlib.sha256(raw).hexdigest()
def sha(path):
    require(path.is_file() and not path.is_symlink(), 'regular evidence file')
    with path.open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()
def digest(obj): return sha_bytes(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())
def read(path): return json.loads(path.read_bytes())


def end(raw, pos):
    while raw[pos] in b' \r\n\t': pos += 1
    if raw[pos] == 34: return STRING.match(raw, pos).end()
    if raw[pos] in b'[{':
        stack = [raw[pos]]; pos += 1
        while stack:
            char = raw[pos]
            if char == 34: pos = STRING.match(raw, pos).end(); continue
            if char in b'[{': stack.append(char)
            elif char in b']}': require((stack.pop(), char) in {(91, 93), (123, 125)}, 'JSON nesting')
            pos += 1
        return pos
    while pos < len(raw) and raw[pos] not in b',]} \r\n\t': pos += 1
    return pos


def members(raw):
    require(raw[0] == 123, 'JSON object'); pos = 1
    while True:
        while raw[pos] in b' ,\r\n\t': pos += 1
        if raw[pos] == 125: return
        stop = end(raw, pos); key = json.loads(raw[pos:stop]); pos = stop
        while raw[pos] in b' :\r\n\t': pos += 1
        stop = end(raw, pos); yield key, raw[pos:stop]; pos = stop


def canonical(raw):
    # Preserve every quoted UTF8 byte/escape; normalize only JSON separator spaces.
    return b''.join(m[0] + (b' ' if m[0] in {b',', b':'} else b'') for m in TOKEN.finditer(raw))


def wire(raw):
    fields = {k: v for k, v in members(raw) if k in {'model', 'messages', 'extra_body', 'chat_template_kwargs', 'max_tokens'}}
    extra = dict(members(fields.get('extra_body', b'{}')))
    require(not ('chat_template_kwargs' in fields and 'chat_template_kwargs' in extra), 'ambiguous template kwargs')
    kwargs = fields.get('chat_template_kwargs', extra.get('chat_template_kwargs'))
    require(kwargs is not None, 'template kwargs')
    body = (b'{"model": ' + canonical(fields['model']) + b', "messages": ' + canonical(fields['messages'])
        + b', "add_generation_prompt": true, "add_special_tokens": false, "chat_template_kwargs": ' + canonical(kwargs) + b'}')
    return body, json.loads(fields['max_tokens']) if 'max_tokens' in fields else None


def response(raw):
    fields = dict(members(raw))
    return {k: json.loads(fields[k]) for k in ('count', 'tokens', 'max_model_len')}, 'usage' in fields


def summary(values):
    values = sorted(values); n = len(values); position = .95 * (n - 1); low = math.floor(position); high = math.ceil(position)
    return {'n': n, 'min': values[0], 'max': values[-1], 'median': statistics.median(values),
        'p95_floor_index': values[low], 'p95_linear': values[low] + (values[high] - values[low]) * (position - low),
        'p95_nearest_rank': values[math.ceil(.95 * n) - 1], 'above_8192': sum(v > 8192 for v in values),
        'above_16384': sum(v > 16384 for v in values)}


def main():
    # Fictional byte-normalization characterization; no real prompt strings decoded.
    fake = {'model': 'fictional', 'messages': [{'role': 'user', 'content': 'fictional—\\n"x"'}],
            'extra_body': {'chat_template_kwargs': {'enable_thinking': True}}, 'max_tokens': 4096}
    wanted = {k: fake[k] for k in ('model', 'messages')}
    wanted.update(add_generation_prompt=True, add_special_tokens=False, chat_template_kwargs={'enable_thinking': True})
    require(wire(json.dumps(fake, ensure_ascii=False, indent=2).encode())[0] == json.dumps(wanted, ensure_ascii=False).encode(), 'fictional opaque wire normalization')
    length_path, capture_path = BASE/'out/full/LENGTHS.json', INPUT/'CAPTURE.json'
    require(sha(length_path) == '5e506cde80981b7f2d8f1386a79dbd0b1021269168518fe3f71a200f1ac146b9', 'actual LENGTHS pin')
    require(sha(capture_path) == '14b818f28a0c33e874f80a8980cb4f3c12ca826dc42ff1531df2ee7269179f7d', 'actual full CAPTURE pin')
    d, capture = read(length_path), read(capture_path)
    launch, result, service = read(BASE/'child-launch.json'), read(BASE/'child-result.json'), read(BASE/'service-before.json')
    require(all(result[k] == v for k, v in launch.items()) and type(result['returncode']) is int and result['returncode'] == 0, 'actual launch/result rc')
    require({k: launch[k] for k in ('pid', 'pgid', 'start_ticks')} == {'pid': 25744, 'pgid': 25743, 'start_ticks': 3396943}, 'actual child birth')
    source_pin = '981ad0d7a9238dcf7ef7f567d70f4cec04faf32bd9b6259e6143b3b5999839ab'
    require(sha(BASE/'measure.py') == sha(HERE/'measure.py') == launch['script_sha256'] == d['script_sha256'] == source_pin, 'actual reviewed script')
    require(result['service_before_after_unchanged'] is True and result['service'] == service
            and (service['pid'], service['start_ticks']) == (3089, 212167), 'unchanged service identity')
    require(d['status'] == 'token_length_format_parity_only' and d['exact_canary_ID_calibration'] is True
        and d['inputs_before_after_unchanged'] is True and d['captured_receipt_sha256'] == sha(capture_path)
        and d['generation_calls'] == d['model_library_weight_imports'] == d['targets'] == 0
        and d['semantic_certification'] is False and d['prompt_truncation'] is False, 'tokenization-only status')
    require(d['full_capture_rows'] == capture['rows'] and d['capture_route_counts'] == capture['route_counts']
        and (d['training_universe'], d['validation_universe'], d['measurement_requests_planned']) == (1414, 394, 1808), 'unchanged full denominator/route ledger')
    selected = [r for r in capture['rows'] if r['route'] == 'captured_initial_transport']
    measured, receipts = d['measured'], d['HTTP_receipts']
    require(len(selected) == len(measured) == len({m['id'] for m in measured}) == 1808
        and len(receipts) == d['tokenization_HTTP_calls_started'] == 1810 == d['maximum_total_tokenization_HTTP_calls'], 'exact selected and physical HTTP count')
    labels = ['thinking-off', 'thinking-on'] + ['full-' + str(i).zfill(4) for i in range(1808)]
    require([r['label'] for r in receipts] == labels, 'exact ordered HTTP routes')
    raw_pins, request_pins, groups, all_counts = {}, {}, {'train': [], 'validation': []}, []
    context_counts, usage_fields, overflows = Counter(), 0, 0
    for index, receipt in enumerate(receipts):
        label = labels[index]; response_path = BASE/'out/full'/(label + '.response.json'); raw = response_path.read_bytes()
        require(len(raw) == receipt['response_bytes'] <= 2 * 1024 * 1024 and sha_bytes(raw) == receipt['response_sha256']
            and receipt['http_status'] == 200 and receipt['finished_ns'] >= receipt['started_ns'], 'raw response HTTP/size/hash/time')
        if index: require(receipt['started_ns'] >= receipts[index-1]['finished_ns'], 'sequential physical HTTP calls')
        reply, has_usage = response(raw); usage_fields += has_usage
        ids, count, context = reply['tokens'], reply['count'], reply['max_model_len']
        require(isinstance(ids, list) and ids and all(type(x) is int and x >= 0 for x in ids)
            and type(count) is int and count == len(ids) and type(context) is int and context == 32768, 'ordered integer IDs/count/context')
        token_hash = sha_bytes(json.dumps(ids, separators=(',', ':')).encode()); context_counts[context] += 1
        if index < 2:
            fixture = ROOT/'research/goal096/runs/clean-dev-prompt-length-tools/fixtures'/(label + '.response.json')
            expected = read(fixture)['prompt_token_ids']; require(ids == expected and len(ids) == (26 if index == 0 else 29), 'exact26/29 calibration arrays')
            info = d['calibration'][index]; require(info['condition'] == label and info['exact_ids_equal'] is True, 'calibration condition')
            request_path = BASE/'out/full'/(label + '.request.json'); request_raw = request_path.read_bytes()
            require(sha_bytes(request_raw) == receipt['request_sha256'], 'raw fictional calibration HTTP body')
        else:
            row, info = selected[index-2], measured[index-2]
            require(info['id'] == row['id'] and info['fold'] == row['fold']
                and info['original_request_file'] == row['request_file'] and info['original_request_sha256'] == row['request_sha256'], 'measurement identity/fold/upstream request join')
            original_path = INPUT/row['request_file']; original_raw = original_path.read_bytes()
            require(sha_bytes(original_raw) == row['request_sha256'], 'opaque upstream request bytes')
            body, completion = wire(original_raw)
            require(sha_bytes(body) == receipt['request_sha256'] and completion == info['requested_completion_tokens'] == row['attempt']['requested_max_tokens'] == 4096, 'independent opaque HTTP payload hash/budget')
            require(info['requested_full_budget_fits'] is (count + completion <= context), 'original full budget fit')
            overflows += count + completion > context; groups[row['fold']].append(count); all_counts.append(count)
            request_pins[row['request_file']] = row['request_sha256']
        require(info['prompt_tokens'] == count and info['max_model_len'] == context and info['token_ID_sha256'] == token_hash
            and info['above_8192'] is (count > 8192) and info['above_16384'] is (count > 16384)
            and info['prompt_exceeds_context'] is (count > context), 'stored length/hash/threshold consistency')
        raw_pins[label + '.response.json'] = receipt['response_sha256']
    output_pins = result['output_files']
    actual_outputs = {str(p.relative_to(BASE)): p for p in (BASE/'out').rglob('*') if p.is_file()}
    require(set(actual_outputs) == set(output_pins) and len(actual_outputs) == 1813, 'exact1813 output membership')
    for name, path in actual_outputs.items():
        require(not path.is_symlink() and path.stat().st_size == output_pins[name]['bytes'] and sha(path) == output_pins[name]['sha256'], 'actual child output file pin')
    require(sum(p.is_file() for p in BASE.rglob('*')) == 1820 and not any(p.is_symlink() for p in BASE.rglob('*')), 'actual1820 regular artifact closure')
    require(sha(length_path) == '5e506cde80981b7f2d8f1386a79dbd0b1021269168518fe3f71a200f1ac146b9'
        and sha(capture_path) == '14b818f28a0c33e874f80a8980cb4f3c12ca826dc42ff1531df2ee7269179f7d', 'metadata unchanged during audit')
    report = {'status': 'PASS_INDEPENDENT_FULL_TOKENIZATION_CLOSURE', 'LENGTHS_sha256': sha(length_path), 'CAPTURE_sha256': sha(capture_path),
        'script_sha256': source_pin, 'actual_process': {k: launch[k] for k in ('pid', 'pgid', 'start_ticks')}, 'actual_returncode': 0,
        'service_before_after': service, 'http_calls': 1810, 'calibration_calls': 2, 'measured': 1808,
        'exact_raw_response_arrays_lengths_hashes_context_and_receipts_verified': 1810,
        'independently_reconstructed_measurement_HTTP_body_hashes_without_prompt_decoding': 1808,
        'raw_reply_usage_fields': usage_fields, 'generation_calls': 0, 'context_counts': dict(context_counts), 'completion_budget': 4096,
        'aggregates': {k: summary(v) for k, v in groups.items()}, 'all': summary(all_counts), 'full_budget_overflows': overflows,
        'raw_response_pin_map_sha256': digest(raw_pins), 'upstream_request_pin_map_sha256': digest(request_pins),
        'all1808_identity_fold_original_request_joins_match': True, 'all1813_child_output_members_match_actual_pins': True,
        'all1820_regular_downloaded_members': True, 'request_prompt_string_decodes': 0, 'native_model_HTTP_calls_by_reviewer': 0,
        'limits': ['Lengths describe the supplied study inputs under this pinned chat-template/tokenizer service, not teacher correctness or target validity.',
            'No client clipping occurs; short exact-ID calibration and observed returned arrays do not independently prove every arbitrary-long server truncation/default/schema effect.',
            'No generation usage or model replies were produced; /tokenize count is independently checked against returned ID-array length.',
            'p95_floor_index uses sorted[floor(.95*(n-1))]; linear and nearest-rank alternatives are included explicitly.']}
    output = HERE/'ACTUAL_RECONCILIATION_A.json'; require(not output.exists(), 'fresh audit output')
    output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ('status', 'http_calls', 'measured', 'aggregates', 'all', 'full_budget_overflows')}))


if __name__ == '__main__': main()
