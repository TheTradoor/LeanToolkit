#!/usr/bin/env python3
"""Summarize the paired compiler-patch recording; do not execute new benchmarks."""
import argparse
import hashlib
import json
from pathlib import Path


def summarize(root):
    report = json.loads((root / 'report.json').read_text())
    if report['format'] != 'lean-svm-check/compiler-patch-v1':
        raise ValueError('unsupported report format')
    if hashlib.sha256((root / 'fixtures.jsonl').read_bytes()).hexdigest() != report['fixture_sha256']:
        raise ValueError('fixture checksum mismatch')
    fixtures = [json.loads(line) for line in (root / 'fixtures.jsonl').read_text().splitlines()]
    ids = [f['id'] for f in fixtures]
    runs = []
    for label in ('before', 'after'):
        rows = json.loads((root / label / 'results.json').read_text())
        if [r['id'] for r in rows] != ids or len(set(ids)) != len(ids):
            raise ValueError('result identities do not match the shared fixtures')
        for name, expected in report[label]['artifact_sha256'].items():
            data = (root / label / 'programs' / name).read_bytes()
            if hashlib.sha256(data).hexdigest() != expected or len(data) != report[label]['artifact_size_bytes'][name]:
                raise ValueError('artifact checksum or size mismatch')
        runs.append(rows)
    if any(a['model'] != b['model'] or a['expected'] != b['expected'] for a, b in zip(*runs)):
        raise ValueError('model or reference changed between runs')
    deltas = [b['runtime']['compute_units'] - a['runtime']['compute_units'] for a, b in zip(*runs)]
    return dict(upstream_revision=report['upstream_revision'], runner_sha256=report['runner_sha256'],
                fixture_sha256=report['fixture_sha256'], paired_cases=len(deltas),
                passed_before=report['before']['passed'], passed_after=report['after']['passed'],
                compute_units=dict(increased=sum(d > 0 for d in deltas), decreased=sum(d < 0 for d in deltas),
                                   unchanged=deltas.count(0), min_delta=min(deltas), max_delta=max(deltas)),
                artifacts={name: dict(before=size, after=report['after']['artifact_size_bytes'][name],
                                     executed=name != 'ceiling-probe.so')
                           for name, size in report['before']['artifact_size_bytes'].items()},
                limitation='One recorded bounded corpus with a shared runner; not a universal performance guarantee.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence', type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.evidence), indent=2))
