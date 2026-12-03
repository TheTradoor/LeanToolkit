# Integer execution and weighted records

The owned Lean engine implements 58 sBPF V3 opcodes. This extension adds 64-bit
integer operations and conditional branches. It is an explicit subset, not a
full instruction set or source compiler. Its runtime does not call an external VM.

## Integer contract

| Family | Immediate / register encoding | Behavior |
| --- | --- | --- |
| `mul64` | `27` / `2f` | Low 64 bits of the product |
| `div64` | `37` / `3f` | Unsigned quotient |
| `mod64` | `97` / `9f` | Unsigned remainder |
| `or64` | `47` / `4f` | Bitwise OR |
| `and64` | `57` / `5f` | Bitwise AND |
| `xor64` | `a7` / `af` | Bitwise XOR |
| `lsh64` | `67` / `6f` | Left shift, discard high bits |
| `rsh64` | `77` / `7f` | Logical right shift, zero fill |
| `arsh64` | `c7` / `cf` | Arithmetic right shift, sign fill |

Append `_imm` or `_reg` to each mnemonic. Immediate operands are signed 32-bit
values extended to 64 bits, including unsigned division and remainder. Thus an
immediate of -1 is the unsigned value 18446744073709551615. This is the pinned
V3 behavior, not V2 PQR behavior. V2 PQR encodings remain unsupported.

Immediate division/remainder by zero is rejected before execution, even in
unreachable code. A zero register divisor raises `division_by_zero` at runtime
without writing the destination. Earlier staged writes are rolled back by the
sandbox commit policy. Multiplication wraps; it does not report overflow.

Immediate shifts must be 0..63. Register shifts use the low six bits of the shift
amount, so a shift by 64 is a shift by zero. Arithmetic shifts interpret the
64-bit value in two's complement; signed division is not added.

## Branch contract

| Mnemonic | Immediate / register encoding | Comparison |
| --- | --- | --- |
| `jgt` | `25` / `2d` | Unsigned greater than |
| `jge` | `35` / `3d` | Unsigned greater than or equal |
| `jlt` | `a5` / `ad` | Unsigned less than |
| `jle` | `b5` / `bd` | Unsigned less than or equal |
| `jset` | `45` / `4d` | Any shared set bit |
| `jne` | `55` / `5d` | Not equal |
| `jsgt` | `65` / `6d` | Signed greater than |
| `jsge` | `75` / `7d` | Signed greater than or equal |
| `jslt` | `c5` / `cd` | Signed less than |
| `jsle` | `d5` / `dd` | Signed less than or equal |

Append `_imm` or `_reg`. Existing `jeq` and unconditional `ja` remain supported.
Branch offsets count instructions from the following instruction. Both taken and
untaken targets must be inside the program. Fuel bounds backward loops. Signed
branches interpret both operands in two's complement. No 32-bit ALU or JMP32
instructions are added. Canonical unused operands and the read-only r10 register
remain enforced throughout the whole program.

## Runnable consumer

`weighted-batch` processes up to 16 records. Each result is
`ceil(value * multiplier / divisor)`. It rejects a zero divisor, a product that
would exceed u64, or a total that would exceed u64. These are application-level
checks in the program; the interpreter's multiplication itself still wraps.

The input is little-endian u64 words: count at byte 0, total at byte 8, followed
by 32-byte records with value, multiplier, divisor and output. Zero records are
valid and commit a total of zero. Extra trailing bytes are preserved. Missing
record bytes fault on access; readonly input cannot be updated. Inputs and
outputs share the caller's buffer. This is local data processing, not a Solana
account ABI or transaction implementation.

```sh
cd engine
lake build
.lake/build/bin/lean-engine example weighted-batch batch.bin
.lake/build/bin/lean-engine pack-elf batch.bin 0 batch.elf
.lake/build/bin/lean-engine run-elf batch.elf examples/batch-input.json
.lake/build/bin/lean-engine run-elf batch.elf examples/batch-failure-input.json
```

The successful input computes 120×3/10 = 36, ceil(75×2/8) = 19 and
ceil(8×5/3) = 14, committing total 69. The second input has a zero divisor in its
last record. It returns code 1, preserves all original bytes and exposes the
earlier staged results 36 and 19 only as diagnostics. The CLI exits 1 on that
intentional failure. Output files must use fresh names.

The typed program is `Engine.Examples.weightedBatch`; an equivalent assembler
JSON is in `engine/examples/weighted-batch.json`. Both use the same decoder,
validator and interpreter. Neither is a Lean-to-sBPF compiler.

## Qualification

Run `python3 scripts/check_engine.py --output evidence/my-integer-run` from the
repository root. Independent byte encodings cover boundary values, deterministic
random operands, register aliasing, negative immediates, shift masking, signed
branches, division faults, rollback and fuel limits. Every new assembler mnemonic
is compared with independent bytes. New families also execute through raw and
data-bearing ELF paths. Consumer tests use an independent mathematical oracle
for successful output and exact rollback bytes on rejection.

The test-only reference remains pinned `solana-sbpf 0.23.0`. A clean standalone
package executes the batch without Lean, Python or Rust commands on PATH. Source
and harness hashes bind each report to its tested implementation. Finite tests
and the existing three commit-policy proofs do not establish full interpreter
equivalence, compiler correctness or memory safety of generated native code.
