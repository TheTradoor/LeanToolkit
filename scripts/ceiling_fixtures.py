#!/usr/bin/env python3
"""Generate ceiling fixtures with Python arbitrary-precision integer expectations."""
import argparse
import json
from pathlib import Path
import random

MAX = (1 << 64) - 1


def expected(a, b, denominator):
    if denominator == 0:
        return 24 << 32, None
    quotient = (a * b + denominator - 1) // denominator
    return (24 << 32, None) if quotient > MAX else (0, quotient)


def manifest():
    triples = [
        (0, 0, 0), (0, MAX, 0), (MAX, 0, 0), (0, MAX, 1), (MAX, 0, MAX),
        (1, 1, 1), (1, 1, 2), (7, 9, 3), (7, 9, 4),
        ((1 << 32) - 1, (1 << 32) - 1, 1),
        ((1 << 32) - 1, (1 << 32) - 1, 2),
        (1 << 32, 1 << 32, 1), (1 << 32, 1 << 32, 2),
        (1 << 32, 1 << 32, 3), (MAX, MAX, MAX), (MAX, MAX, MAX - 1),
        (MAX, 1, 1), (MAX - 1, MAX - 1, MAX - 2),
        (MAX, MAX - 1, MAX), (MAX, 2, 3), (1 << 63, 3, 2),
        (1 << 63, 2, MAX), (1, MAX, MAX - 1),
    ]
    rng = random.Random(20261126)
    for i in range(128):
        bits = 32 if i % 4 == 0 else 64
        a, b = rng.getrandbits(bits), rng.getrandbits(bits)
        denominator = rng.choice([1, 2, 3, MAX, rng.getrandbits(64)])
        triples.append((a, b, denominator))
    fixtures = []
    initial = [165] * 16
    for i, (a, b, denominator) in enumerate(triples):
        code, quotient = expected(a, b, denominator)
        data = list(b''.join(n.to_bytes(8, 'little') for n in (a, b, denominator)))
        result = initial[:] if code else list(quotient.to_bytes(8, 'little')) + initial[8:]
        fixtures.append(dict(id=f'ceil/integer/{i}', data=data, state=initial[:], writable=True,
                             expected=dict(code=code, data=result, lamports=2_000_000)))
    for label, data, state, writable, code in (
        ('readonly', [0] * 24, initial, False, 4 << 32),
        ('short-state', [0] * 24, [165] * 7, True, 5 << 32),
        ('short-instruction', [0] * 23, initial, True, 3 << 32),
        ('long-instruction', [0] * 25, initial, True, 3 << 32),
    ):
        fixtures.append(dict(id=f'ceil/guard/{label}', data=data, state=state, writable=writable,
                             expected=dict(code=code, data=state[:], lamports=2_000_000)))
    return dict(format='lean-svm-check/external-v1', source='UserFixture.lean',
                entrypoint='UserFixture.entrypoint', fixtures=fixtures)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    path = Path(__file__).resolve().parents[1] / 'examples/mul-div-ceil/manifest.json'
    content = json.dumps(manifest(), indent=2) + '\n'
    if args.check:
        if path.read_text() != content:
            raise SystemExit('ceiling manifest differs from independent integer expectations')
        print('155 ceiling fixtures match the integer reference.')
    else:
        path.write_text(content)
