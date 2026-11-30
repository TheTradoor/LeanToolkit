#!/usr/bin/env python3
"""Compare bounded account fixtures using native Lean and checked LiteSVM transactions."""
import argparse
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import re
import subprocess
import sys
import check
import external

FORMAT = 'lean-svm-check/accounts-v1'
KEYS = [list(bytes.fromhex(value)) for value in ('8a88e3dd7409f195fd52db2d3cba5d72ca6709bf1d94121bf3748801b40f6f5c', '8139770ea87d175f56a35466c34c7ecccb8d8a91b4ee37a25df60f5b8fc9b394', 'ed4928c628d1c2c6eae90338905995612959273a5c63f93636c14614ac8737d1')]
CODES = {0, *[n << 32 for n in (2, 3, 4, 5, 7, 8, 11, 24)]}
FIELDS = {'id', 'address', 'owner', 'signer', 'writable', 'lamports', 'executable', 'data'}


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./-]{0,119}', value)


def validate_account(account):
    external.exact_keys(account, FIELDS, 'account')
    if not identifier(account['id']):
        raise ValueError('invalid account ID')
    for name in ('address', 'owner'):
        external.byte_array(account[name], 32, name)
        if len(account[name]) != 32:
            raise ValueError('pubkeys must contain exactly 32 bytes')
    if account['address'] not in KEYS:
        raise ValueError('account address is outside the deterministic test-key catalog')
    for flag in ('signer', 'writable', 'executable'):
        if type(account[flag]) is not bool:
            raise ValueError(f'{flag} must be boolean')
    if account['executable']:
        raise ValueError('executable fixture accounts require a separate loader contract')
    if type(account['lamports']) is not int or not 2_000_000 <= account['lamports'] <= 1_000_000_000:
        raise ValueError('initial lamports must be in 2000000..1000000000')
    external.byte_array(account['data'], 64, 'account data')


def load_manifest(path):
    path = Path(path).resolve()
    raw = path.read_bytes()
    if len(raw) > external.MAX_MANIFEST:
        raise ValueError('manifest exceeds 512 KiB')
    manifest = json.loads(raw, object_pairs_hook=external.unique_object,
                          parse_constant=lambda v: (_ for _ in ()).throw(ValueError(f'invalid number {v}')))
    external.exact_keys(manifest, {'format', 'source', 'entrypoint', 'fixtures'}, 'manifest')
    if manifest['format'] != FORMAT or manifest['source'] != 'UserFixture.lean' or manifest['entrypoint'] != 'UserFixture.entrypoint':
        raise ValueError('unsupported account fixture contract')
    source = path.parent / 'UserFixture.lean'
    if source.is_symlink() or not source.is_file():
        raise ValueError('source must be a regular local file')
    contents = source.read_bytes()
    if not 1 <= len(contents) <= external.MAX_SOURCE:
        raise ValueError('invalid source size')
    contents.decode('utf-8')
    fixtures = manifest['fixtures']
    if not isinstance(fixtures, list) or not 1 <= len(fixtures) <= 256:
        raise ValueError('expected 1..256 fixtures')
    ids = set()
    for fixture in fixtures:
        external.exact_keys(fixture, {'id', 'data', 'accounts', 'expected'}, 'fixture')
        if not identifier(fixture['id']) or fixture['id'] in ids:
            raise ValueError('fixture IDs must be valid and unique')
        ids.add(fixture['id'])
        external.byte_array(fixture['data'], 136, 'instruction')
        accounts = fixture['accounts']
        if not isinstance(accounts, list) or len(accounts) > 3:
            raise ValueError('expected 0..3 distinct accounts')
        addresses, names = set(), set()
        for account in accounts:
            validate_account(account)
            address = tuple(account['address'])
            if address in addresses or account['id'] in names:
                raise ValueError('duplicate account ID or aliased address')
            addresses.add(address)
            names.add(account['id'])
        expected = fixture['expected']
        external.exact_keys(expected, {'code', 'accounts'}, 'expected')
        if type(expected['code']) is not int or expected['code'] not in CODES:
            raise ValueError('unsupported program result code')
        if not isinstance(expected['accounts'], list) or len(expected['accounts']) != len(accounts):
            raise ValueError('expected observations must include every account')
        for before, after in zip(accounts, expected['accounts']):
            validate_account(after)
            if any(before[key] != after[key] for key in FIELDS - {'data'}):
                raise ValueError('metadata changes are outside this contract')
            if len(before['data']) != len(after['data']):
                raise ValueError('resizing is outside this contract')
            if expected['code'] and before != after:
                raise ValueError('failed transactions must roll back every account')
    return manifest, contents


def compare(fixtures, model, runtime):
    ids = [f['id'] for f in fixtures]
    for label, rows in (('model', model), ('runtime', runtime)):
        if [row.get('id') for row in rows] != ids:
            raise ValueError(f'{label} outcomes must match fixture ordering exactly')
    results = []
    for fixture, native, compiled in zip(fixtures, model, runtime):
        expected = fixture['expected']
        m = {k: native[k] for k in expected}
        r = {k: compiled[k] for k in expected}
        reasons = []
        if m != expected: reasons.append('model_vs_expected')
        if r != expected: reasons.append('runtime_vs_expected')
        if m != r: reasons.append('model_vs_runtime')
        if compiled['code'] is None or (compiled['code'] == 0 and compiled['runtime_error'] is not None):
            reasons.append('unexpected_runtime_error')
        if native['model_limitations']:
            reasons.append('model_contract_violation')
        results.append(dict(id=fixture['id'], passed=not reasons, reasons=reasons,
                            expected=expected, model=native, runtime=compiled))
    return results


def hashes():
    return check.source_hashes() | {p: check.digest(check.ROOT / p) for p in
                                  ('accounts.py', 'external.py', 'runner/src/bin/account-runner.rs')}


def run(args):
    manifest, source = load_manifest(args.manifest)
    initial_hashes = hashes()
    output = Path(args.output).resolve()
    if output.exists():
        raise ValueError('output must not exist; preserve previous evidence')
    output.mkdir(parents=True)
    check.json_write(output / 'manifest.json', manifest)
    (output / 'UserFixture.lean').write_bytes(source)
    check.WORK = check.ROOT / '.work/accounts'
    check.prepare(args.source, output, args.revision)
    (check.WORK / 'UserFixture.lean').write_bytes(source)
    adapter = (check.ROOT / 'overlay/AccountMain.lean').read_bytes()
    (output / 'NativeAdapter.lean').write_bytes(adapter)
    with (check.WORK / 'lakefile.toml').open('a') as lakefile:
        lakefile.write('\n[[lean_lib]]\nname = "UserFixture"\n\n[[lean_exe]]\nname = "account-model"\nroot = "AccountMain"\n')
    version = check.capture(['lake', 'env', 'lean', '--version'], check.WORK)
    if 'version 4.36.0,' not in version:
        raise RuntimeError('expected Lean 4.36.0')
    print('Building account model and compiled entrypoint', flush=True)
    check.invoke(['lake', 'build', 'LeanSVM', 'lean-svm', 'UserFixture', 'account-model'], check.WORK, output / 'lean-build.log')
    binary = output / 'program.so'
    check.invoke(check.compile_command('UserFixture', 'UserFixture.entrypoint', binary,
                                       args.revision, dump=True), check.WORK, output / 'compile.log')
    check.verify_elf_target(binary, args.revision)
    runner = check.build_runner(args.revision, 'account-runner', output)
    fixtures_path = output / 'fixtures.jsonl'
    fixtures_path.write_text(''.join(json.dumps({k: f[k] for k in ('id', 'data', 'accounts')}) + '\n'
                                     for f in manifest['fixtures']))
    native = check.evaluate(check.WORK / '.lake/build/bin/account-model', [fixtures_path], output / 'model.jsonl', check.WORK)
    runtime = check.evaluate(runner, [binary, fixtures_path], output / 'runtime.jsonl', check.ROOT)
    rows = compare(manifest['fixtures'], native, runtime)
    if hashes() != initial_hashes:
        raise RuntimeError('tool sources changed during execution')
    passed = sum(row['passed'] for row in rows)
    report = dict(format=FORMAT, status='passed' if passed == len(rows) else 'failed',
        created_at=datetime.now(timezone.utc).isoformat(), upstream_revision=args.revision,
        fixture_count=len(rows), passed=passed, failed=len(rows)-passed, results=rows,
        target=check.runtime_config(args.revision)['target'], runtime=check.runtime_config(args.revision)['runtime'],
        model_correction='upstream_native', compiler_patch_sha256=None,
        oracle='fixture_author_expectations', source_sha256=initial_hashes,
        artifact_sha256={p.name: check.digest(p) for p in (output / 'manifest.json', output / 'UserFixture.lean',
                        output / 'NativeAdapter.lean', binary, fixtures_path)}, runner_sha256=check.digest(runner),
        versions=dict(lean=version, rust=check.capture(['rustc', '+' + check.runtime_config(args.revision)['rust'], '--version'], check.ROOT)),
        scope=dict(max_accounts=3, duplicate_accounts='rejected', fee_payer='separate; balance excluded',
                   transaction_checks='enabled', metadata_mutation='unsupported', resizing='unsupported',
                   raw_runtime_faults='reported separately; never matched to a program code', cpi='not covered'))
    check.json_write(output / 'report.json', report)
    print(f'{passed}/{len(rows)} passed; report: {output / "report.json"}', flush=True)
    return 0 if passed == len(rows) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--source', default=check.UPSTREAM)
    parser.add_argument('--revision', choices=check.NATIVE_MODEL_REVISIONS, default=check.NATIVE_MEMCMP_REVISION)
    args = parser.parse_args()
    try:
        (check.ROOT / '.work').mkdir(exist_ok=True)
        with (check.ROOT / '.work/accounts.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return run(args)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f'error: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
