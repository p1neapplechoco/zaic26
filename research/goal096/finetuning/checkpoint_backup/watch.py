#!/usr/bin/env python3
"""Mirror completed training checkpoints through the existing vetted notebook transport."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time
import uuid

ROOT=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT))
from scripts.diagnostics import watch_generalization_v38 as transport
import core

DOWNLOADER_SHA='5dfbb2a3aadec896a9a2b203cf7d0be9828c6647b7331b1da2833b2fdb09498f'


def once(args,pins):
    command=['bash',transport.EXECUTOR,'--url',os.environ['MARIMO_URL']]
    if args.session:command+=['--session',args.session]
    command.append(str(args.snapshot_script))
    output=transport.bounded(command,120)
    frames=[s.removeprefix('TRAINING_CHECKPOINT=') for s in output.splitlines() if s.startswith('TRAINING_CHECKPOINT=')]
    core.require(len(frames)==1,'one_checkpoint_frame')
    receipt=json.loads(frames[0])
    core.require(re.fullmatch('[0-9a-f]{32}',receipt['snapshot_id']) is not None,'snapshot_id')
    core.require(receipt['pins_sha256']==core.sha(core.canonical(pins)),'snapshot_pins')
    core.require(transport.sha(transport.DOWNLOADER)==DOWNLOADER_SHA,'vetted_downloader_changed')
    policy=transport.load(transport.POLICY,transport.POLICY_SHA)
    download={'bytes':receipt['bytes'],'sha256':receipt['sha256'],
              'relative_url':policy.download_url(receipt['component'],receipt['bytes'])}
    directory=args.evidence_root/receipt['snapshot_id'];core.no_links(directory)
    directory.mkdir(parents=True,mode=0o700,exist_ok=False)
    transport.write(directory/'receipt.json',{k:v for k,v in receipt.items() if k!='component'})
    transport.write(directory/'download-pins.json',download)
    archive=directory/'checkpoint.tar.xz'
    transport.bounded([sys.executable,str(transport.DOWNLOADER),'--pins',str(directory/'download-pins.json'),
                       '--destination',str(archive)],300)
    result=core.verify_archive(archive,receipt,directory/'files',pins)
    transport.write(directory/'verification.json',result)
    return {**result,'snapshot_id':receipt['snapshot_id'],'latest_checkpoint':str(directory)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['pins','snapshot-script','evidence-root']:
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--pins-sha256',required=True)
    parser.add_argument('--snapshot-script-sha256',required=True)
    parser.add_argument('--session')
    parser.add_argument('--interval',type=float,default=90)
    parser.add_argument('--once',action='store_true')
    args=parser.parse_args()
    core.require(transport.sha(args.pins)==args.pins_sha256
        and transport.sha(args.snapshot_script)==args.snapshot_script_sha256,'local_helper_pins')
    core.require(1<=args.interval<=3600,'bounded_watch_interval')
    pins=json.loads(args.pins.read_text())
    core.no_links(args.evidence_root);args.evidence_root.mkdir(parents=True,exist_ok=True)
    state={'status':'starting','completed_updates':None,'total_updates':20,'consecutive_failures':0}
    while True:
        try:
            state.update(once(args,pins));state['consecutive_failures']=0;state.pop('error_type',None)
        except Exception as error:
            state['consecutive_failures']+=1;state['error_type']=type(error).__name__
            state['status']='needs_attention' if args.once or state['consecutive_failures']>=3 else 'retrying'
        state['updated_unix']=time.time()
        temporary=args.evidence_root/('.state-'+uuid.uuid4().hex)
        transport.write(temporary,state);temporary.replace(args.evidence_root/'WATCH_STATE.json')
        print(json.dumps({k:state[k] for k in ('status','completed_updates','total_updates','consecutive_failures')}),flush=True)
        if state['status']=='needs_attention':return 1
        if args.once or state['status']=='terminal_backup_verified':return 0
        time.sleep(args.interval)


if __name__=='__main__':
    raise SystemExit(main())
