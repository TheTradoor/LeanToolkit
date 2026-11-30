#!/usr/bin/env python3
"""Run the pinned developer quickstart; stop on missing tools or failed comparisons."""
import argparse
from datetime import datetime, timezone
import json
import platform
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import check
from scripts.check_error_propagation import read_execution
from scripts.sha256_fixtures import manifest as sha_manifest


def preflight():
    problems = []
    versions = dict(python=platform.python_version(), system=platform.system(), machine=platform.machine())
    if platform.system() != 'Linux' or platform.machine() not in ('x86_64', 'AMD64'):
        problems.append('Use Linux x86-64 (the validated platform).')
    if sys.version_info < (3, 12):
        problems.append('Install Python 3.12 or later; Python 3.12 is the validated version.')
    for name in ('git', 'lake', 'lean', 'cargo', 'rustc', 'cc'):
        if shutil.which(name) is None:
            problems.append(f'Missing {name} on PATH; see REPRODUCE.md.')
            continue
        try:
            command = ['lake', 'env', 'lean', '--version'] if name == 'lean' else [name, '--version']
            completed = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, timeout=60, check=False)
            versions[name] = completed.stdout.strip().splitlines()[0] if completed.stdout.strip() else ''
            if completed.returncode:
                problems.append(f'{name} is installed but its version command failed: {versions[name]}')
        except (OSError, subprocess.TimeoutExpired) as error:
            problems.append(f'{name} could not run: {error}')
    if 'lean' in versions and 'version 4.36.0,' not in versions['lean']:
        problems.append('Select Lean 4.36.0 before starting.')
    if 'rustc' in versions and not versions['rustc'].startswith('rustc 1.95.0 '):
        problems.append('Install Rust 1.95.0; rust-toolchain.toml pins this version.')
    return dict(status='failed' if problems else 'passed', versions=versions, problems=problems,
                network='The build needs GitHub and the Cargo registry. Preflight does not test network access.')


def run_step(name, command, output):
    print(name, flush=True)
    completed = subprocess.run(command, cwd=ROOT, check=False, timeout=1800)
    if completed.returncode:
        raise RuntimeError(f'{name}: command exited {completed.returncode}; evidence is in {output}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight-only', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--source', default=check.UPSTREAM, help='Upstream Git URL or an existing clone')
    parser.add_argument('--upstream-examples', action='store_true', help='Also run the ten upstream runtime groups')
    args = parser.parse_args()
    prerequisites = preflight()
    print(json.dumps(prerequisites, indent=2), flush=True)
    if prerequisites['problems']:
        return 2
    if args.preflight_only:
        return 0
    if args.output is None:
        parser.error('--output is required unless --preflight-only is used')
    output = args.output.resolve()
    if output.exists():
        raise ValueError('choose an output directory that does not exist; evidence is never overwritten')
    output.mkdir(parents=True)
    summary = dict(format='lean-svm-check/reproduction-v1', status='running',
                   started_at=datetime.now(timezone.utc).isoformat(), upstream_revision=check.NATIVE_MEMCMP_REVISION,
                   preflight=prerequisites, independent_developer_pilot=False)
    check.json_write(output / 'reproduction.json', summary)
    try:
        native_command = [sys.executable, str(ROOT / 'check.py'), 'run', '--mode', 'baseline',
                          '--revision', check.NATIVE_MEMCMP_REVISION, '--source', args.source,
                          '--output', str(output / 'native')]
        if args.upstream_examples:
            native_command.append('--upstream-examples')
        run_step('1/4: Native model and sBPF corpus', native_command, output)
        run_step('2/4: Validate portable evidence', [sys.executable, str(ROOT / 'check.py'), 'validate',
                                                   '--input', str(output / 'native/portable-report.json')], output)
        run_step('3/4: Execute the unmodified upstream Counter entrypoint',
                 [sys.executable, str(ROOT / 'external.py'), '--manifest',
                  str(ROOT / 'examples/upstream-counter-exact/manifest.json'), '--revision', check.NATIVE_MEMCMP_REVISION,
                  '--source', args.source, '--output', str(output / 'counter')], output)
        run_step('4/4: Independent SHA-256 fixtures and wrong-digest control',
                 [sys.executable, str(ROOT / 'scripts/check_sha256.py'), '--source', args.source,
                  '--output', str(output / 'sha256')], output)
        counter, _ = read_execution(output / 'counter', check.NATIVE_MEMCMP_REVISION, 19)
        native = json.loads((output / 'native/report.json').read_text())
        sha = json.loads((output / 'sha256/report.json').read_text())
        if (native['status'] != 'passed' or native['fixture_count'] != 771 or counter['failed'] or
                sha['status'] != 'passed' or sha['passed'] != len(sha_manifest()['fixtures'])):
            raise RuntimeError('completed evidence does not match the quickstart contract')
        summary.update(status='passed', cases=dict(native=771, upstream_counter=19, sha256=sha['passed']),
                       negative_control=sha['negative_control'],
                       reports={str(path.relative_to(output)): check.digest(path) for path in
                                (output / 'native/report.json', output / 'counter/report.json', output / 'sha256/report.json')})
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        summary.update(status='failed', error=str(error))
        raise
    finally:
        summary['finished_at'] = datetime.now(timezone.utc).isoformat()
        check.json_write(output / 'reproduction.json', summary)
    print(f'Reproduction passed. Summary: {output / "reproduction.json"}')
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f'Reproduction error: {exc}', file=sys.stderr)
        raise SystemExit(2)
