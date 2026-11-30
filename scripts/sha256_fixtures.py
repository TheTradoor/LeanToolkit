#!/usr/bin/env python3
"""Generate bounded SHA-256 expectations independently with Python hashlib."""
import argparse
import hashlib
import json
from pathlib import Path
import random

ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT / 'examples/sha256/manifest.json'
STATE = bytes([0xA5, 0x5A, 0xC3, 0x3C]) + bytes([0xCC] * 32) + bytes(range(8))
KNOWN = [
    (b'', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'),
    (b'abc', 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'),
    (b'abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq',
     '248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1'),
]


def encoded(payload, slices):
    if len(payload) > 129 or len(slices) > 3:
        raise ValueError('outside the bounded instruction contract')
    header = [len(slices)]
    for offset, size in slices:
        if not 0 <= offset <= len(payload) or not 0 <= size <= len(payload) - offset:
            raise ValueError('slice outside payload')
        header.extend((offset, size))
    return header + [0] * (7 - len(header)) + list(payload)


def expected(data, state=STATE, writable=True):
    if not writable:
        code = 4 << 32
    elif len(state) < 40:
        code = 5 << 32
    elif len(data) < 7 or data[0] > 3:
        code = 3 << 32
    else:
        payload = bytes(data[7:])
        parts = []
        for i in range(data[0]):
            offset, size = data[1 + 2 * i:3 + 2 * i]
            if offset > len(payload) or size > len(payload) - offset:
                return dict(code=3 << 32, data=list(state), lamports=2_000_000)
            parts.append(payload[offset:offset + size])
        digest = hashlib.sha256(b''.join(parts)).digest()
        return dict(code=0, data=list(state[:4] + digest + state[36:]), lamports=2_000_000)
    return dict(code=code, data=list(state), lamports=2_000_000)


def manifest():
    cases = []

    def add(name, data, state=STATE, writable=True):
        cases.append(dict(id='sha256/' + name, data=data, state=list(state), writable=writable,
                          expected=expected(data, state, writable)))

    for i, (message, digest) in enumerate(KNOWN):
        if hashlib.sha256(message).hexdigest() != digest:
            raise RuntimeError('hashlib does not match a fixed known-answer vector')
        add(f'known-{i}', encoded(message, [(0, len(message))]))
    add('zero-descriptors', encoded(b'ignored', []))
    add('zero-descriptors-ignore-header', [0, 255, 255, 255, 255, 255, 255])
    for length in (0, 1, 2, 3, 7, 8, 31, 32, 55, 56, 57, 63, 64, 65, 111, 112, 119, 120, 127, 128, 129):
        payload = bytes((i * 37 + 11) % 256 for i in range(length))
        add(f'length-{length}', encoded(payload, [(0, length)]))
        midpoint = length // 2
        add(f'split-{length}', encoded(payload, [(0, midpoint), (midpoint, length - midpoint)]))
        add(f'empty-middle-{length}', encoded(payload, [(0, midpoint), (length, 0), (midpoint, length - midpoint)]))
    for split in range(4):
        add(f'abc-split-{split}', encoded(b'abc', [(0, split), (split, 3 - split)]))
    add('reordered', encoded(b'abcdef', [(3, 3), (0, 3)]))
    add('overlapping', encoded(b'abcdef', [(0, 4), (2, 4)]))
    add('repeated-slice', encoded(b'abcdef', [(0, 6), (0, 6), (0, 6)]))
    add('ignored-suffix', encoded(b'abc-not-hashed', [(0, 3)]))
    add('ignored-prefix', encoded(b'not-hashed-abc', [(11, 3)]))
    add('three-empty', encoded(b'', [(0, 0)] * 3))
    rng = random.Random(0x534841323536)
    for i in range(64):
        length = rng.randrange(130)
        payload = bytes(rng.randrange(256) for _ in range(length))
        slices = []
        for _ in range(rng.randrange(4)):
            offset = rng.randrange(length + 1)
            slices.append((offset, rng.randrange(length - offset + 1)))
        add(f'seeded-{i:02d}', encoded(payload, slices))
    valid = encoded(b'abc', [(0, 3)])
    add('read-only', valid, writable=False)
    add('state-39', valid, state=STATE[:39])
    add('state-40', valid, state=STATE[:40])
    add('state-64', valid, state=STATE + bytes(range(20)))
    add('empty-instruction', [])
    add('short-header', valid[:6])
    add('too-many-descriptors', [4] + valid[1:])
    add('offset-outside', [1, 4, 0, 0, 0, 0, 0] + list(b'abc'))
    add('length-outside', [1, 2, 2, 0, 0, 0, 0] + list(b'abc'))
    add('second-slice-outside', [2, 0, 3, 3, 1, 0, 0] + list(b'abc'))
    add('third-slice-outside', [3, 0, 1, 1, 2, 255, 1] + list(b'abc'))
    add('empty-slice-at-end', encoded(b'abc', [(3, 0)]))
    return dict(format='lean-svm-check/external-v1', source='UserFixture.lean',
                entrypoint='UserFixture.entrypoint', fixtures=cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = manifest()
    serialized = json.dumps(result, indent=2, sort_keys=True) + '\n'
    if args.check:
        if DESTINATION.read_text() != serialized:
            raise RuntimeError('recorded SHA-256 fixtures differ from the independent generator')
    else:
        DESTINATION.write_text(serialized)
    print(f'Verified {len(result["fixtures"])} SHA-256 fixture expectations.')


if __name__ == '__main__':
    main()
