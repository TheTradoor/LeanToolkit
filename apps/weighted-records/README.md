# Weighted records application

A separate Lake package built on the public `LeanCompiler` language. `Records.lean`
contains the entire application: no raw instructions, register names, branch offsets
or changes to the engine. Its sibling path dependency can be replaced with a pinned
repository dependency when distributing the package separately.

```sh
cd apps/weighted-records
lake build
.lake/build/bin/records-tests
.lake/build/bin/weighted-records compile records.elf
.lake/build/bin/weighted-records run ../../web/dist/downloads/compiled-records-success-input.json
```

`compile` writes an ELF exclusively and refuses to overwrite an existing file.
`run` compiles the same program and executes its bytecode through the owned Lean
engine, returning the existing `lean-engine/execution-v1` JSON protocol. Exit codes
are 0 for a committed run, 1 for a program error or runtime fault, and 2 for invalid
arguments/input or I/O failures. JSON reads are bounded to 1 MiB and require UTF-8.

Input memory starts with u64 count and total, followed by up to 16 records. Each
record has value, multiplier, divisor and output, all little-endian u64. The result
is `ceil(value * multiplier / divisor)`. Zero divisor, product overflow and total
overflow return 1. Missing memory, readonly writes and exhausted fuel fault.
The engine rolls back every input byte on any nonzero return or fault, while the
staged memory remains available for diagnosis. Extra trailing bytes are preserved.

The documented sample is `(120,3,10), (75,2,8), (8,5,3)`: outputs 36, 19, 14 and
total 69. A zero divisor in the final record rolls back earlier outputs. These are
sandbox data, not on-chain balances or Solana transactions.

The source compiles to 222 instructions with 96 bytes of stack slots. The successful
sample executes 676 instructions. The original manually assembled example has 33
instructions; this compiler prioritizes inspectable semantics over optimization.

Tests compare a mathematical Nat oracle with source interpretation, compiled raw
execution, compiled ELF execution and the prior manually assembled example. They
cover empty/full/oversized batches, every truncation of the sample, permissions,
overflow, division by zero, deterministic generated records and fuel boundaries.
No equivalence proof or outside developer adoption is claimed.
