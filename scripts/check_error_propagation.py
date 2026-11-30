#!/usr/bin/env python3
"""Reproduce dropped helper errors and check bounded recursive-loop controls."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check
import external

BEFORE = check.SCRATCH_FIXED_REVISION
AFTER = check.ERROR_PROPAGATION_REVISION
EXPECTED_FAILURES = {
    'helpers/unit/0', 'helpers/unit/1', 'helpers/scalar/0', 'helpers/scalar/1',
    'helpers/sequential/0/2', 'helpers/sequential/1/2',
    'helpers/sequential/2/0', 'helpers/sequential/2/1',
    'helpers/sequential/0/1', 'helpers/sequential/1/0',
}


def read_execution(path, revision, count):
    report = json.loads((path / 'report.json').read_text())
    manifest, _ = external.load_manifest(path / 'manifest.json')
    if (report['upstream_revision'] != revision or report['fixture_count'] != count or
            len(manifest['fixtures']) != count or report['compiler_patch_sha256'] is not None):
        raise RuntimeError(f'{path}: incorrect revision, fixture count, or compiler patch')
    for name, digest in report['artifact_sha256'].items():
        if check.digest(path / name) != digest:
            raise RuntimeError(f'{path}: artifact changed: {name}')
    records = {}
    for mode in ('model', 'runtime'):
        records[mode] = [json.loads(line) for line in (path / f'{mode}.jsonl').read_text().splitlines()]
    rows = external.compare(manifest['fixtures'], records['model'], records['runtime'])
    passed = sum(row['passed'] for row in rows)
    if (rows != report['results'] or report['passed'] != passed or
            report['failed'] != count - passed or
            report['status'] != ('passed' if passed == count else 'failed')):
        raise RuntimeError(f'{path}: report disagrees with execution records')
    return report, manifest


def verify(output):
    summaries = {}
    for kind, count in (('helpers', 21), ('loop', 17)):
        before_path = output / f'error-{kind}-{BEFORE[:7]}'
        after_path = output / f'error-{kind}-{AFTER[:7]}'
        before, manifest = read_execution(before_path, BEFORE, count)
        after, _ = read_execution(after_path, AFTER, count)
        for name in ('manifest.json', 'UserFixture.lean', 'NativeAdapter.lean', 'fixtures.jsonl'):
            if check.digest(before_path / name) != check.digest(after_path / name):
                raise RuntimeError(f'{kind}: comparison inputs changed: {name}')
        for field in ('source_sha256', 'runner_sha256', 'versions', 'target', 'runtime', 'scope'):
            if before[field] != after[field]:
                raise RuntimeError(f'{kind}: execution configuration changed: {field}')
        failures = [row for row in before['results'] if not row['passed']]
        expected = EXPECTED_FAILURES if kind == 'helpers' else set()
        if {row['id'] for row in failures} != expected or after['failed'] != 0:
            raise RuntimeError(f'{kind}: unexpected before/after failures')
        initial = {row['id']: row['state'] for row in manifest['fixtures']}
        for row in failures:
            if (set(row['reasons']) != {'runtime_vs_expected', 'model_vs_runtime'} or
                    row['runtime']['code'] != 0 or row['expected']['code'] == 0 or
                    row['runtime']['data'] == initial[row['id']]):
                raise RuntimeError(f"{kind}: expected a dropped error and committed write: {row['id']}")
        summaries[kind] = dict(fixtures=count, before_passed=before['passed'],
                               before_failed=before['failed'], after_passed=after['passed'],
                               after_failed=after['failed'], resolved_ids=sorted(expected),
                               source_sha256=check.digest(after_path / 'UserFixture.lean'),
                               manifest_sha256=check.digest(after_path / 'manifest.json'),
                               before_report_sha256=check.digest(before_path / 'report.json'),
                               after_report_sha256=check.digest(after_path / 'report.json'))
    report = dict(format='lean-svm-check/error-propagation-v1', status='passed',
                  before_revision=BEFORE, after_revision=AFTER, suites=summaries,
                  scope='Ten helper-error regressions are reproduced. The 17 recursive-loop controls '
                        'pass at both revisions; they do not isolate the changed loop-join branch.')
    check.json_write(output / 'error-propagation-comparison.json', report)
    print('Verified: helper errors 11/21 before, 21/21 after; recursive-loop controls 17/17 at both revisions.')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source', default=check.UPSTREAM)
    parser.add_argument('--verify-existing', action='store_true', help='Check recorded executions without rebuilding')
    args = parser.parse_args()
    output = args.output.resolve()
    if not args.verify_existing:
        if output.exists() and any(output.iterdir()):
            raise ValueError('output must be new or empty')
        output.mkdir(parents=True, exist_ok=True)
        for revision in (BEFORE, AFTER):
            for kind in ('helpers', 'loop'):
                manifest = check.ROOT / f'examples/error-{kind}/manifest.json'
                result = subprocess.run([
                    sys.executable, str(check.ROOT / 'external.py'), '--manifest', str(manifest),
                    '--revision', revision, '--source', args.source,
                    '--output', str(output / f'error-{kind}-{revision[:7]}'),
                ], cwd=check.ROOT, check=False, timeout=1200)
                expected_exit = 1 if revision == BEFORE and kind == 'helpers' else 0
                if result.returncode != expected_exit:
                    raise RuntimeError(f'{kind} at {revision}: expected exit {expected_exit}, got {result.returncode}')
    return verify(output)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f'error: {error}', file=sys.stderr)
        raise SystemExit(2)
