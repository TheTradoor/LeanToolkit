"""Deterministic, bounded fixtures and an independent integer oracle."""
import math
import random
import struct

MASK = (1 << 64) - 1
INVALID_DATA = 3 << 32
INVALID_ACCOUNT = 4 << 32
SMALL_ACCOUNT = 5 << 32
OVERFLOW = 24 << 32
CANARY = list(bytes.fromhex("a55ac33c112233445566778899aabbcc"))


def memcmp_case(name, left, right, length):
    if len(left) > 64 or len(right) > 64:
        raise ValueError("buffers exceed 64 bytes")
    return dict(id=name, kind="memcmp", writable=True, state=CANARY.copy(),
                data=list(struct.pack("<Q", length) + bytes(left).ljust(64, b"\0")
                          + bytes(right).ljust(64, b"\0")))


def arithmetic_case(name, op, a, b=0, d=1):
    return dict(id=name, kind="arithmetic", writable=True, state=CANARY.copy(),
                data=list(struct.pack("<BQQQ", op, a, b, d)))


def corpus(seed=20261125, random_cases=128):
    rng = random.Random(seed)
    cases = [memcmp_case("memcmp/equal-prefix", [7, 1], [7, 2], 2),
             memcmp_case("memcmp/zero-length-different", [255], [0], 0)]
    for n in range(65):
        same = [rng.randrange(256) for _ in range(64)]
        cases.append(memcmp_case(f"memcmp/equal/{n}", same, same, n))
    for offset in range(64):
        left, right = [7] * 64, [7] * 64
        left[offset], right[offset] = 0, 255
        cases.append(memcmp_case(f"memcmp/negative/{offset}", left, right, 64))
        cases.append(memcmp_case(f"memcmp/positive/{offset}", right, left, 64))
        cases.append(memcmp_case(f"memcmp/ignored-suffix/{offset}", left, right, offset))
    for a in (0, 1, 127, 128, 254, 255):
        for b in (0, 1, 127, 128, 254, 255):
            cases.append(memcmp_case(f"memcmp/byte/{a}/{b}", [a], [b], 1))
    edges = (0, 1, 2, (1 << 32) - 1, 1 << 32, (1 << 32) + 1, 1 << 63, MASK)
    for op in (0, 1):
        for a in edges:
            for b in edges:
                cases.append(arithmetic_case(f"arithmetic/{op}/{a}/{b}", op, a, b))
    for op in (2,):
        triples = [(a, b, d) for a, b in (
            (0, MASK), (1, MASK), ((1 << 32) - 1, (1 << 32) - 1),
            (1 << 32, 1 << 32), (MASK, MASK), (MASK, 2), (MASK, 1),
            ((1 << 63) + 1, 3)) for d in (0, 1, 2, 3, (1 << 32) - 1, 1 << 63, MASK)]
        for i, (a, b, d) in enumerate(triples):
            cases.append(arithmetic_case(f"arithmetic/wide/{op}/{i}", op, a, b, d))
    squares = {0, 1, 2, MASK}
    for root in (2, 3, 255, 256, 65535, 65536, (1 << 31), (1 << 32) - 1):
        squares.update((root * root - 1, root * root, root * root + 1))
    for a in sorted(squares):
        cases.append(arithmetic_case(f"arithmetic/sqrt/{a}", 4, a))
    for i in range(random_cases):
        left = [rng.randrange(256) for _ in range(64)]
        right = left.copy()
        if i % 3:
            k = rng.randrange(64)
            right[k] = (right[k] + rng.randrange(1, 256)) % 256
        cases.append(memcmp_case(f"memcmp/random/{i}", left, right, rng.randrange(65)))
        op = (0, 1, 2, 4)[i % 4]
        a, b, d = (rng.getrandbits(64) for _ in range(3))
        cases.append(arithmetic_case(f"arithmetic/random/{i}", op, a, b, d))
    for kind, base in (("memcmp", memcmp_case("", [1], [2], 1)),
                       ("arithmetic", arithmetic_case("", 0, 1, 2))):
        for label, change in (
            ("readonly", {"writable": False}),
            ("short-state", {"state": CANARY[:15]}),
            ("short-input", {"data": base["data"][:-1]}),
        ):
            cases.append({**base, **change, "id": f"{kind}/invalid/{label}"})
    cases.append(memcmp_case("memcmp/invalid/length", [1], [2], 65))
    cases.append(arithmetic_case("arithmetic/invalid/op", 255, 1, 2))
    assert len({c["id"] for c in cases}) == len(cases)
    return cases


def oracle(case):
    data = bytes(case["data"])
    state = list(case["state"])
    code = 0
    result = None
    width = 4 if case["kind"] == "memcmp" else 8
    if not case["writable"]:
        code = INVALID_ACCOUNT
    elif len(state) < 16:
        code = SMALL_ACCOUNT
    elif case["kind"] == "memcmp":
        if len(data) != 136 or int.from_bytes(data[:8], "little") > 64:
            code = INVALID_DATA
        else:
            length = int.from_bytes(data[:8], "little")
            result = next((a - b for a, b in zip(data[8:8 + length], data[72:72 + length]) if a != b), 0)
            result &= (1 << 32) - 1
    elif case["kind"] == "arithmetic":
        if len(data) != 25:
            code = INVALID_DATA
        else:
            op, a, b, d = struct.unpack("<BQQQ", data)
            if op == 0:
                result = a + b
            elif op == 1:
                result = a - b
            elif op == 2:
                if d == 0:
                    code = OVERFLOW
                else:
                    result = (a * b) // d
            elif op == 4:
                result = math.isqrt(a)
            else:
                code = INVALID_DATA
            if result is not None and not 0 <= result <= MASK:
                code = OVERFLOW
    else:
        raise ValueError("unsupported fixture kind")
    if code == 0:
        state[4:4 + width] = result.to_bytes(width, "little")
    return dict(id=case["id"], code=code, data=state, lamports=2_000_000)


def projection(outcome):
    return {field: outcome[field] for field in ("id", "code", "data", "lamports")}


def compare(cases, model, runtime):
    ids = [case["id"] for case in cases]
    for name, outcomes in (("model", model), ("runtime", runtime)):
        if [item["id"] for item in outcomes] != ids:
            raise ValueError(f"{name}: missing, duplicated, reordered, or unexpected results")
    rows = []
    for case, lean, svm in zip(cases, model, runtime):
        expected = oracle(case)
        l, r = projection(lean), projection(svm)
        reasons = []
        if l != expected:
            reasons.append("model_vs_reference")
        if r != expected:
            reasons.append("runtime_vs_reference")
        if l != r:
            reasons.append("model_vs_runtime")
        if not svm["owner_unchanged"] or not svm["executable_unchanged"]:
            reasons.append("unexpected_account_metadata")
        rows.append(dict(id=case["id"], kind=case["kind"], passed=not reasons,
                         reasons=reasons, expected=expected, model=lean, runtime=svm))
    return rows


def reduce_memcmp(case, preserves_failure):
    """Greedily reduce the comparison length and byte values within the fixed ABI.

    The caller defines the failure class. This is not a global minimality proof.
    """
    if case["kind"] != "memcmp" or len(case["data"]) != 136:
        raise ValueError("reducer requires a valid fixed-layout memcmp fixture")
    current = {**case, "data": list(case["data"]), "state": list(case["state"])}
    if not preserves_failure(current):
        raise ValueError("input does not exhibit the requested failure")
    length = int.from_bytes(bytes(current["data"][:8]), "little")
    for n in range(length):
        candidate = {**current, "data": list(struct.pack("<Q", n)) + current["data"][8:]}
        if preserves_failure(candidate):
            current, length = candidate, n
            break
    # Clear unused suffixes and reduce relevant bytes, preserving the failure.
    for i in range(8, 136):
        for value in (0, 1):
            if value >= current["data"][i]:
                continue
            candidate = {**current, "data": current["data"].copy()}
            candidate["data"][i] = value
            if preserves_failure(candidate):
                current = candidate
    return current
