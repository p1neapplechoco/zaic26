#!/usr/bin/env python3
"""Mirror paired results using pinned same-origin transport; auth stays in env."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time
import uuid
import core

ROOT=Path(__file__).resolve().parents[4]
TRANSPORT=ROOT/'scripts/diagnostics/watch_generalization_v38.py'
TRANSPORT_SHA='8c9158d639a5c6d38a0d49c2cdb71de30e3fb6a7b22de43b3a76147403baf596'
DOWNLOADER_SHA='5dfbb2a3aadec896a9a2b203cf7d0be9828c6647b7331b1da2833b2fdb09498f'


def load_transport():
    core.require(core.sha(TRANSPORT.read_bytes())==TRANSPORT_SHA,'vetted_transport_changed')
    spec=importlib.util.spec_from_file_location('vetted_pair_transport',TRANSPORT)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value)
    return value


def once(args,pins,transport):
    command=['bash',transport.EXECUTOR,'--url',os.environ['MARIMO_URL']]
    if args.session:command+=['--session',args.session]
    output=transport.bounded(command+[str(args.snapshot_script)],120)
    frames=[line[len('PAIRED94_BACKUP='):] for line in output.splitlines() if line.startswith('PAIRED94_BACKUP=')]
    core.require(len(frames)==1,'one_pair_frame')
    receipt=json.loads(frames[0])
    core.require(re.fullmatch('[0-9a-f]{32}',receipt['snapshot_id']) and re.fullmatch('[0-9a-f]{64}',receipt['sha256'])
        and receipt['pins_sha256']==core.sha(core.canonical(pins)) and type(receipt['bytes']) is int
        and 0<receipt['bytes']<=core.MAX_ARCHIVE,'pair_frame_pin_bound')
    core.require(transport.sha(transport.DOWNLOADER)==DOWNLOADER_SHA,'vetted_downloader_changed')
    policy=transport.load(transport.POLICY,transport.POLICY_SHA)
    download={'bytes':receipt['bytes'],'sha256':receipt['sha256'],
        'relative_url':policy.download_url(receipt['component'],receipt['bytes'])}
    directory=args.evidence_root/receipt['snapshot_id'];core.no_links(directory)
    directory.mkdir(parents=True,exist_ok=False,mode=0o700)
    transport.write(directory/'receipt.json',{k:v for k,v in receipt.items() if k!='component'})
    transport.write(directory/'download-pins.json',download)
    archive=directory/'pair.tar.xz'
    transport.bounded([sys.executable,str(transport.DOWNLOADER),'--pins',str(directory/'download-pins.json'),
        '--destination',str(archive)],300)
    result=core.verify_archive(archive,receipt,directory/'files',pins)
    transport.write(directory/'verification.json',result)
    return {**result,'snapshot_id':receipt['snapshot_id'],'latest_checkpoint':str(directory)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['pins','snapshot-script','evidence-root']:parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--pins-sha256',required=True);parser.add_argument('--snapshot-script-sha256',required=True)
    parser.add_argument('--session');parser.add_argument('--interval',type=float,default=90);parser.add_argument('--once',action='store_true')
    args=parser.parse_args()
    core.require(core.sha(args.pins.read_bytes())==args.pins_sha256 and core.sha(args.snapshot_script.read_bytes())==args.snapshot_script_sha256,'local_helper_pins')
    core.require(1<=args.interval<=3600,'watch_interval_bound')
    pins=json.loads(args.pins.read_bytes());transport=load_transport()
    core.no_links(args.evidence_root);args.evidence_root.mkdir(parents=True,exist_ok=True,mode=0o700)
    state={'status':'starting','completed':{'base':0,'adapter':0},'consecutive_failures':0}
    while True:
        try:
            state.update(once(args,pins,transport));state['consecutive_failures']=0;state.pop('error_type',None)
            if state['process']['launch']['exited'] and not state['terminal_complete']:state['status']='stopped_incomplete'
        except Exception as error:
            state['consecutive_failures']+=1;state['error_type']=type(error).__name__
            state['status']='needs_attention' if args.once or state['consecutive_failures']>=3 else 'retrying'
        state['updated_unix']=time.time();temporary=args.evidence_root/('.state-'+uuid.uuid4().hex)
        transport.write(temporary,state);temporary.replace(args.evidence_root/'WATCH_STATE.json')
        print(json.dumps({k:state[k] for k in ('status','completed','consecutive_failures')}),flush=True)
        if state['status'] in {'needs_attention','stopped_incomplete'}:return 1
        if args.once or state['status']=='terminal_backup_verified':return 0
        time.sleep(args.interval)


if __name__=='__main__':raise SystemExit(main())
