"""Separate full-universe /tokenize-only lengths; original request files retained upstream."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request

BASE=Path('/marimo/goal096-clean-dev-prompt-length-full-v1')
MODEL='gemma-43c9d014b231-43c9d014b231'
LIMIT=2*1024*1024
FULL_CAPTURE='14b818f28a0c33e874f80a8980cb4f3c12ca826dc42ff1531df2ee7269179f7d'
MANIFEST='ade3ea066a6c7f2473d477bdb90d40a2e6eae4d617c84919617c18858d56477c'
FIXTURES={
 'thinking-off.request.json':'2a18a07b00e68a65d5ff74d2886074d15690f7dee1f61bf57abbe049619c189a',
 'thinking-off.response.json':'86f90d4b5ae59abab59f4dc1eb539a9c77c2793acd30d610fa1a9487e4cf0526',
 'thinking-on.request.json':'6a67a8745ad572edeabe7a22a76b0c5c028c597c817fe93abb9f12d2fb308fc8',
 'thinking-on.response.json':'8290b7c34a404a95bc8b6774c6dd1653b36abf365c5e120c99a4adb9c097baca'}


def require(value,message):
    if not value:raise ValueError(message)


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):return json.loads(Path(path).read_bytes())


def tokenize_body(chat):
    allowed={'model','messages','extra_body','chat_template_kwargs','temperature','top_p','top_k','seed','max_tokens',
        'stop','response_format','stream','n','ignore_eos','skip_special_tokens','include_stop_str_in_output',
        'return_token_ids','include_reasoning','return_prompt_text'}
    require(set(chat)<=allowed,'unknown or prompt-changing chat option')
    extra=chat.get('extra_body') or {}
    require(set(extra)<={'chat_template_kwargs','top_k','skip_special_tokens'},'unknown extra-body option')
    require(not ('chat_template_kwargs' in chat and 'chat_template_kwargs' in extra),'ambiguous template kwargs')
    kwargs=chat.get('chat_template_kwargs',extra.get('chat_template_kwargs'))
    require(isinstance(kwargs,dict) and type(kwargs.get('enable_thinking')) is bool,'explicit original thinking kwargs required')
    messages=chat.get('messages')
    require(isinstance(messages,list) and messages and all(isinstance(m,dict) and set(m)=={'role','content'}
        and m['role'] in {'system','user','assistant'} and isinstance(m['content'],str) for m in messages),'text-only original messages required')
    require(isinstance(chat.get('model'),str) and chat['model'],'model required')
    return dict(model=chat['model'],messages=messages,add_generation_prompt=True,add_special_tokens=False,chat_template_kwargs=kwargs)


def validate_tokens(reply,expected_ids=None,requested_completion=None):
    ids,count,context=reply.get('tokens'),reply.get('count'),reply.get('max_model_len')
    require(isinstance(ids,list) and ids and all(type(x) is int and x>=0 for x in ids),'nonempty /tokenize tokens array required; count-only calibration forbidden')
    require(type(count) is int and count==len(ids) and type(context) is int and context>0,'token count/context contract')
    if expected_ids is not None:require(ids==expected_ids,'exact prompt-token-ID calibration mismatch')
    if requested_completion is not None:require(type(requested_completion) is int and requested_completion>0,'original requested completion budget')
    return dict(prompt_tokens=count,max_model_len=context,above_8192=count>8192,above_16384=count>16384,
        prompt_exceeds_context=count>context,requested_completion_tokens=requested_completion,
        requested_full_budget_fits=count+requested_completion<=context if requested_completion is not None else None,
        token_ID_sha256=hashlib.sha256(json.dumps(ids,separators=(',',':')).encode()).hexdigest())


def validate_endpoint(endpoint):
    url=urllib.parse.urlsplit(endpoint)
    require(url.scheme=='http' and url.hostname in {'127.0.0.1','localhost','::1'} and url.path=='/tokenize'
        and not any((url.username,url.password,url.query,url.fragment)),'only unambiguous loopback /tokenize allowed')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise RuntimeError('redirect forbidden')


def validate_full_routing(data,expected):
    rows=data['rows'];keys=('id','business_id','fold','question_sha256')
    require(len(rows)==len({r['id'] for r in rows})==len(expected)==1808 and data['selected_for_capture']==1808,'complete full-universe bound')
    require({r['id']:tuple(r[k] for k in keys) for r in rows}=={r['id']:tuple(r[k] for k in keys) for r in expected},'frozen full identity mismatch')
    require(Counter(r['fold'] for r in rows)=={'train':1414,'validation':394},'full business denominators')
    counts=dict(Counter(r['route'] for r in rows))
    require(set(counts)<={'captured_initial_transport','no_chat_return'} and data['route_counts']==counts,'unknown or mismatched full routing')
    selected=[r for r in rows if r['route']=='captured_initial_transport']
    require(data['complete_selected_request_capture'] is (len(selected)==1808),'incorrect completeness flag')
    return selected,counts


def capture_inputs(pin):
    path=BASE/'capture/CAPTURE.json';require(pin==FULL_CAPTURE and sha(path)==pin,'exact actual full receipt pin required')
    require(sha(BASE/'MANIFEST.json')==MANIFEST,'frozen complete input identity manifest')
    data=read(path);rows=data['rows']
    require(data['status']=='input_only_capture_not_teachers' and data['mode']=='full'
        and data['worker_sha256']=='43ce6dcd36fea4665d469215708377a360d441801dd3a2fbb2a12c2386bf780b'
        and data['source_freeze_sha256']=='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'
        and data['config_sha256']=='9ee86dbaefe04aa7e8cc28765182afb18a6ad66e7b859564d7423c708a22479c'
        and data['filtered_view_sha256']=='7ecbff0d1ceedf26ac76414a5b186eca5d9a8fad1211f5e3ef0519ec829e2d68'
        and data['all_universe_identities']==1808 and data['training_universe']==1414 and data['validation_universe']==394
        and not data['forbidden_API_attempts'] and data['HTTP_model_reply_answer_target_tokenizer_calls']==0
        and data['protected_snapshot']['unchanged'] is True and not data['prompt_truncation'],'successful exact input-only full capture required')
    selected,counts=validate_full_routing(data,read(BASE/'MANIFEST.json')['rows'])
    pins={path:pin,BASE/'MANIFEST.json':MANIFEST}
    for row in selected:
        rel=Path(row['request_file']);require(len(rel.parts)==2 and rel.parts[0]=='requests' and rel.suffix=='.json' and len(rel.stem)==64 and all(c in '0123456789abcdef' for c in rel.stem),'safe captured request path')
        pins[BASE/'capture'/rel]=row['request_sha256']
    return data,selected,counts,pins


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--endpoint',default='http://127.0.0.1:8000/tokenize')
    parser.add_argument('--capture-sha256',required=True,help='Exact reviewed full CAPTURE.json hash')
    args=parser.parse_args();validate_endpoint(args.endpoint)
    output=BASE/'out/full'
    require(output.resolve()==output and not output.exists(),'fresh fixed output required')
    pins={BASE/'fixtures'/name:pin for name,pin in FIXTURES.items()}
    capture,selected,counts,capture_pins=capture_inputs(args.capture_sha256);pins.update(capture_pins)
    require(all(path.is_file() and not path.is_symlink() and sha(path)==pin for path,pin in pins.items()),'input provenance pin')
    output.mkdir(parents=True);opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    report=dict(status='running',script_sha256=sha(Path(__file__)),endpoint=args.endpoint,
        tokenization_HTTP_calls_started=0,generation_calls=0,model_library_weight_imports=0,targets=0,
        exact_canary_ID_calibration=False,prompt_truncation=False,semantic_certification=False,calibration=[],measured=[],
        full_capture_rows=capture['rows'],capture_route_counts=counts,training_universe=1414,validation_universe=394,
        measurement_requests_planned=len(selected),maximum_total_tokenization_HTTP_calls=1810)
    def post(label,chat,retain_request=False):
        require(chat['model']==MODEL,'served alias mismatch')
        body=json.dumps(tokenize_body(chat),ensure_ascii=False).encode();require(len(body)<=LIMIT,'request too large; never truncate')
        if retain_request:(output/(label+'.request.json')).write_bytes(body)
        request=urllib.request.Request(args.endpoint,data=body,headers={'Content-Type':'application/json'})
        report['tokenization_HTTP_calls_started']+=1;started=time.time_ns()
        try:response=opener.open(request,timeout=60)
        except urllib.error.HTTPError as error:response=error
        with response:
            raw=response.read(LIMIT+1);(output/(label+'.response.json')).write_bytes(raw)
            receipt=dict(label=label,http_status=response.status,started_ns=started,finished_ns=time.time_ns(),
                request_sha256=hashlib.sha256(body).hexdigest(),response_sha256=hashlib.sha256(raw).hexdigest(),response_bytes=len(raw))
        report.setdefault('HTTP_receipts',[]).append(receipt)
        require(len(raw)<=LIMIT and receipt['http_status']==200,'bounded tokenization HTTP success required')
        return json.loads(raw)
    try:
        for label,expected_count in [('thinking-off',26),('thinking-on',29)]:
            chat=read(BASE/'fixtures'/(label+'.request.json'));expected=read(BASE/'fixtures'/(label+'.response.json'))['prompt_token_ids']
            require(len(expected)==expected_count,'frozen fictional calibration identity')
            result=post(label,chat,retain_request=True);info=validate_tokens(result,expected_ids=expected)
            report['calibration'].append(dict(condition=label,exact_ids_equal=True,**info))
        report['exact_canary_ID_calibration']=True
        for index,row in enumerate(selected):
            chat=read(BASE/'capture'/row['request_file']);info=validate_tokens(post('full-'+str(index).zfill(4),chat),requested_completion=chat['max_tokens'])
            report['measured'].append(dict(id=row['id'],fold=row['fold'],original_request_file=row['request_file'],original_request_sha256=row['request_sha256'],**info))
        require(report['tokenization_HTTP_calls_started']==len(selected)+2<=1810,'bounded exact tokenization count')
        require(all(sha(path)==pin for path,pin in pins.items()),'protected input mutation')
        report.update(status='token_length_format_parity_only',inputs_before_after_unchanged=True,
            input_sha256={str(path):pin for path,pin in pins.items()},captured_receipt_sha256=args.capture_sha256)
    except Exception as error:
        report.update(status='failed_closed',error_type=type(error).__name__,error=str(error));raise
    finally:(output/'LENGTHS.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
