#!/usr/bin/env python3
"""Check the expected bounded outcome at a pinned corrected upstream revision."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check
from portable import load_portable

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('output', type=Path)
parser.add_argument('--revision', choices=(check.SCRATCH_FIXED_REVISION, check.ERROR_PROPAGATION_REVISION),
                    default=check.SCRATCH_FIXED_REVISION)
args = parser.parse_args()
root = args.output
report = json.loads((root / 'report.json').read_text())
load_portable(root / 'portable-report.json')
if report['upstream_revision'] != args.revision or report['status'] != 'passed':
    raise SystemExit('unexpected upstream revision or report status')
runs = {r['mode']: r for r in report['runs']}
if (report['fixture_count'] != 771 or runs['baseline']['failed'] != 198 or
        runs['fixed']['passed'] != 771 or runs['fixed']['failed'] != 0 or
        report['upstream_examples'].get('examples') != 8 or
        report['upstream_examples']['status'] != 'passed'):
    raise SystemExit('unexpected bounded execution outcome')
if any(not f['id'].startswith('memcmp/') for f in runs['baseline']['failures']):
    raise SystemExit('baseline has an unexpected non-memcmp failure')
print(f'Upstream {args.revision[:7]} verified: 771/771 corrected-model cases and 8 examples; '
      '198 baseline memcmp failures retained.')
