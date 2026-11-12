"""Exact reviewed raw-ID export gate; no tokenizer, rendering or target reconstruction."""
from collections import Counter
import hashlib
import json
from pathlib import Path

TRAIN='15506bc4c490cf63a61556f314cdcd727c01134b94ecb38b02f8f0077c6a2f25'
MANIFEST='fef55ba4724fcb10afbceaa64d4ccac72afecb05acd93141c96210af4d2eaf6a'
REGISTRY='8f8111d7e2e22359ddb5741e744961dae01d40a83c791349ea09b1d45bd5c224'
SOURCE='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'


def require(value,message):
    if not value:raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def validate_row(row,maximum=16384):
    require(row['split']=='train' and isinstance(row['teacher_id'],str) and row['teacher_id'],'training row only')
    sequence,labels=row['input_ids'],row['labels'];p,t=row['prompt_tokens'],row['target_tokens'];n=len(sequence)
    require(type(p) is int and type(t) is int and p>0 and t>0 and p+t==n<=maximum,'exact raw sequence length; no truncation')
    require(all(isinstance(x,list) for x in (sequence,labels,row['attention_mask'],row['loss_positions']))
        and all(type(x) is int and 0<=x<262144 for x in sequence) and all(type(x) is int for x in labels),'typed raw arrays')
    require(row['attention_mask']==[1]*n and all(type(x) is int for x in row['attention_mask']),'unpacked complete attention')
    require(labels==[-100]*p+sequence[p:] and row['loss_positions']==list(range(p,n))
        and all(type(x) is int for x in row['loss_positions']),'whole continuation supervised; entire prompt masked')
    require(sequence[-1]==106 and sequence[p:].count(106)==1,'one actual terminal106; no appended EOS1')
    require(sequence[p]==100 and sequence[p:].count(101)==1,'captured thought and final channel boundaries retained')
    require(not set(row)&{'messages','target_json','answer','gold','prediction','expected_answer'},'raw IDs only')
    return row


def preflight_rows(rows):
    require(rows,'nonempty reviewed training rows')
    longest=max(rows,key=lambda r:len(r['input_ids']));tail=max(rows,key=lambda r:r['target_tokens'])
    return [longest]+([tail] if tail['teacher_id']!=longest['teacher_id'] else [])


def load_dataset(directory):
    directory=Path(directory);require(not directory.is_symlink() and sha(directory/'manifest.json')==MANIFEST and sha(directory/'train.jsonl')==TRAIN,'exact reviewed25 export pins')
    manifest=json.loads((directory/'manifest.json').read_bytes())
    require((manifest['accepted'],manifest['quarantined'],manifest['cohort_denominator'])==(25,103,128)
        and manifest['registry_sha256']==REGISTRY and manifest['identity']['pipeline_source_sha256']==SOURCE
        and manifest['identity']['model_revision']=='43c9d014b231474fa7212dbb48a762566c2b255d'
        and manifest['max_length']==16384 and manifest['objective']=='whole_raw_continuation'
        and manifest['full_prompt_masked'] is True and manifest['truncation'] is False and manifest['retokenization'] is False
        and manifest['appended_terminal_tokens']==0,'reviewed raw objective and full128 denominator')
    require(all(Path(n).name==n and not (directory/n).is_symlink() and sha(directory/n)==p for n,p in manifest['files'].items()),'all frozen export payloads')
    rows=[validate_row(json.loads(line)) for line in (directory/'train.jsonl').read_bytes().splitlines()]
    require(len(rows)==len({r['teacher_id'] for r in rows})==25,'exact25 distinct approved TRAIN contexts')
    require({b:sum(r['business_id']==b for r in rows) for b in manifest['accepted_per_business']}==manifest['accepted_per_business'],'accepted business composition')
    require(dict(Counter(r['provenance']['evidence_tier'] for r in rows))==manifest['accepted_by_evidence_tier']=={'independent_raw_recalculation':5,'semantic_source_binding_plus_TRAIN_reference':20}
        and manifest['labels_used'] is True,'truthful evidence tiers; no128-teacher claim')
    return rows,manifest
