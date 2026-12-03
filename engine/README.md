# Lean execution engine

An original Lean implementation of a small, explicit sBPF v3 instruction profile.
The package provides a decoder, validator, assembler, interpreter, input-memory
region, fixed stack, internal function calls, bounded ELF loading, instruction budget, bounded traces
and a sandbox commit policy.

This is the first executable component of our independent system. It is not a
full SVM, Solana client, source compiler or production token implementation.
See [the architecture](../docs/INDEPENDENT_SYSTEM.md) for the implementation order.

## Run

Use Linux x86-64, Lean 4.36.0 and a C toolchain. No third-party Lake package,
Python, Rust, upstream lean-svm or LeanClient is needed to build this directory.
Official Lean and its C backend/runtime are bootstrap dependencies.

```sh
cd engine
lake build
.lake/build/bin/engine-tests
.lake/build/bin/lean-engine example counter counter.bin
.lake/build/bin/lean-engine run counter.bin examples/counter-input.json
.lake/build/bin/lean-engine example transfer transfer.bin
.lake/build/bin/lean-engine run transfer.bin examples/transfer-input.json
.lake/build/bin/lean-engine example nested-counter nested-counter.bin
.lake/build/bin/lean-engine run nested-counter.bin examples/counter-input.json
.lake/build/bin/lean-engine assemble examples/return-seven.json seven.bin
.lake/build/bin/lean-engine run seven.bin examples/counter-input.json
```

Output files are created exclusively; use new filenames on repeat runs. Counter
changes the first little-endian u64 from 40 to 42. Transfer changes two u64 values
from 40/10 to 35/15 with an amount of 5. These are fields in a local byte buffer,
not SOL balances, token accounts or signed transactions. Overflow or insufficient
value returns code 1 and preserves the original buffer. Nested counter uses three
functions and separate stack slots to perform the same checked 40 + 2 update.
Its callees overwrite r6 while the input pointer saved there by entry is restored
on return. The final example returns 7 and the CLI exits 1 deliberately.

An application written in Lean can import `Engine.Runtime` and call
`Engine.execute` with bytecode, memory, writable permission, fuel and a trace
limit and optional entry PC (default zero), then `Engine.commit` to apply the sandbox policy. `Engine.assemble`
accepts an array of typed instructions. Neither function invokes an external VM.

## Supported profile

| Instructions | Encoding |
| --- | --- |
| `mov64_imm`, `mov64_reg` | `b7`, `bf` |
| `add64_imm`, `add64_reg` | `07`, `0f` |
| `sub64_imm`, `sub64_reg` | `17`, `1f` |
| `ldxb`, `stxb` | `71`, `73` |
| `ldxh`, `stxh` | `69`, `6b` |
| `ldxw`, `stxw` | `61`, `63` |
| `ldxdw`, `stxdw` | `79`, `7b` |
| `ja`, `jeq_imm`, `jeq_reg`, `jlt_reg` | `05`, `15`, `1d`, `ad` |
| `call_imm` (internal, src=1), `callx` (register in dst) | `85`, `8d` |
| `exit` | `95` |

The 37 additional integer and branch encodings are listed in
[integer execution](../docs/INTEGER_EXECUTION.md), bringing this profile to 58 opcodes.

Each instruction is eight bytes: opcode, register nibbles, signed i16 relative
offset, signed i32 immediate, little endian. Arithmetic and effective addresses
wrap at 64 bits; immediates sign-extend. Unsigned and signed comparisons have distinct opcodes. All instructions,
including unreachable ones, are validated before execution. Branch destinations
must be in the program, unused fields must be zero, writes to r10 are rejected,
and the final instruction must be exit. Direct calls use a signed i32 instruction
displacement from the following instruction; their targets are validated too.
Syscall encodings are rejected. This deliberately strict validator is not the
complete sBPF verifier.

Programs contain 1–4,096 instructions. One input buffer of at most 65,536 bytes
is mapped at `0x400000000`, initially in r1. All other general registers start at
zero; r10 starts at `0x200001000`. A fresh zeroed 256 KiB stack is mapped at
`0x200000000`. Each call advances r10 by 4 KiB; exit in a callee restores r6–r9,
r10 and the return PC. The 64-frame limit includes entry, so 63 nested calls can
run. Stack frames are contiguous and share memory, including bytes from returned
frames. The whole region is addressable; there is no per-frame memory isolation.

Loads/stores access one, two, four or eight bytes, may be unaligned, and must fit inside one mapped
region. The input buffer has one writable flag; the stack is always writable.
`callx` reads r0–r9 using the destination nibble and decodes a virtual text address
relative to `0x100000000`. As in the pinned V3 interpreter, low three address bits
are discarded; other out-of-text targets fault. Fuel is 1–100,000 steps; traces
retain at most 256 entries. See [stack and call semantics](../docs/STACK_CALLS.md).

The [bounded ELF loader](../docs/ELF_LOADER.md) accepts one execute-only V3 segment,
with an aligned entrypoint and no sections or relocations. An optional read-only
data segment is supported by `lean-engine/elf-v3-rodata-v1`; see
[program memory](../docs/PROGRAM_MEMORY.md) and `pack-elf-data`. Use `pack-elf`,
`inspect-elf` and `run-elf`; the exact profile is `lean-engine/elf-v3-text-v1`.

There is no heap, syscall, account ABI, CPI,
signature verification, transaction scheduling, RPC or network connection.

## JSON and outcomes

`assemble` reads `lean-engine/program-v1` as shown in `examples/return-seven.json`.
Every instruction requires `op`, `dst`, `src`, `offset` and `imm`. `run` reads
`lean-engine/input-v1`: a byte array `memory`, boolean `writable`, integer `fuel`
and integer `trace_limit`. Unknown or missing fields and out-of-range values
are rejected. JSON files are limited to 1 MiB; bytecode to 32 KiB.

The execution result includes `return_code`, `fault`, `steps`, `pc`, registers,
committed `memory`, `staged_memory`, `call_depth`, `stack_words` and pre-instruction
trace entries (also carrying call depth). `stack_words` is a lossless sparse
snapshot: each entry has an aligned byte `offset` and u64 `value`; omitted words
are zero. Entries are sorted by offset. The 256 KiB stack is diagnostic memory,
not committed state, and is zeroed again for the next execution. Staged
memory preserves diagnostic partial writes even after failure. A return of zero
commits; a nonzero return or fault retains the original committed memory. The
trace is diagnostic, with `trace_truncated` indicating an incomplete trace.

Exit codes are 0 for committed success, 1 for a program error or execution fault,
and 2 for invalid input/build/file operations. Invalid input emits a diagnostic
on stderr and no execution JSON. Fault labels distinguish read access, write
access, instruction budget, invalid program counter, call depth, call targets and division by zero.
`call_depth` counts saved callers, with entry at zero. On a refused 64th push it
is 64, preserving the pinned interpreter's diagnostic fault ordering.

## Evidence boundaries

`Engine.Audit` checks three proofs about the implemented commit policy: fault
rollback, nonzero-return rollback and successful commit. They do not establish
interpreter equivalence, memory safety of generated native code or compiler
correctness. The JSON parser, Lean native compiler and OS remain trust boundaries.

From the repository root, `python3 scripts/check_engine.py --output evidence/my-engine`
runs library tests, CLI rejection controls, a clean package build and finite
integer, memory, stack and function-call comparisons against pinned `solana-sbpf 0.23.0`. Python and Rust are required only
for that optional qualification. Both staged and committed bytes, exact faults
and return values must agree. Stack snapshots, call depth and bounded
pre-instruction register/PC traces must also agree. Normal returns require
matching final registers and step counts. Fault step counts are recorded, not
asserted as compute equivalence.
These results cover the declared vectors, not every possible program.

The same qualification also tests ELF execution through the reference ELF loader,
nonzero entrypoints, malformed files and exclusive packer output. See the
[ELF guide](../docs/ELF_LOADER.md) for commands and rejection boundaries.

## Weighted records

`example weighted-batch batch.bin` produces a bounded consumer using the same
library as counter and transfer. Run it with `examples/batch-input.json` to
commit outputs 36, 19 and 14 and total 69. `examples/batch-failure-input.json`
fails in the last record and rolls back earlier writes. Read the
[integer guide](../docs/INTEGER_EXECUTION.md) for the input layout and exact rules.
