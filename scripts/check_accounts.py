#!/usr/bin/env python3
"""Execute account authorization fixtures and verify expectation/runtime-fault controls."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import check
from scripts.account_fixtures import manifest, controls


def execute(manifest_path, output, source, expected_exit, revision=check.NATIVE_MEMCMP_REVISION):
    result = subprocess.run([sys.executable, str(ROOT / 'accounts.py'), '--manifest', str(manifest_path),
                             '--source', source, '--revision', revision, '--output', str(output)], cwd=ROOT, check=False, timeout=1800)
    if result.returncode != expected_exit:
        raise RuntimeError(f'{output.name}: expected exit {expected_exit}, got {result.returncode}')
    report = json.loads((output / 'report.json').read_text())
    if report['upstream_revision'] != revision:
        raise RuntimeError('unexpected upstream revision')
    for name, digest in report['artifact_sha256'].items():
        if check.digest(output / name) != digest:
            raise RuntimeError(f'artifact checksum mismatch: {name}')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source', default=check.UPSTREAM)
    parser.add_argument('--revision', choices=check.NATIVE_MODEL_REVISIONS, default=check.NATIVE_MEMCMP_REVISION)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    positive = execute(ROOT / 'examples/accounts/manifest.json', output / 'positive', args.source, 0, args.revision)
    if positive['passed'] != len(manifest()['fixtures']) or positive['failed'] != 0:
        raise RuntimeError('account positive suite did not pass in full')
    results = []
    for name, value in zip(('wrong-expectation', 'runtime-faults'), controls()):
        inputs = output / (name + '-input')
        inputs.mkdir()
        check.json_write(inputs / 'manifest.json', value)
        (inputs / 'UserFixture.lean').write_bytes((ROOT / 'examples/accounts/UserFixture.lean').read_bytes())
        results.append(execute(inputs / 'manifest.json', output / name, args.source, 1, args.revision))
    wrong, faults = results
    if (wrong['failed'] != 1 or wrong['fixture_count'] != 1 or
            set(wrong['results'][0]['reasons']) != {'model_vs_expected', 'runtime_vs_expected'}):
        raise RuntimeError('wrong-expectation control failed to isolate the incorrect expectation')
    if faults['failed'] != 2 or faults['fixture_count'] != 2:
        raise RuntimeError('runtime boundary controls must both fail conformance')
    for row, fixture in zip(faults['results'], controls()[1]['fixtures']):
        if (row['runtime']['code'] is not None or not row['runtime']['runtime_error'] or
                row['runtime']['accounts'] != fixture['accounts'] or row['model']['code'] != 0 or
                'unmodeled_account_write_permission' not in row['model']['model_limitations'] or
                not {'unexpected_runtime_error', 'model_contract_violation', 'model_vs_runtime'} <= set(row['reasons'])):
            raise RuntimeError(f'{row["id"]}: raw fault was not isolated with runtime rollback and model limitation')
    summary = dict(format='lean-svm-check/account-suite-v1', status='passed',
        upstream_revision=args.revision, positive_cases=positive['passed'],
        wrong_expectation_detected=True, raw_runtime_faults_detected=2,
        scope='One/two writable data accounts; up to three distinct accounts including preserved extras. No CPI or executable-account loader model.',
        reports={name + '/report.json': check.digest(output / name / 'report.json')
                 for name in ('positive', 'wrong-expectation', 'runtime-faults')})
    check.json_write(output / 'report.json', summary)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'account suite error: {error}', file=sys.stderr)
        raise SystemExit(2)
