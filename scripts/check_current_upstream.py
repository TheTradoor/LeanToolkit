#!/usr/bin/env python3
"""Execute and verify the bounded external suites at pinned upstream dd409de."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check
from scripts.check_error_propagation import read_execution
from scripts.ceiling_fixtures import manifest as ceiling_manifest

SUITES = {'upstream-counter-exact': 19, 'error-helpers': 21, 'error-loop': 17,
          'wide-mul-div': 6, 'mul-div-ceil': 155, 'capped-counter': 12}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source', default=check.UPSTREAM)
    parser.add_argument('--verify-existing', action='store_true')
    args = parser.parse_args()
    output = args.output.resolve()
    if not args.verify_existing:
        if output.exists() and any(output.iterdir()):
            raise ValueError('output must be new or empty')
        output.mkdir(parents=True, exist_ok=True)
        for name in SUITES:
            subprocess.run([sys.executable, str(check.ROOT / 'external.py'), '--manifest',
                            str(check.ROOT / f'examples/{name}/manifest.json'), '--revision',
                            check.NATIVE_MEMCMP_REVISION, '--source', args.source, '--output', str(output / name)],
                           cwd=check.ROOT, check=True, timeout=1200)
        subprocess.run([sys.executable, str(check.ROOT / 'scripts/check_external_negative.py'),
                        '--revision', check.NATIVE_MEMCMP_REVISION, '--source', args.source,
                        '--output', str(output / 'negative')], cwd=check.ROOT, check=True, timeout=1200)
        check.invoke([sys.executable, str(check.ROOT / 'scripts/check_scratch_reservation.py'),
                      '--checkout', str(check.ROOT / '.work/external')], check.ROOT, output / 'allocator.log')
    suites = {}
    configuration = None
    for name, count in SUITES.items():
        report, manifest = read_execution(output / name, check.NATIVE_MEMCMP_REVISION, count)
        expected = json.loads((check.ROOT / f'examples/{name}/manifest.json').read_text())
        if manifest != expected or name == 'mul-div-ceil' and manifest != ceiling_manifest():
            raise RuntimeError(f'{name}: incorrect fixture expectations')
        if report['model_correction'] != 'upstream_native' or report['failed'] != 0:
            raise RuntimeError(f'{name}: model patch applied or failed executions')
        config = {key: report[key] for key in ('source_sha256', 'runner_sha256', 'versions', 'target', 'runtime', 'scope')}
        if configuration is not None and config != configuration:
            raise RuntimeError(f'{name}: execution configuration differs')
        configuration = config
        suites[name] = dict(passed=count, failed=0, report_sha256=check.digest(output / name / 'report.json'))
    negative, manifest = read_execution(output / 'negative/run', check.NATIVE_MEMCMP_REVISION, 12)
    failures = [r for r in negative['results'] if not r['passed']]
    if (negative['model_correction'] != 'upstream_native' or len(failures) != 1 or
            failures[0]['id'] != 'counter/add' or
            set(failures[0]['reasons']) != {'model_vs_expected', 'runtime_vs_expected'}):
        raise RuntimeError('negative control did not isolate the intentionally wrong expectation')
    if (output / 'allocator.log').read_text().count('PASS ') != 6:
        raise RuntimeError('incomplete scratch-allocation checks')
    check.json_write(output / 'report.json', dict(
        format='lean-svm-check/current-upstream-v1', status='passed',
        upstream_revision=check.NATIVE_MEMCMP_REVISION, suites=suites,
        passed=sum(SUITES.values()), allocator_checks=6,
        negative_control=dict(expected_failures=1, report_sha256=check.digest(output / 'negative/run/report.json')),
        scope='Finite one-account sBPF v0 executions, six allocator checks, and a deliberately wrong expectation. '
              'No general CPI, SHA-256, sBPF v3, or binary refinement coverage.'))
    print(f'Verified {sum(SUITES.values())} external fixtures, six allocator checks, and the negative control.')


if __name__ == '__main__':
    main()
