#!/usr/bin/env python3
"""Check the changed loop-join branch with a synthetic LCNF continuation."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source', default=check.UPSTREAM)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError('output must be new or empty')
    output.mkdir(parents=True, exist_ok=True)
    fixture = output / 'LoopJoin.lean'
    shutil.copyfile(check.ROOT / 'contributions/loop-join-tests/LoopJoin.lean', fixture)
    revisions = (check.SCRATCH_FIXED_REVISION, check.ERROR_PROPAGATION_REVISION, check.NATIVE_MEMCMP_REVISION)
    results = []
    (check.ROOT / '.work').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='loop-join-', dir=check.ROOT / '.work') as temp:
        checkout = Path(temp) / 'upstream'
        check.invoke(['git', 'clone', '--no-checkout', '--', args.source, str(checkout)], check.ROOT, output / 'clone.log')
        for revision in revisions:
            dest = output / revision[:7]
            dest.mkdir()
            check.invoke(['git', 'checkout', '--detach', revision], checkout, dest / 'checkout.log')
            if check.capture(['git', 'rev-parse', 'HEAD'], checkout) != revision:
                raise RuntimeError('wrong upstream revision')
            lean = check.capture(['lake', 'env', 'lean', '--version'], checkout)
            if 'version 4.36.0,' not in lean:
                raise RuntimeError('expected Lean 4.36.0')
            print(f'checking loop join at {revision[:7]}', flush=True)
            check.invoke(['lake', 'build', 'LeanSVM'], checkout, dest / 'build.log')
            exit_code = check.invoke(['lake', 'env', 'lean', str(fixture)], checkout, dest / 'test.log', check=False)
            log = (dest / 'test.log').read_text()
            historical = revision == check.SCRATCH_FIXED_REVISION
            expected_exit, params = (1, 1) if historical else (0, 2)
            if exit_code != expected_exit or f'LOOP_JOIN_PARAMS={params}' not in log:
                raise RuntimeError(f'{revision}: unexpected loop-join result; see {dest}')
            if historical and 'loop join must retain both constructor tag and payload' not in log:
                raise RuntimeError('historical failure was not the targeted join assertion')
            if not historical and 'PASS non-tail recursive join retains tag and payload' not in log:
                raise RuntimeError('missing successful join assertion')
            if check.capture(['git', 'diff', '--name-only', 'HEAD'], checkout):
                raise RuntimeError('upstream sources changed')
            results.append(dict(upstream_revision=revision, exit_code=exit_code, join_parameters=params,
                                lean=lean, lower_source_sha256=check.digest(checkout / 'LeanSVM/Compiler/Lower.lean'),
                                log_sha256=check.digest(dest / 'test.log')))
    check.json_write(output / 'report.json', dict(
        format='lean-svm-check/loop-join-structure-v1', status='passed',
        fixture_sha256=check.digest(fixture), results=results,
        scope='Synthetic LCNF exercises the non-tail return branch. It establishes tag/payload '
              'retention in lowered IR, not a source-program runtime failure or binary refinement.'))
    print('Verified join width: 1 before, 2 after, 2 at dd409de.')


if __name__ == '__main__':
    main()
