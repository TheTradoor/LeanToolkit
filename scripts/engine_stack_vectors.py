"""Independent raw-byte vectors for the owned engine's fixed-stack V3 profile.

This module does not import the Lean assembler. Inputs include zero-initialized
stack reads, shared-frame pointers, frame reuse, depth/target fault ordering,
saved-register restoration and failures after observable input writes.
"""
import struct

CODE = 0x100000000
STACK = 0x200000000
STACK_SIZE = 4096 * 64


def ins(op, dst=0, src=0, offset=0, imm=0):
    return struct.pack("<BBhi", op, dst | src << 4, offset, imm)


def memory(*values):
    return list(b"".join(n.to_bytes(8, "little") for n in values))


EXIT = ins(0x95)


def vectors():
    # Region boundaries, not per-frame isolation: V3 maps a contiguous stack.
    for offset in (-1, 0, 1, 7, 4088, 4089, 4095, 4096,
                   STACK_SIZE - 8, STACK_SIZE - 7, STACK_SIZE - 1, STACK_SIZE):
        for writable in (False, True):
            data = memory(STACK + offset, 0xFEDCBA9876543210)
            for access in ("read", "write"):
                code = ins(0x79, 2, 1) + ins(0x79, 3, 1, 8)
                if access == "write":
                    code += ins(0x7b, 2, 3)
                code += ins(0x79, 0, 2) + EXIT
                yield f"stack/{access}/{offset}/{writable}", code, data, writable, 100
    # Every byte alignment, negative offsets and both signed offset extremes.
    for offset in (-32768, -4096, -4089, -8, -7, -1, 0, 1, 7, 32767):
        code = ins(0xb7, 2, imm=-1) + ins(0x7b, 10, 2, offset)
        code += ins(0x79, 0, 10, offset) + EXIT
        yield f"stack/r10-offset/{offset}", code, [], False, 100
    for base, offset in ((STACK - 1, 1), (STACK, -1), (0, -1), (2**64-1, 1)):
        code = ins(0x79, 2, 1) + ins(0x79, 0, 2, offset) + EXIT
        yield f"stack/address-wrap/{base}/{offset}", code, memory(base), True, 100

    # A callee changes every writable register. Only r6..r9 and r10 restore.
    prefix = b"".join(ins(0xb7, r, imm=100 + r) for r in range(10))
    body = b"".join(ins(0xb7, r, imm=200 + r) for r in range(10)) + EXIT
    code = prefix + ins(0x85, src=1, imm=1) + EXIT + body
    yield "call/preserved-and-scratch-registers", code, [], True, 100

    for depth in (0, 1, 2, 3, 31, 62, 63, 64, 65):
        chain = (ins(0x85, src=1, imm=1) + EXIT) * depth + EXIT
        yield f"call/depth/{depth}", chain, [], True, 1000
        # Each frame writes its own slot, making incorrect r10 increments visible.
        slots = (ins(0x7b, 10, 10, -8) + ins(0x85, src=1, imm=1) + EXIT) * depth + EXIT
        yield f"call/stack-slots/{depth}", slots, [], False, 1000
    recursive = ins(0x85, src=1, imm=-1) + EXIT
    for fuel in (1, 2, 3, 62, 63, 64, 65, 1000):
        yield f"call/recursive-budget/{fuel}", recursive, [], True, fuel
    # Finite recursion, with a base case and register preservation at each level.
    recursive = ins(0x79, 2, 1) + ins(0x85, src=1, imm=1) + EXIT
    recursive += ins(0x15, 2, offset=3) + ins(0x17, 2, imm=1)
    recursive += ins(0x85, src=1, imm=-3) + ins(0x07, imm=1) + EXIT
    for depth in (0, 1, 2, 10, 61, 62, 63):
        yield f"call/finite-recursion/{depth}", recursive, memory(depth), True, 1000
    # Backwards direct call from the entry path, returning to the right location.
    code = ins(0x05, offset=2) + ins(0xb7, imm=7) + EXIT + ins(0x85, src=1, imm=-3) + EXIT
    yield "call/backwards", code, [], True, 100
    # Consecutive calls reuse stack bytes; popping a frame must not zero them.
    code = ins(0xb7, 2, imm=42) + ins(0x85, src=1, imm=2) + ins(0x85, src=1, imm=3) + EXIT
    code += ins(0x7b, 10, 2, -8) + EXIT + ins(0x79, 0, 10, -8) + EXIT
    yield "call/frame-reuse", code, [], True, 100
    # Explicit pointers may reference the caller's frame. V3 is not frame-isolated.
    code = ins(0xbf, 2, 10) + ins(0x17, 2, imm=8) + ins(0x85, src=1, imm=2)
    code += ins(0x79, 0, 10, -8) + EXIT + ins(0xb7, 3, imm=42) + ins(0x7b, 2, 3) + EXIT
    yield "call/caller-stack-pointer", code, [], False, 100

    for register in range(10):
        for low_bits in (0, 1, 7):
            code = ins(0x79, register, 1) + ins(0x8d, register) + EXIT + ins(0xb7, imm=42) + EXIT
            yield f"callx/register/{register}/{low_bits}", code, memory(CODE + 24 + low_bits), True, 100
    for target in (0, CODE - 1, CODE + 32, CODE + 39, STACK, 2**64 - 1):
        code = ins(0x79, 2, 1) + ins(0x8d, 2) + EXIT + EXIT
        yield f"callx/invalid/{target}", code, memory(target), True, 100
    # A register call to entry, using r1 until the target load; fuel remains bounded.
    code = ins(0x79, 2, 1) + ins(0x8d, 2) + EXIT
    for fuel in (1, 2, 3, 127, 128, 129):
        yield f"callx/recursive/{fuel}", code, memory(CODE), True, fuel
    # Depth is checked before a register target is rejected, as in the pinned VM.
    code = (ins(0x85, src=1, imm=1) + EXIT) * 63 + ins(0x8d, 0) + EXIT
    yield "callx/depth-before-target", code, [], True, 1000
    # Mixed direct/indirect nesting with separate stack slots.
    code = ins(0x79, 2, 1) + ins(0x85, src=1, imm=1) + EXIT
    code += ins(0x7b, 10, 10, -8) + ins(0x8d, 2) + EXIT
    code += ins(0x7b, 10, 10, -8) + ins(0xb7, imm=42) + EXIT
    yield "call/mixed", code, memory(CODE + 48), False, 100

    failures = {
        "nonzero": ins(0xb7, imm=7),
        "read": ins(0x79, 0, 10, -8193),
        "write": ins(0x7b, 10, 0, -8193),
        "target": ins(0x8d, 0),
        "depth": ins(0x85, src=1, imm=-1),
        "budget": ins(0x05, offset=-1),
    }
    for name, failure in failures.items():
        code = ins(0x85, src=1, imm=1) + EXIT + ins(0xb7, 2, imm=99)
        code += ins(0x7b, 1, 2) + ins(0x7b, 10, 2, -8) + failure + EXIT
        yield f"call/rollback/{name}", code, memory(7), True, 100
    # A nonzero callee return is data, not a runtime fault. Entry may handle it.
    code = ins(0x85, src=1, imm=2) + ins(0xb7, imm=0) + EXIT
    code += ins(0xb7, 2, imm=99) + ins(0x7b, 1, 2) + ins(0xb7, imm=7) + EXIT
    yield "call/handled-nonzero-result", code, memory(7), True, 100
    # Exact fuel around both the callee return and final exit.
    code = ins(0x85, src=1, imm=1) + EXIT + EXIT
    for fuel in (1, 2, 3, 4):
        yield f"call/exact-budget/{fuel}", code, [], True, fuel
