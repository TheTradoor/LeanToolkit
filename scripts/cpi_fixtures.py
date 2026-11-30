"""Explicit transitions for the bounded caller/callee contract."""

from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import accounts

FORMAT = "lean-svm-check/cpi-v1"
MAX = 2**64 - 1


def u64(n):
    return list(n.to_bytes(8, "little"))


def account(index, count, **changes):
    value = dict(
        id=f"account-{index}",
        address=accounts.KEYS[index - 1],
        owner=[8 + index] * 32,
        signer=index == 1,
        writable=True,
        lamports=50_000_000,
        executable=False,
        data=accounts.KEYS[0] + u64(count) + [170, 85],
    )
    return value | changes


def case(
    name, initial=None, op=0, amount=5, code=0, balances=None, data=None, callee=None
):
    initial = initial if initial is not None else [account(1, 40), account(2, 10)]
    after = deepcopy(initial)
    if balances is not None:
        for a, n in zip(after, balances):
            a["data"][32:40] = u64(n)
    return dict(
        id=name,
        data=[op] + u64(amount) if data is None else data,
        accounts=deepcopy(initial),
        callee=callee or [10] * 32,
        expected=dict(code=None if code is None else code << 32, accounts=after),
    )


def manifest():
    a, b = account(1, 40), account(2, 10)
    fixtures = [
        case("cpi/success", balances=[42, 15]),
        case("cpi/zero-amount", amount=0, balances=[42, 10]),
        case("cpi/callee-max", [a, account(2, MAX - 1)], amount=1, balances=[42, MAX]),
        case("cpi/callee-overflow", [a, account(2, MAX)], amount=1, code=24),
        case("cpi/caller-attempt-overflow", [account(1, MAX), b], code=24),
        case("cpi/caller-completion-overflow", [account(1, MAX - 1), b], code=24),
        case("cpi/callee-reject-before-write", op=1, code=2),
        case("cpi/callee-write-then-reject", op=2, code=2),
        case("cpi/caller-reject-after-cpi", op=3, code=2),
        case("cpi/propagated-signer", op=4, balances=[42, 15]),
        case("cpi/missing-signer", [a | {"signer": False}, b], code=8),
        case(
            "cpi/wrong-authority",
            [a, b | {"data": accounts.KEYS[1] + b["data"][32:]}],
            code=2,
        ),
        case("cpi/caller-readonly", [a | {"writable": False}, b], code=4),
        case("cpi/callee-readonly", [a, b | {"writable": False}], code=4),
        case("cpi/reduced-inner-writable", op=6, code=4),
        case("cpi/writable-request-with-permission", op=5, balances=[42, 15]),
        case("cpi/wrong-caller-owner", [a | {"owner": [7] * 32}, b], code=7),
        case("cpi/wrong-callee-owner", [a, b | {"owner": [7] * 32}], code=7),
        case("cpi/wrong-callee-program", callee=[11] * 32, code=7),
        case("cpi/short-caller-state", [a | {"data": a["data"][:39]}, b], code=5),
        case("cpi/short-callee-state", [a, b | {"data": b["data"][:39]}], code=5),
        case("cpi/empty-instruction", data=[], code=3),
        case("cpi/unknown-operation", op=8, code=3),
    ]
    return dict(format=FORMAT, fixtures=fixtures)


def controls():
    wrong = dict(format=FORMAT, fixtures=[deepcopy(manifest()["fixtures"][0])])
    wrong["fixtures"][0]["expected"]["accounts"][1]["data"][32:40] = u64(16)
    a, b = account(1, 40), account(2, 10)
    faults = dict(
        format=FORMAT,
        fixtures=[
            case(
                "cpi/fault-signer-escalation",
                [a | {"signer": False}, b],
                op=4,
                code=None,
            ),
            case(
                "cpi/fault-writable-escalation",
                [a, b | {"writable": False}],
                op=5,
                code=None,
            ),
        ],
    )
    return wrong, faults


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "examples/cpi/manifest.json"
    text = json.dumps(manifest(), indent=2) + "\n"
    if "--check" in sys.argv:
        if path.read_text() != text:
            raise SystemExit("CPI fixture drift")
    else:
        path.write_text(text)
    print(f"{len(manifest()['fixtures'])} CPI fixtures")
