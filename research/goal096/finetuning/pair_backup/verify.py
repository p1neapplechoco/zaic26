#!/usr/bin/env python3
"""Verify a downloaded paired snapshot before fresh extraction; no inference."""
import argparse
import json
from pathlib import Path
import core

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['pins','receipt','archive','extract','output']:parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--pins-sha256',required=True)
    args=parser.parse_args()
    core.require(core.sha(args.pins.read_bytes())==args.pins_sha256,'external_pins')
    core.require(not args.output.exists(),'fresh_verification_output')
    result=core.verify_archive(args.archive,json.loads(args.receipt.read_bytes()),args.extract,json.loads(args.pins.read_bytes()))
    with args.output.open('xb') as stream:stream.write(core.canonical(result)+b'\n')
    print(json.dumps(result,sort_keys=True))
