#!/usr/bin/env python3
"""Check a runtime matrix against real positive and expected-failure account evidence."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import check
import runtime_matrix


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--accounts-suite', required=True, type=Path)
    parser.add_argument('--runtime-source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    reports = {}
    for name, expected_exit in (('positive', 0), ('wrong-expectation', 1), ('runtime-faults', 1)):
        result = subprocess.run([sys.executable, str(ROOT / 'runtime_matrix.py'),
            '--accounts-evidence', str(args.accounts_suite.resolve() / name),
            '--runtime-source', str(args.runtime_source.resolve()), '--output', str(output / name),
            '--require-cu-match'], cwd=ROOT, check=False, timeout=300)
        if result.returncode != expected_exit:
            raise RuntimeError(f'{name}: expected exit {expected_exit}, got {result.returncode}')
        reports[name] = runtime_matrix.decode((output / name / 'report.json').read_bytes())
    positive, wrong, faults = (reports[name] for name in ('positive', 'wrong-expectation', 'runtime-faults'))
    if positive['passed'] != 41 or positive['failed']:
        raise RuntimeError('positive fixture coverage changed')
    if wrong['fixture_count'] != 1 or wrong['failed'] != 1 or set(wrong['results'][0]['reasons']) != {
            'native_model_vs_expected', 'litesvm_vs_expected', 'leansol_vs_expected'}:
        raise RuntimeError('agreement hid an incorrect expectation')
    if faults['fixture_count'] != 2 or faults['failed'] != 2:
        raise RuntimeError('raw fault controls did not fail closed')
    for row in faults['results']:
        reference, independent = (row['observations'][name] for name in ('litesvm', 'leansol'))
        if (reference['code'] is not None or independent['code'] is not None or
                'unmapped_runtime_fault' not in row['reasons'] or
                'native_model_contract_violation' not in row['reasons'] or
                reference['accounts'] != independent['accounts']):
            raise RuntimeError('raw faults were incorrectly normalized or rollback differed')
    summary = dict(format='lean-svm-check/runtime-matrix-suite-v1', status='passed',
        runtime_revision=positive['runtime_revision'], target=positive['target'],
        upstream_revision=positive['upstream_revision'], positive_cases=41,
        wrong_expectation_detected=True, raw_faults_kept_unmapped=2,
        positive_compute_units_match=all(row['compute_units_delta'] == 0 for row in positive['results']),
        reports={name + '/report.json': check.digest(output / name / 'report.json') for name in reports})
    check.json_write(output / 'report.json', summary)
    print(f'Runtime matrix: 41 positives, one wrong expectation, two raw-fault controls verified; {output}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'runtime matrix suite error: {error}', file=sys.stderr)
        raise SystemExit(2)
