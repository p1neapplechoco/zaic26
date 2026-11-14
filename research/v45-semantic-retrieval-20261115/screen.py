"""Fixed CPU E5 versus original lexical R0 leave-business-out retrieval proxy."""
import argparse
from collections import defaultdict
import hashlib
import importlib.util
import json
from pathlib import Path
from statistics import mean
import sys

HERE=Path(__file__).resolve().parent
FREEZE_SHA='1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
POOL_SHA='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
ENCODER_MANIFEST_SHA='1ff78d4a4f6236bae1937cd9a42fa0b3aa526c6686bb95f10c0118166506cf25'
METRICS=('neighbor_agreement_at2','hit_at2','top1_agreement')


def sha(path):
    with Path(path).open('rb') as stream: return hashlib.file_digest(stream,'sha256').hexdigest()


def require(ok,message):
    if not ok: raise ValueError(message)


def legacy_helpers():
    sys.path.insert(0,str(HERE/'support'))
    spec=importlib.util.spec_from_file_location('original_retrieval_proxy_helpers',HERE/'support/screen.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def verify_encoder(directory,manifest_path):
    require(sha(manifest_path)==ENCODER_MANIFEST_SHA,'encoder manifest pin differs')
    manifest=json.loads(Path(manifest_path).read_text())
    require(manifest['revision']=='614241f622f53c4eeff9890bdc4f31cfecc418b3' and len(manifest['files'])==6,'encoder identity differs')
    directory=Path(directory);paths=list(directory.rglob('*'))
    require(not directory.is_symlink() and all(p.is_file() and not p.is_symlink() for p in paths)
        and {p.relative_to(directory).as_posix() for p in paths}==set(manifest['files']),'encoder asset inventory differs')
    for name,pin in manifest['files'].items():
        path=Path(directory)/name
        require(path.is_file() and path.stat().st_size==pin['bytes'] and sha(path)==pin['sha256'],'encoder asset differs: '+name)
    return manifest


def paired(baseline,semantic):
    a={r['row_index']:r for r in baseline};b={r['row_index']:r for r in semantic}
    require(a and len(a)==len(baseline) and len(b)==len(semantic) and set(a)==set(b),'paired query identities differ')
    pairs=[(a[i],b[i]) for i in sorted(a)]
    require(all(x['operation']==y['operation'] and set(x['matches'])==set(y['matches']) for x,y in pairs),'paired grading dimensions differ')
    def values(row,dimension):
        flags=row['matches'][dimension]
        require(len(flags)==2 and all(type(v) is bool for v in flags),'paired matches require two boolean neighbors')
        return dict(zip(METRICS,(sum(flags)/2,any(flags),flags[0])))
    def changes(rows):
        result={}
        for dimension in rows[0][0]['matches']:
            result[dimension]={}
            for metric in METRICS:
                delta=[float(values(y,dimension)[metric])-float(values(x,dimension)[metric]) for x,y in rows]
                result[dimension][metric]={'gains':sum(d>0 for d in delta),'losses':sum(d<0 for d in delta),
                    'ties':sum(d==0 for d in delta),'mean_delta':mean(delta)}
        return result
    groups=defaultdict(list)
    for pair in pairs: groups[pair[0]['operation']].append(pair)
    by_operation={op:{'count':len(rows),'changes':changes(rows)} for op,rows in sorted(groups.items())}
    micro=changes(pairs)
    macro={dimension:{metric:mean(g['changes'][dimension][metric]['mean_delta'] for g in by_operation.values())
        for metric in METRICS} for dimension in micro}
    return {'count':len(pairs),'micro':micro,'macro_by_operation':macro,'by_operation':by_operation}


def source_hashes(source):
    return {p.relative_to(source).as_posix():sha(p) for p in sorted((source/'src').rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}


def write(path,value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n')


def run(source,encoder_dir,encoder_manifest,out):
    source,out=Path(source).resolve(),Path(out).resolve()
    require(not out.exists(),'screen output must be fresh')
    freeze=source/'research/v45-goal/source-freeze.json'
    require(sha(freeze)==FREEZE_SHA,'original V45 source freeze differs')
    expected={n:h for n,h in json.loads(freeze.read_text()).items() if n.startswith('src/')}
    before=source_hashes(source)
    require(len(before)==58 and before==expected,'actual original 58-file source differs')
    pool_path=source/'src/plan/examples.jsonl'
    require(sha(pool_path)==POOL_SHA,'original R0 pool differs')
    encoder_config=verify_encoder(encoder_dir,encoder_manifest)
    sys.dont_write_bytecode=True
    sys.path[:0]=[str(source),str(HERE)]
    from src.plan.examples import ExamplePool
    from src.plan.intent import walk_plans
    from semantic_pool import LocalE5Encoder,SemanticExamplePool
    require(all(Path(m.__file__).resolve().is_relative_to(source) for n,m in list(sys.modules.items())
        if (n=='src' or n.startswith('src.')) and getattr(m,'__file__',None)),'fresh original-source process required')
    legacy=legacy_helpers()
    rows=[json.loads(line) for line in pool_path.read_text().splitlines() if line.strip()]
    require(len(rows)==238,'R0 row count differs')
    original=ExamplePool(rows)
    pools={'original_lexical':original,'e5_small_semantic':SemanticExamplePool(original,LocalE5Encoder(encoder_dir))}
    queries=[i for i,r in enumerate(rows) if not any(p.get('type') in {'unsupported','unanswerable'} for _,p in walk_plans(r['plan']))]
    require(len(queries)==234,'supported source proxy count differs')
    tags=[legacy.signature(r['plan']) for r in rows]
    methods={}
    for name,pool in pools.items():
        cases=[]
        for index in queries:
            row,expected,audit=rows[index],tags[index],[]
            pool.pick(row['question'],row['business_id'],k=2,policy='lexical',candidates=(),intent=None,audit=audit)
            require(len(audit)==2 and all(a['business_id']!=row['business_id'] for a in audit),'neighbor eligibility differs')
            neighbors=[tags[a['row_index']] for a in audit]
            matches={dimension:[n[dimension]==value for n in neighbors] for dimension,value in expected.items()}
            matches['all_dimensions']=[n==expected for n in neighbors]
            cases.append({'row_index':index,'business_id':row['business_id'],'operation':'+'.join(expected['operation']),
                'matches':matches,'neighbors':audit})
        methods[name]={'summary':legacy.summarize(cases),'queries':cases}
    after=source_hashes(source)
    require(before==after,'original source changed during proxy screen')
    verify_encoder(encoder_dir,encoder_manifest)
    summary={'study':'original R0 leave-business-out retrieval proxy','rows':238,'supported_queries':234,
        'methods':{name:m['summary'] for name,m in methods.items()},
        'paired':paired(methods['original_lexical']['queries'],methods['e5_small_semantic']['queries']),
        'limitation':'Exact stored-plan tag agreement is a retrieval proxy, not answer correctness or receiving-task quality.'}
    out.mkdir(parents=True)
    write(out/'AUDIT.json',{name:m['queries'] for name,m in methods.items()})
    write(out/'SUMMARY.json',summary)
    write(out/'MANIFEST.json',{'source_freeze_sha256':FREEZE_SHA,'pool_sha256':POOL_SHA,
        'source_before':before,'source_after':after,'encoder_manifest_sha256':ENCODER_MANIFEST_SHA,'encoder':encoder_config,
        'encoder_inventory_verified_before_after':True,
        'query_inputs':'original question masked with no source-plan-derived query entities, intent, tags or answers',
        'corpus_inputs':'original masked stored question strings; original stored-plan entity masks preserved',
        'eligibility':'original ExamplePool, supported-only, same-business excluded, no receiving-profile tool gate',
        'grading':'plan tags used only after selection; exact measure/operation/output/grouping/all-dimensions set agreement',
        'encoder_limitations':'fixed E5-small; original accent stripping and numeric/entity masking retained; no tuning',
        'code_sha256':{n:sha(HERE/n) for n in ('screen.py','semantic_pool.py','support/screen.py','support/reranker.py')},
        'output_sha256':{n:sha(out/n) for n in ('AUDIT.json','SUMMARY.json')}})
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('source','encoder-dir','encoder-manifest','out'): parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args()
    result=run(args.source,args.encoder_dir,args.encoder_manifest,args.out)
    print(json.dumps({'rows':result['rows'],'supported_queries':result['supported_queries'],'status':'COMPLETE'}))

