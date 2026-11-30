#!/usr/bin/env python3
"""Require the CLI to reject one deliberately incorrect fixture expectation."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--source', default=check.UPSTREAM)
    parser.add_argument('--revision', choices=check.SUPPORTED_REVISIONS, default=check.REVISION)
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists():
        raise ValueError('output must not exist')
    package = output / 'input'
    package.mkdir(parents=True)
    manifest = json.loads((ROOT / 'examples/capped-counter/manifest.json').read_text())
    manifest['fixtures'][0]['expected']['data'][0] ^= 1
    check.json_write(package / 'manifest.json', manifest)
    shutil.copyfile(ROOT / 'examples/capped-counter/UserFixture.lean', package / 'UserFixture.lean')
    result = subprocess.run([sys.executable, str(ROOT / 'external.py'), '--manifest', str(package / 'manifest.json'),
                             '--output', str(output / 'run'), '--source', args.source, '--revision', args.revision], cwd=ROOT, check=False, timeout=1200)
    if result.returncode != 1:
        raise RuntimeError(f'wrong expectation must exit 1, got {result.returncode}')
    report = json.loads((output / 'run/report.json').read_text())
    failures = [r for r in report['results'] if not r['passed']]
    if (report['status'] != 'failed' or report['failed'] != 1 or len(failures) != 1 or
            failures[0]['id'] != 'counter/add' or
            set(failures[0]['reasons']) != {'model_vs_expected', 'runtime_vs_expected'}):
        raise RuntimeError('negative-control report did not identify exactly the wrong expectation')
    print('Negative control passed: matching executions did not override an incorrect expectation.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
