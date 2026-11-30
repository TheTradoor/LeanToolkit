#!/usr/bin/env python3
"""Reproduce six known failures, then check a local compiler correction."""
import argparse
import fcntl
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check
from fixtures import corpus


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--source', default=check.UPSTREAM)
    parser.add_argument('--revision', choices=(check.REGRESSION_REVISION, check.LATEST_REVISION), default=check.LATEST_REVISION)
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError('output must be new or empty')
    output.mkdir(parents=True, exist_ok=True)
    patch = check.ROOT / 'proposals/0003-reserve-rematerialization-scratch.patch'
    provenance = check.source_hashes() | {'scripts/check_compiler_patch.py': check.digest(__file__),
                                         str(patch.relative_to(check.ROOT)): check.digest(patch)}
    check.WORK = check.ROOT / '.work/compiler-check'
    check.WORK.parent.mkdir(exist_ok=True)
    with (check.WORK.parent / 'compiler-check.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check.prepare(args.source, output, args.revision)
        check.apply_patch('0001-memcmp-model.patch', output)
        lean_version = check.capture(['lake', 'env', 'lean', '--version'], check.WORK)
        if 'version 4.36.0,' not in lean_version:
            raise RuntimeError('Lean 4.36.0 required')
        cases = corpus(20261125, 128)
        fixtures = output / 'fixtures.jsonl'
        fixtures.write_text(''.join(json.dumps(c, separators=(',', ':')) + '\n' for c in cases))
        check.invoke(['cargo', 'build', '--locked', '--release', '--manifest-path', 'runner/Cargo.toml'],
                     check.ROOT, output / 'runner-build.log')
        metadata = json.loads(check.capture(['cargo', 'metadata', '--locked', '--no-deps', '--format-version', '1',
                                            '--manifest-path', 'runner/Cargo.toml'], check.ROOT))
        runner = Path(metadata['target_directory']) / 'release/lean-svm-check-runner'
        # Both runs already have the memcmp model correction; baseline here means no additional model patch.
        before = check.check_mode('baseline', cases, fixtures, runner, output / 'before')
        check.invoke(['lake', 'exe', 'lean-svm', 'build', 'Conformance.Programs', 'Conformance.arithmeticEntry',
                      '--sbpf', 'v0', '--dump-ir', '--dump-asm', '-o', str(output / 'before/programs/arithmetic.so')],
                     check.WORK, output / 'before/assembly.log')
        check.invoke(['git', 'apply', '--check', str(patch)], check.WORK, output / 'patch-check.log')
        check.invoke(['git', 'apply', str(patch)], check.WORK, output / 'patch-apply.log')
        try:
            after = check.check_mode('baseline', cases, fixtures, runner, output / 'after')
            check.invoke(['lake', 'exe', 'lean-svm', 'build', 'Conformance.Programs', 'Conformance.arithmeticEntry',
                          '--sbpf', 'v0', '--dump-ir', '--dump-asm', '-o', str(output / 'after/programs/arithmetic.so')],
                         check.WORK, output / 'after/assembly.log')
            examples = check.upstream_examples(output)
        finally:
            check.invoke(['git', 'apply', '--reverse', str(patch)], check.WORK, output / 'patch-restore.log')
        expected_ids = {f'arithmetic/wide/2/{n}' for n in (23, 24, 25, 51, 52, 53)}
        known = {row['id'] for row in before['failures']} == expected_ids
        reasons = all(set(row['reasons']) == {'runtime_vs_reference', 'model_vs_runtime'} for row in before['failures'])
        unchanged = provenance == check.source_hashes() | {'scripts/check_compiler_patch.py': check.digest(__file__),
                                                         str(patch.relative_to(check.ROOT)): check.digest(patch)}
        if not unchanged:
            raise RuntimeError('tool sources changed while the comparison was running')
        passed = known and reasons and after['failed'] == 0
        for label, summary in (('before', before), ('after', after)):
            for filename, expected_hash in summary['artifact_sha256'].items():
                if check.digest(output / label / 'programs' / filename) != expected_hash:
                    raise RuntimeError('assembly dump changed an executed artifact')
        check.json_write(output / 'report.json', dict(format='lean-svm-check/compiler-patch-v1',
            status='passed' if passed else 'failed', upstream_revision=args.revision,
            source_sha256=provenance, fixture_sha256=check.digest(fixtures), runner_sha256=check.digest(runner),
            lean_version=lean_version, rust_version=check.capture(['rustc', '--version'], check.ROOT),
            model_correction='0001-memcmp-model.patch', compiler_patch=str(patch.relative_to(check.ROOT)),
            before=before, after=after, patched_upstream_examples=examples,
            scope='Bounded execution evidence for a local patch; no upstream acceptance or universal correctness claim.'))
        print(f"{before['failed']} failures before; {after['failed']} after; {examples['examples']} patched examples passed")
        return 0 if passed else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f'error: {error}', file=sys.stderr)
        raise SystemExit(2)
