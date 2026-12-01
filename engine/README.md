# Lean execution engine

An original Lean implementation of a small, explicit sBPF v3 instruction profile.
The package provides a decoder, validator, assembler, interpreter, input-memory
region, instruction budget, bounded traces and a sandbox commit policy.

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
.lake/build/bin/lean-engine assemble examples/return-seven.json seven.bin
.lake/build/bin/lean-engine run seven.bin examples/counter-input.json
```

Output files are created exclusively; use new filenames on repeat runs. Counter
changes the first little-endian u64 from 40 to 42. Transfer changes two u64 values
from 40/10 to 35/15 with an amount of 5. These are fields in a local byte buffer,
not SOL balances, token accounts or signed transactions. Overflow or insufficient
value returns code 1 and preserves the original buffer. The final example returns
7 and the CLI exits 1 deliberately.

An application written in Lean can import `Engine.Runtime` and call
`Engine.execute` with bytecode, memory, writable permission, fuel and a trace
limit, then `Engine.commit` to apply the sandbox policy. `Engine.assemble`
accepts an array of typed instructions. Neither function invokes an external VM.

## Supported profile

| Instructions | Encoding |
| --- | --- |
| `mov64_imm`, `mov64_reg` | `b7`, `bf` |
| `add64_imm`, `add64_reg` | `07`, `0f` |
| `sub64_imm`, `sub64_reg` | `17`, `1f` |
| `ldxdw`, `stxdw` | `79`, `7b` |
| `ja`, `jeq_imm`, `jeq_reg`, `jlt_reg` | `05`, `15`, `1d`, `ad` |
| `exit` | `95` |

Each instruction is eight bytes: opcode, register nibbles, signed i16 relative
offset, signed i32 immediate, little endian. Arithmetic and effective addresses
wrap at 64 bits; immediates sign-extend. Comparison is unsigned. All instructions,
including unreachable ones, are validated before execution. Branch destinations
must be in the program, unused fields must be zero, writes to r10 are rejected,
and the final instruction must be exit. This deliberately strict validator is
not the complete sBPF verifier.

Programs contain 1–4,096 instructions. One input buffer of at most 65,536 bytes
is mapped at `0x400000000`, initially in r1. All other general registers start at
zero; r10 has `0x200001000` but no stack region is mapped. Loads/stores access
eight bytes, may be unaligned, and must stay inside that buffer. The entire buffer
has one writable flag. Fuel is 1–100,000 steps; traces retain at most 256 entries.
There is no ELF loader, stack/heap, function call, syscall, account ABI, CPI,
signature verification, transaction scheduling, RPC or network connection.

## JSON and outcomes

`assemble` reads `lean-engine/program-v1` as shown in `examples/return-seven.json`.
Every instruction requires `op`, `dst`, `src`, `offset` and `imm`. `run` reads
`lean-engine/input-v1`: a byte array `memory`, boolean `writable`, integer `fuel`
and integer `trace_limit`. Unknown or missing fields and out-of-range values
are rejected. JSON files are limited to 1 MiB; bytecode to 32 KiB.

The execution result includes `return_code`, `fault`, `steps`, `pc`, registers,
committed `memory`, `staged_memory`, and pre-instruction trace entries. Staged
memory preserves diagnostic partial writes even after failure. A return of zero
commits; a nonzero return or fault retains the original committed memory. The
trace is diagnostic, with `trace_truncated` indicating an incomplete trace.

Exit codes are 0 for committed success, 1 for a program error or execution fault,
and 2 for invalid input/build/file operations. Invalid input emits a diagnostic
on stderr and no execution JSON. Fault labels distinguish read access, write
access, instruction budget and invalid program counter.

## Evidence boundaries

`Engine.Audit` checks three proofs about the implemented commit policy: fault
rollback, nonzero-return rollback and successful commit. They do not establish
interpreter equivalence, memory safety of generated native code or compiler
correctness. The JSON parser, Lean native compiler and OS remain trust boundaries.

From the repository root, `python3 scripts/check_engine.py --output evidence/my-engine`
runs library tests, CLI rejection controls, a clean package build and 270 finite
comparisons against pinned `solana-sbpf 0.23.0`. Python and Rust are required only
for that optional qualification. Both staged and committed bytes, exact faults
and return values must agree. Normal returns also require matching registers and
step counts. Fault step counts are recorded, not asserted as compute equivalence.
These results cover the declared vectors, not every possible program.
