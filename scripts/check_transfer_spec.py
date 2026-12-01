#!/usr/bin/env python3
"""Compare fresh v3 execution against a separately proved Lean transfer model."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import zipfile
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import accounts
import check
import lean_checker
from scripts.account_fixtures import manifest, account, case
from scripts.diagnose_fault_cu import ARCHIVE, PREFIX, invoke


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    package = ROOT / 'specs/transfer'
    version = invoke(['lake', 'env', 'lean', '--version'], package)
    if 'version 4.36.0,' not in version:
        raise RuntimeError('Lean 4.36.0 required')
    build = invoke(['lake', 'build'], package)
    (out / 'proof-build.log').write_text(build)
    # Force audit output even when Lake reused cached compiled modules.
    audit = invoke(['lake', 'env', 'lean', 'Audit.lean'], package)
    if audit.count('TRANSFER_PROOF=') != 6:
        raise RuntimeError('incomplete transfer proof audit')
    (out / 'proof-audit.log').write_text(audit)
    spec = package / '.lake/build/bin/transfer-spec'
    digest = next(line.split()[0] for line in (ROOT / 'SHA256SUMS').read_text().splitlines()
                  if line.split()[-1].lstrip('*') == ARCHIVE)
    if check.digest(ROOT / ARCHIVE) != digest:
        raise ValueError('archive hash mismatch')
    with zipfile.ZipFile(ROOT / ARCHIVE) as z:
        binary = out / 'program.so'
        binary.write_bytes(z.read(PREFIX + 'program.so'))
        recorded = json.loads(z.read(PREFIX + 'report.json'))
    if check.digest(binary) != recorded['artifact_sha256']['program.so']:
        raise ValueError('ELF hash mismatch')
    check.verify_elf_target(binary, check.SBPF_V3_REVISION)
    fixtures = []
    for f in manifest()['fixtures']:
        if (len(f['data']) == 9 and f['data'][0] in (1, 2) and len(f['accounts']) >= 2
                and all(a['owner'] == [9]*32 and a['writable'] and not a['executable']
                        and len(a['data']) >= 40 for a in f['accounts'][:2])):
            fixtures.append(deepcopy(f))
    # Fresh cases include boundaries absent from the recorded transfer subset.
    vectors = [(0,0,0),(0,0,1),(1,0,1),(40,10,5),(2**64-1,0,2**64-1),
               (2**64-1,1,2**64-1),(1,2**64-2,1),(1,2**64-1,1)]
    for n,(sender,receiver,amount) in enumerate(vectors):
        for mode in ('ok','missing-signer','wrong-authority','rollback'):
            a,b = account(1,sender),account(2,receiver)
            if mode == 'missing-signer': a['signer'] = False
            if mode == 'wrong-authority': a['data'][:32] = b['address']
            fixtures.append(case(f'spec/{n}/{mode}', [a,b], op=2 if mode == 'rollback' else 1,
                                 amount=amount))
    models = []
    for f in fixtures:
        a,b = f['accounts'][:2]
        params = [int.from_bytes(bytes(a['data'][32:40]),'little'),
                  int.from_bytes(bytes(b['data'][32:40]),'little'),
                  int.from_bytes(bytes(f['data'][1:]),'little'),int(a['signer']),
                  int(a['data'][:32] == a['address']),int(f['data'][0] == 2)]
        transition = json.loads(invoke([spec, *params]))
        after = deepcopy(f['accounts'])
        for target,value in zip(after, (transition['sender'],transition['receiver'])):
            target['data'][32:40] = list(value.to_bytes(8,'little'))
        f['expected'] = dict(code=transition['code'],accounts=after)
        models.append(dict(id=f['id'],**f['expected'],model_limitations=[]))
    inputs = out / 'fixtures.jsonl'
    inputs.write_text(''.join(json.dumps({k:f[k] for k in ('id','data','accounts')})+'\n' for f in fixtures))
    invoke(['cargo','+1.97.1','build','--locked','--release','--manifest-path',ROOT/'runner-v3/Cargo.toml','--bin','account-runner'])
    runtime = [json.loads(line) for line in invoke([ROOT/'runner-v3/target/release/account-runner',binary,inputs]).splitlines()]
    rows = accounts.compare(fixtures, models, runtime)
    if len(rows) != len(fixtures) or not all(r['passed'] for r in rows):
        raise RuntimeError('compiled execution differs from Lean specification')
    bad = deepcopy(fixtures[0]); bad['expected']['accounts'][1]['data'][32] ^= 1
    control = accounts.compare([bad], [models[0]], [runtime[0]])[0]
    if control['passed']:
        raise RuntimeError('wrong-specification negative control was accepted')
    for args in (['-1','0','0','1','1','0'],[str(2**64),'0','0','1','1','0'],['0','0','0','2','1','0']):
        r = subprocess.run([str(spec),*args],capture_output=True,check=False)
        if r.returncode != 2 or r.stdout:
            raise RuntimeError('invalid model input accepted')
    check.json_write(out/'report.json', dict(format='leantoolkit/transfer-spec-v1',status='passed',
        checked_properties=6,cases=len(rows),results=rows,negative_control=control,
        harness_sha256={name:check.digest(ROOT/name) for name in ('scripts/check_transfer_spec.py','scripts/account_fixtures.py','runner-v3/Cargo.lock','runner/src/bin/account-runner.rs')},
        program_sha256=check.digest(binary),spec_binary_sha256=check.digest(spec),
        spec_source_sha256={p.name:check.digest(p) for p in package.glob('*') if p.is_file() and p.name!='build.log'},
        verdict_engine=lean_checker.identity(),
        scope='Fresh LiteSVM execution of recorded compiled account example against Lean data-balance specification. Finite refinement tests; not a compiler or SPL Token proof.'))
    print(json.dumps(dict(status='passed',cases=len(rows),properties=6,negative_control_detected=True)))
    return 0

if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:
        print(f'transfer specification check failed: {e}', file=sys.stderr)
        raise SystemExit(2)
