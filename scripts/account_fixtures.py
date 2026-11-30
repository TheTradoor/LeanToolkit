#!/usr/bin/env python3
"""Explicit expected transitions for the bounded account authorization example."""
from copy import deepcopy
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import accounts


def u64(value): return list(value.to_bytes(8, 'little'))


def account(index, value, **changes):
    result = dict(id=f'account-{index}', address=accounts.KEYS[index-1], owner=[9]*32,
                  signer=index == 1, writable=True, lamports=2_000_000,
                  executable=False, data=accounts.KEYS[0] + u64(value) + [170, 85])
    result.update(changes)
    return result


def case(name, initial, op=0, amount=5, code=0, balances=None, data=None):
    after = deepcopy(initial)
    if balances is not None:
        for a, value in zip(after, balances):
            a['data'][32:40] = u64(value)
    return dict(id=name, data=data if data is not None else [op]+u64(amount),
                accounts=deepcopy(initial), expected=dict(code=code << 32, accounts=after))


def manifest():
    a, b, c = account(1, 40), account(2, 10), account(3, 99, writable=False, owner=[7]*32)
    fixtures = [case('one/valid-signer', [a], balances=[45]),
        case('one/zero-amount', [a], amount=0, balances=[40]),
        case('one/max-value', [account(1, 2**64-2)], amount=1, balances=[2**64-1]),
        case('one/overflow', [account(1, 2**64-1)], amount=1, code=24),
        case('one/missing-signer', [a | {'signer':False}], code=8),
        case('one/wrong-authority', [a | {'data': accounts.KEYS[1]+a['data'][32:]}], code=2),
        case('one/wrong-owner', [a | {'owner':[7]*32}], code=7),
        case('one/read-only', [a | {'writable':False}], code=4),
        case('one/no-accounts', [], code=11),
        case('one/empty-data', [a], data=[], code=3),
        case('one/short-instruction', [a], data=[0], code=3),
        case('one/long-instruction', [a], data=[0]*10, code=3),
        case('one/unknown-op', [a], op=4, code=3),
        case('one/empty-state', [a | {'data':[]}], code=5),
        case('one/short-state', [a | {'data':a['data'][:39]}], code=5),
        case('one/exact-state', [a | {'data':a['data'][:40]}], balances=[45]),
        case('one/extra-read-only', [a,c], balances=[45]),
        case('one/wrong-signer-account', [a | {'signer':False}, b | {'signer':True}], code=8),
        case('two/transfer', [a,b], op=1, balances=[35,15]),
        case('two/zero-amount', [a,b], op=1, amount=0, balances=[40,10]),
        case('two/exact-balance', [a,b], op=1, amount=40, balances=[0,50]),
        case('two/underflow', [a,b], op=1, amount=41, code=24),
        case('two/receiver-overflow', [a,account(2,2**64-1)], op=1, code=24),
        case('two/insufficient-accounts', [a], op=1, code=11),
        case('two/receiver-wrong-owner', [a,b | {'owner':[7]*32}], op=1, code=7),
        case('two/receiver-read-only', [a,b | {'writable':False}], op=1, code=4),
        case('two/receiver-short-state', [a,b | {'data':b['data'][:39]}], op=1, code=5),
        case('two/rollback-both-writes', [a,b], op=2, code=2),
        case('two/extra-read-only-preserved', [a,b,c], op=1, balances=[35,15]),
        case('two/extra-signer-preserved', [a,b,c | {'signer':True}], op=1, balances=[35,15]),
        case('two/swapped-account-order', [b,a], op=1, code=8),
        case('two/distinct-balances-lamports', [a | {'lamports':3_000_000},b | {'lamports':4_000_000}],
             op=1, balances=[35,15])]
    # Exercise every account-stride alignment residue at the second account boundary.
    for size in range(40,49):
        first = a | {'data':a['data'][:40]+list(range(size-40))}
        fixtures.append(case(f'two/alignment-{size}', [first,b], op=1, balances=[35,15]))
    return dict(format=accounts.FORMAT, source='UserFixture.lean', entrypoint='UserFixture.entrypoint', fixtures=fixtures)


def controls():
    wrong = deepcopy(manifest())
    wrong['fixtures'] = [wrong['fixtures'][0]]
    wrong['fixtures'][0]['expected']['accounts'][0]['data'][32:40] = u64(46)
    a = account(1,40)
    faults = dict(format=accounts.FORMAT, source='UserFixture.lean', entrypoint='UserFixture.entrypoint', fixtures=[
        case('fault/raw-read-only-write', [a | {'writable':False}], op=3, balances=[5]),
        case('fault/raw-foreign-owner-write', [a | {'owner':[7]*32}], op=3, balances=[5])])
    return wrong, faults


if __name__ == '__main__':
    path = ROOT / 'examples/accounts/manifest.json'
    expected = json.dumps(manifest(), indent=2) + '\n'
    if '--check' in sys.argv:
        if path.read_text() != expected: raise SystemExit('account fixture drift')
    else: path.write_text(expected)
    print(f'{len(manifest()["fixtures"])} account fixtures')
