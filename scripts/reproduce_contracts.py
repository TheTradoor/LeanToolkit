#!/usr/bin/env python3
"""One command for the pinned fault-CU experiment and Lean transfer contract."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[1]
PIN = '4924368b6438b5adaaf023becf2858f9f83a0d2a'

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--runtime-source', type=Path)
    a = p.parse_args()
    for tool in ('git','cc','cargo','lake','lean'):
        if not shutil.which(tool):
            raise RuntimeError(f'missing {tool}; see docs/FAULT_CU_AND_TRANSFER.md')
    out = a.output.resolve()
    out.mkdir(parents=True,exist_ok=False)
    source = a.runtime_source.resolve() if a.runtime_source else out/'independent-runtime'
    if not a.runtime_source:
        subprocess.run(['git','clone','https://github.com/MidTermDev/lean-Solana-client',str(source)],check=True,timeout=300)
        subprocess.run(['git','checkout','--detach',PIN],cwd=source,check=True,timeout=60)
    for script, params in (
        ('diagnose_fault_cu.py',['--runtime-source',source,'--output',out/'fault-cu']),
        ('check_transfer_spec.py',['--output',out/'transfer'])):
        subprocess.run([sys.executable,str(ROOT/'scripts'/script),*map(str,params)],cwd=ROOT,check=True,timeout=1800)
    print(f'Completed. Read {out}/fault-cu/report.json and {out}/transfer/report.json')
    return 0
if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:
        print(f'reproduction failed: {e}',file=sys.stderr)
        raise SystemExit(2)
