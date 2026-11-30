#!/usr/bin/env python3
"""Execute independent SHA-256 expectations and require a wrong digest to fail."""
import argparse
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check
from scripts.check_error_propagation import read_execution
from scripts.sha256_fixtures import manifest

REVISION = check.NATIVE_MEMCMP_REVISION


def verify(output, revision=REVISION):
    expected = manifest()
    count = len(expected['fixtures'])
    positive, actual = read_execution(output / 'positive', revision, count)
    if actual != expected or positive['failed'] or positive['model_correction'] != 'upstream_native':
        raise RuntimeError('positive run does not match the independently generated expectations')
    source = check.ROOT / 'examples/sha256/UserFixture.lean'
    if check.digest(output / 'positive/UserFixture.lean') != check.digest(source):
        raise RuntimeError('executed SHA-256 source differs from the fixture source')
    wrong = copy.deepcopy(expected)
    wrong['fixtures'][0]['expected']['data'][4] ^= 1
    negative, actual = read_execution(output / 'negative', revision, count)
    failures = [row for row in negative['results'] if not row['passed']]
    if (actual != wrong or len(failures) != 1 or failures[0]['id'] != 'sha256/known-0' or
            set(failures[0]['reasons']) != {'model_vs_expected', 'runtime_vs_expected'}):
        raise RuntimeError('negative control must isolate the deliberately incorrect digest')
    for key in ('source_sha256', 'runner_sha256', 'versions', 'target', 'runtime', 'scope', 'model_correction'):
        if positive[key] != negative[key]:
            raise RuntimeError(f'positive/negative execution configuration differs: {key}')
    for name in ('UserFixture.lean', 'NativeAdapter.lean', 'programs/arithmetic.so', 'fixtures.jsonl'):
        if check.digest(output / 'positive' / name) != check.digest(output / 'negative' / name):
            raise RuntimeError(f'negative control changed execution input or binary: {name}')
    result = dict(format='lean-svm-check/sha256-v1', status='passed', upstream_revision=revision,
                  passed=count, failed=0, negative_control=dict(expected_failures=1, observed_failures=1),
                  oracle='Python hashlib.sha256 with three fixed known-answer vectors',
                  oracle_source_sha256=check.digest(check.ROOT / 'scripts/sha256_fixtures.py'),
                  reports={name: check.digest(output / name / 'report.json') for name in ('positive', 'negative')},
                  scope=f'One program-owned non-signer account; {check.runtime_config(revision)["target"]}; 0..3 valid slice descriptors; '
                        '0..129 payload bytes; all 32 digest bytes and state canaries. Invalid descriptor '
                        'ranges are rejected by the fixture entrypoint before the syscall. No raw invalid '
                        'pointer, 20000-slice limit, general access-fault, CPI, or binary refinement coverage.')
    check.json_write(output / 'report.json', result)
    print(f'Verified {count} SHA-256 cases and exactly one rejected incorrect digest.')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source', default=check.UPSTREAM)
    parser.add_argument('--revision', choices=check.NATIVE_MODEL_REVISIONS, default=REVISION)
    parser.add_argument('--verify-existing', action='store_true')
    args = parser.parse_args()
    output = args.output.resolve()
    if not args.verify_existing:
        if output.exists() and any(output.iterdir()):
            raise ValueError('output must be new or empty')
        output.mkdir(parents=True, exist_ok=True)
        package = output / 'negative-input'
        package.mkdir()
        wrong = manifest()
        wrong['fixtures'][0]['expected']['data'][4] ^= 1
        check.json_write(package / 'manifest.json', wrong)
        shutil.copyfile(check.ROOT / 'examples/sha256/UserFixture.lean', package / 'UserFixture.lean')
        for name, path, expected_exit in (
                ('positive', check.ROOT / 'examples/sha256/manifest.json', 0),
                ('negative', package / 'manifest.json', 1)):
            completed = subprocess.run([sys.executable, str(check.ROOT / 'external.py'), '--manifest', str(path),
                                        '--revision', args.revision, '--source', args.source,
                                        '--output', str(output / name)], cwd=check.ROOT, timeout=1200, check=False)
            if completed.returncode != expected_exit:
                raise RuntimeError(f'{name}: expected exit {expected_exit}, got {completed.returncode}')
    verify(output, args.revision)


if __name__ == '__main__':
    main()
