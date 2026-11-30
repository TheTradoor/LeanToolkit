"""SPL Transfer expectations, independent of either token-program implementation."""

from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import accounts
import upgrade

TOKEN = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"


def pubkey(s):
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    n = 0
    for c in s:
        n = n * 58 + alphabet.index(c)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return list(b"\0" * (len(s) - len(s.lstrip("1"))) + raw)


def u64(n):
    return list(n.to_bytes(8, "little"))


def token_account(index, amount, mint=None):
    data = (mint or [4] * 32) + accounts.KEYS[0] + u64(amount) + [0] * 93
    data[108] = 1
    return dict(
        id=f"token-{index}",
        address=accounts.KEYS[index],
        owner=pubkey(TOKEN),
        signer=False,
        writable=True,
        executable=False,
        lamports=50_000_000,
        data=data,
    )


def manifest():
    source = token_account(1, 100)
    dest = token_account(2, 7)
    authority = dict(
        id="authority",
        address=accounts.KEYS[0],
        owner=[0] * 32,
        signer=True,
        writable=False,
        executable=False,
        lamports=50_000_000,
        data=[],
    )
    fixtures = []
    for name, amount in [
        ("transfer", 5),
        ("zero", 0),
        ("full", 100),
        ("insufficient", 101),
        ("missing-signer", 5),
        ("mint-mismatch", 5),
    ]:
        before = deepcopy([source, dest, authority])
        after = deepcopy(before)
        code = 0
        error = None
        if name == "missing-signer":
            before[2]["signer"] = False
            after = deepcopy(before)
            code = 8 << 32
            error = "InstructionError(0, MissingRequiredSignature)"
        elif name == "mint-mismatch":
            before[1]["data"][:32] = [5] * 32
            after = deepcopy(before)
            code = 3
            error = "InstructionError(0, Custom(3))"
        elif amount > 100:
            code = 1
            error = "InstructionError(0, Custom(1))"
        else:
            after[0]["data"][64:72] = u64(100 - amount)
            after[1]["data"][64:72] = u64(7 + amount)
        fixtures.append(
            dict(
                id=f"token/{name}",
                data=[3] + u64(amount),
                accounts=before,
                program_accounts=[],
                expected=dict(
                    code=code, runtime_error=error, accounts=after, return_data=None
                ),
                max_compute_increase=0,
                max_compute_units=200_000,
            )
        )
    return dict(
        format=upgrade.FORMAT,
        program_id=pubkey(TOKEN),
        dependencies=[],
        fixtures=fixtures,
    )


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "examples/token-upgrade/manifest.json"
    text = json.dumps(manifest(), indent=2) + "\n"
    if "--check" in sys.argv:
        if path.read_text() != text:
            raise SystemExit("token fixture drift")
    else:
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    print("6 SPL Token transfer fixtures")
