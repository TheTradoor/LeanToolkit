#!/usr/bin/env python3
"""Replay bounded account evidence on a pinned independent sBPF implementation."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys

import accounts
import check
import external

ROOT = Path(__file__).resolve().parent
ADAPTER = ROOT / 'adapters/leansol/MatrixMain.lean'
LOCK = ROOT / 'adapters/leansol/source-lock.json'
ADAPTER_V3 = ROOT / 'adapters/leansol-v3/MatrixMain.lean'
LOCK_V3 = ROOT / 'adapters/leansol-v3/source-lock.json'
FORMAT = 'lean-svm-check/runtime-matrix-v1'
INPUTS = ('manifest.json', 'UserFixture.lean', 'NativeAdapter.lean', 'program.so', 'fixtures.jsonl')
EVIDENCE_FILES = (*INPUTS, 'model.jsonl', 'runtime.jsonl', 'report.json')
MAX_FILE = 16 * 1024 * 1024


def read_file(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
        raise ValueError(f'expected bounded regular file: {path}')
    return path.read_bytes()


def decode(raw):
    return json.loads(raw, object_pairs_hook=external.unique_object,
                      parse_constant=lambda x: (_ for _ in ()).throw(ValueError(f'invalid number {x}')))


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'invalid {label}')


def validate_observation(row, fixture, kind):
    fields = {'code', 'accounts', 'id'}
    fields |= {'model_limitations'} if kind == 'model' else {'compute_units'}
    fields |= {'runtime_error'} if kind == 'runtime' else set()
    fields |= {'status', 'outcome'} if kind == 'leansol' else set()
    external.exact_keys(row, fields, kind)
    if row['id'] != fixture['id']:
        raise ValueError('outcome ID/order mismatch')
    code = row['code']
    if code is not None:
        integer(code, 0, (1 << 64)-1, 'result code')
    elif kind == 'model':
        raise ValueError('native model must return a program code')
    if kind == 'model':
        limits = row['model_limitations']
        if not isinstance(limits, list) or any(not isinstance(x, str) for x in limits):
            raise ValueError('invalid model limitations')
    else:
        integer(row['compute_units'], 0, (1 << 64)-1, 'compute units')
    if kind == 'runtime':
        error = row['runtime_error']
        if error is not None and (not isinstance(error, str) or not error):
            raise ValueError('invalid runtime error')
        if (code == 0) != (error is None):
            raise ValueError('inconsistent runtime code/error')
    if kind == 'leansol':
        integer(row['status'], 0, (1 << 64)-1, 'runtime status')
        if not isinstance(row['outcome'], str) or not row['outcome']:
            raise ValueError('missing runtime outcome')
        # Pin-specific status mapping. Raw VM faults never become program errors.
        if ((row['status'] == 0 and code != 0) or
                (row['status'] == 9 and (code is None or code == 0)) or
                (row['status'] not in (0, 9) and code is not None)):
            raise ValueError('inconsistent independent runtime status/code')
    observed = row['accounts']
    if not isinstance(observed, list) or len(observed) != len(fixture['accounts']):
        raise ValueError('incomplete account observations')
    for before, after in zip(fixture['accounts'], observed):
        external.exact_keys(after, accounts.FIELDS, 'observed account')
        for name in ('address', 'owner'):
            external.byte_array(after[name], 32, name)
            if len(after[name]) != 32:
                raise ValueError('invalid observed pubkey')
        for name in ('signer', 'writable', 'executable'):
            if type(after[name]) is not bool:
                raise ValueError('invalid observed account flag')
        integer(after['lamports'], 0, (1 << 64)-1, 'observed lamports')
        external.byte_array(after['data'], 10240 + 64, 'observed data')
        if any(before[name] != after[name] for name in ('id', 'address', 'signer', 'writable')):
            raise ValueError('account observation identity changed')


def evidence_contract(report):
    revision = report.get('upstream_revision')
    if revision not in check.NATIVE_MODEL_REVISIONS:
        raise ValueError('unsupported account evidence contract/revision')
    config = check.runtime_config(revision)
    if (report.get('format') != accounts.FORMAT or report.get('target') != config['target'] or
            report.get('runtime') != config['runtime'] or report.get('model_correction') != 'upstream_native' or
            report.get('compiler_patch_sha256') is not None):
        raise ValueError('unsupported account evidence contract/revision')
    return config


def source_contract(target):
    if target == 'sbpf-v0':
        return ADAPTER, LOCK
    if target == 'sbpf-v3':
        return ADAPTER_V3, LOCK_V3
    raise ValueError('unsupported independent runtime target')


def load_evidence(directory):
    directory = Path(directory)
    for name in EVIDENCE_FILES:
        read_file(directory / name)
    manifest, _ = accounts.load_manifest(directory / 'manifest.json')
    report = decode(read_file(directory / 'report.json'))
    evidence_contract(report)
    external.exact_keys(report['artifact_sha256'], INPUTS, 'account artifact hashes')
    for name in INPUTS:
        if check.digest(directory / name) != report['artifact_sha256'][name]:
            raise ValueError(f'account artifact checksum mismatch: {name}')
    check.verify_elf_target(directory / 'program.so', report['upstream_revision'])
    fixtures = manifest['fixtures']
    inputs = [decode(line) for line in read_file(directory / 'fixtures.jsonl').splitlines() if line]
    if inputs != [{k: f[k] for k in ('id', 'data', 'accounts')} for f in fixtures]:
        raise ValueError('execution inputs differ from manifest')
    outcomes = []
    for kind in ('model', 'runtime'):
        rows = [decode(line) for line in read_file(directory / (kind + '.jsonl')).splitlines() if line]
        if len(rows) != len(fixtures):
            raise ValueError('outcome count mismatch')
        for fixture, row in zip(fixtures, rows):
            validate_observation(row, fixture, kind)
        outcomes.append(rows)
    rows = accounts.compare(fixtures, *outcomes)
    passed = sum(r['passed'] for r in rows)
    for field in ('fixture_count', 'passed', 'failed'):
        integer(report.get(field), 0, 256, field)
    if (report.get('results') != rows or report.get('fixture_count') != len(rows) or
            report.get('passed') != passed or report.get('failed') != len(rows)-passed or
            report.get('status') != ('passed' if passed == len(rows) else 'failed')):
        raise ValueError('account report verdict does not match observations')
    return manifest, *outcomes


def verify_source(source, target='sbpf-v0'):
    source = Path(source).resolve()
    _, lock_path = source_contract(target)
    lock = decode(lock_path.read_bytes())
    for name, digest in lock['files'].items():
        path = source / name
        if not path.resolve().is_relative_to(source) or check.digest(path) != digest or path.is_symlink():
            raise ValueError(f'independent runtime source mismatch: {name}')
    # Reject extra modules that could shadow a pinned import during compilation.
    observed = {str(p.relative_to(source)) for folder in ('leanc', 'lib', 'rt', 'client')
                for p in (source / folder).rglob('*') if p.is_file() and p.suffix in ('.c', '.h', '.lean')}
    pinned = {name for name in lock['files'] if Path(name).suffix in ('.c', '.h', '.lean')}
    if observed != pinned:
        raise ValueError('independent runtime source inventory differs from pin')
    return lock


def build_adapter(source, output, target='sbpf-v0'):
    verify_source(source, target)
    c_sources = sorted(str(p) for p in (source / 'leanc').glob('*.c'))
    compiler = output / 'leanc-from-source'
    check.invoke(['cc', '-std=gnu11', '-O2', '-ffreestanding', '-fno-stack-protector',
                  '-fno-builtin', '-nostdlib', '-static', '-o', str(compiler), *c_sources],
                 source, output / 'compiler-build.log')
    runner = output / 'leansol-matrix'
    check.invoke([str(compiler), '-I', str(source / 'rt'), '-I', str(source / 'lib'),
                  '-I', str(source / 'client'), '-o', str(runner), str(output / 'MatrixMain.lean')],
                 source, output / 'adapter-build.log')
    return runner


def command(runner, binary, fixture):
    result = [str(runner), str(binary), bytes(fixture['data']).hex(), '09' * 32]
    for a in fixture['accounts']:
        result.append(':'.join([a['id'], bytes(a['address']).hex(), bytes(a['owner']).hex(),
            str(a['lamports']), bytes(a['data']).hex(), ('s' if a['signer'] else '') + ('w' if a['writable'] else '')]))
    return result


def differences(left, right, path=''):
    """Exact field/byte paths, including length changes. No stringified equality."""
    if type(left) is not type(right):
        return [dict(path=path, left=left, right=right)]
    if isinstance(left, dict):
        rows = []
        for key in sorted(set(left) | set(right)):
            child = f'{path}.{key}' if path else key
            if key not in left or key not in right:
                rows.append(dict(path=child, left=left.get(key), right=right.get(key), missing=True))
            else:
                rows.extend(differences(left[key], right[key], child))
        return rows
    if isinstance(left, list):
        rows = [] if len(left) == len(right) else [dict(path=path + '.length', left=len(left), right=len(right))]
        for index, (a, b) in enumerate(zip(left, right)):
            rows.extend(differences(a, b, f'{path}[{index}]'))
        return rows
    return [] if left == right else [dict(path=path, left=left, right=right)]


def compare(fixture, native, reference, independent, require_cu_match=False):
    for kind, row in (('model', native), ('runtime', reference), ('leansol', independent)):
        validate_observation(row, fixture, kind)
    observations = dict(native_model=native, litesvm=reference, leansol=independent)
    projected = {name: {k: value[k] for k in ('code', 'accounts')} for name, value in observations.items()}
    diff = {name + '_vs_expected': differences(value, fixture['expected']) for name, value in projected.items()}
    diff['leansol_vs_litesvm'] = differences(projected['leansol'], projected['litesvm'])
    diff = {name: value for name, value in diff.items() if value}
    reasons = list(diff)
    if native['model_limitations']:
        reasons.append('native_model_contract_violation')
    # Two null codes are not evidence that two raw runtime faults are equivalent.
    if reference['code'] is None or independent['code'] is None:
        reasons.append('unmapped_runtime_fault')
    delta = independent['compute_units'] - reference['compute_units']
    if require_cu_match and delta:
        reasons.append('compute_units_differ')
    return dict(id=fixture['id'], passed=not reasons, reasons=reasons, differences=diff,
                compute_units_delta=delta, observations=observations, expected=fixture['expected'])


def run(args):
    source = Path(args.runtime_source).resolve()
    evidence = Path(args.accounts_evidence).resolve()
    output = Path(args.output).resolve()
    manifest, native, runtime = load_evidence(evidence)
    input_report = decode(read_file(evidence / 'report.json'))
    config = evidence_contract(input_report)
    target = config['target']
    adapter, lock_path = source_contract(target)
    lock = verify_source(source, target)
    selected = [i for i, f in enumerate(manifest['fixtures']) if args.case is None or f['id'] == args.case]
    if not selected:
        raise ValueError('requested case does not exist')
    adapter_hash = check.digest(adapter)
    tool_hashes = {name: check.digest(ROOT / name) for name in
                   ('runtime_matrix.py', 'accounts.py', 'external.py', 'check.py')}
    output.mkdir(parents=True, exist_ok=False)
    copied = output / 'account-evidence'
    copied.mkdir()
    for name in EVIDENCE_FILES:
        (copied / name).write_bytes(read_file(evidence / name))
    # Validate the actual copied bytes, closing the evidence copy race.
    copied_manifest, copied_native, copied_runtime = load_evidence(copied)
    if ((manifest, native, runtime) != (copied_manifest, copied_native, copied_runtime) or
            decode(read_file(copied / 'report.json')) != input_report):
        raise ValueError('account evidence changed during copying')
    shutil.copyfile(adapter, output / 'MatrixMain.lean')
    shutil.copyfile(lock_path, output / 'source-lock.json')
    shutil.copyfile(source / 'LICENSE', output / 'LICENSE-MidTermDev')
    runner = build_adapter(source, output, target)
    cases = output / 'cases'
    cases.mkdir()
    rows = []
    with (output / 'leansol.jsonl').open('w') as log:
        for index in selected:
            fixture = manifest['fixtures'][index]
            result = subprocess.run(command(runner, copied / 'program.so', fixture),
                                    capture_output=True, text=True, timeout=10, check=True)
            if len(result.stdout) > MAX_FILE:
                raise ValueError('runtime output too large')
            independent = decode(result.stdout)
            independent['id'] = fixture['id']
            log.write(json.dumps(independent, sort_keys=True) + '\n')
            row = compare(fixture, native[index], runtime[index], independent, args.require_cu_match)
            rows.append(row)
            if not row['passed']:
                # Numeric filenames prevent fixture IDs from becoming filesystem paths.
                check.json_write(cases / f'{index:03d}.json', dict(fixture=fixture, result=row))
    if (verify_source(source, target) != lock or check.digest(adapter) != adapter_hash or
            any(check.digest(ROOT / name) != value for name, value in tool_hashes.items()) or
            check.digest(output / 'MatrixMain.lean') != adapter_hash or
            decode((output / 'source-lock.json').read_bytes()) != lock):
        raise RuntimeError('runtime/adapter/tool sources changed during execution')
    passed = sum(row['passed'] for row in rows)
    report = dict(format=FORMAT, created_at=datetime.now(timezone.utc).isoformat(),
        status='passed' if passed == len(rows) else 'failed', fixture_count=len(rows),
        passed=passed, failed=len(rows)-passed, results=rows, require_cu_match=args.require_cu_match,
        runtime_revision=lock['revision'], upstream_revision=input_report['upstream_revision'],
        target=target, reference_runtime=config['runtime'], execution_mode='interpreter',
        input_report_sha256=check.digest(copied / 'report.json'), source_sha256=tool_hashes,
        adapter_sha256=adapter_hash, runtime_binary_sha256=check.digest(runner),
        compiler_binary_sha256=check.digest(output / 'leanc-from-source'),
        cc_version=check.capture(['cc', '--version'], source).splitlines()[0],
        scope=dict(accounts='accounts-v1; at most three distinct accounts', target=target,
            observation='Complete supplied account state; no fee payer observation',
            evidence='Native Lean and LiteSVM observations reused from checksum-validated account evidence; not authenticated',
            independent_runtime='Fresh per-case execution through unmodified Sbpf.process; signer flags are provided, not cryptographically verified',
            unsupported=['CPI in this adapter', 'transaction-level equivalence', 'sysvar-dependent programs',
                         'account aliases', 'resizing', 'arbitrary mainnet replay', 'proof of correctness']),
        replay=dict(tool='runtime_matrix.py', accounts_evidence='account-evidence',
                    select='--case <exact fixture ID>', require_cu_match=args.require_cu_match,
                    runtime_source_revision=lock['revision']))
    check.json_write(output / 'report.json', report)
    lines = ['# Runtime comparison', '', f'{passed}/{len(rows)} cases passed on {target}.', '',
             '| Case | Result | CU delta: Lean VM - LiteSVM | Reasons |', '| --- | --- | ---: | --- |']
    for row in rows:
        lines.append(f"| {row['id']} | {'pass' if row['passed'] else 'FAIL'} | {row['compute_units_delta']} | {', '.join(row['reasons'])} |")
    lines += ['', 'A passing row matches explicit expectations in all three observations.',
              'Raw runtime faults remain failures even when account rollback agrees.',
              'Existing native/LiteSVM evidence is reused; only Lean VM execution is fresh.',
              'Hashes provide integrity, not execution authentication. See docs/RUNTIME_MATRIX.md.', '']
    (output / 'REPORT.md').write_text('\n'.join(lines))
    files = sorted(p for p in output.rglob('*') if p.is_file())
    (output / 'SHA256SUMS').write_text(''.join(check.digest(p) + '  ' + str(p.relative_to(output)) + '\n' for p in files))
    print(f'{passed}/{len(rows)} passed; report: {output / "REPORT.md"}', flush=True)
    return 0 if passed == len(rows) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--accounts-evidence', required=True)
    parser.add_argument('--runtime-source', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--case', help='Replay one exact fixture ID')
    parser.add_argument('--require-cu-match', action='store_true', help='Also fail on any CU difference')
    args = parser.parse_args()
    try:
        return run(args)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f'runtime matrix error: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
