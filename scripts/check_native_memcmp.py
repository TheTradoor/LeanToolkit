#!/usr/bin/env python3
"""Verify the pinned unmodified upstream model against the full execution corpus."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check
from fixtures import corpus
from portable import load_portable


def verify(path):
    payload = load_portable(path / 'portable-report.json')
    report = json.loads((path / 'report.json').read_text())
    if payload['report'] != report:
        raise RuntimeError('portable metadata differs from original report')
    if (report['upstream_revision'] != check.NATIVE_MEMCMP_REVISION or report['fixture_count'] != 771 or
            report['status'] != 'passed' or report['baseline_counterexample_reproduced'] or
            len(report['runs']) != 1 or report['runs'][0]['mode'] != 'baseline' or
            report['runs'][0]['failed'] != 0 or
            report['upstream_examples'].get('runtime_test_groups') != 10 or
            report['upstream_examples']['status'] != 'passed'):
        raise RuntimeError('unexpected current upstream result')
    fixtures = [json.loads(line) for line in payload['fixtures_jsonl'].splitlines()]
    if fixtures != corpus(20261125, 128):
        raise RuntimeError('current corpus differs from the historical input contract')
    for name, digest in report['runs'][0]['artifact_sha256'].items():
        if check.digest(path / 'baseline/programs' / name) != digest:
            raise RuntimeError(f'changed compiled program: {name}')
    print('Verified dd409de: 771 native-model cases and 10 upstream runtime groups.')


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
