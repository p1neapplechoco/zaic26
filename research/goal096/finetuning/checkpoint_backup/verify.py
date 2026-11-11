#!/usr/bin/env python3
"""Verify an already downloaded training checkpoint; never loads a model."""
import argparse
import hashlib
import json
from pathlib import Path
import core


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['pins','receipt','archive','extract','output']:
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--pins-sha256',required=True)
    args=parser.parse_args()
    core.require(core.sha(args.pins.read_bytes())==args.pins_sha256,'external_pins_file_sha256')
    core.require(not args.output.exists(),'fresh_verification_receipt')
    result=core.verify_archive(args.archive,json.loads(args.receipt.read_text()),args.extract,json.loads(args.pins.read_text()))
    args.output.write_bytes(core.canonical(result)+b'\n')
    print(json.dumps(result,sort_keys=True))
