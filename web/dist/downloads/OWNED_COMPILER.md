# Owned bounded Lean compiler

`LeanCompiler` compiles an explicit typed language constructed in Lean into sBPF V3
bytecode and a canonical text ELF for our own engine. The implementation lives in
`Language.lean` and `Codegen.lean`; `Source.lean` independently interprets the source
language for differential tests. No LeanClient compiler or external VM is invoked.

This is a first source-to-execution path, not a compiler for arbitrary Lean
functions. Lean elaborates the embedded program into its typed syntax tree. Our
compiler selects instructions, allocates stack slots, resolves branches, emits
bytecode and packages the ELF. The engine performs execution and commit/rollback.

```lean
import LeanCompiler
open LeanCompiler

def program : Stmt 1 := block [
  .assign 0 (.load64 (.const 0)),
  .store64 (.const 8) (.binary .add (.var 0) (.const 2)),
  .ret (.const 0)]

-- compile program : Except String Compiled
-- Compiled contains bytecode, elf, instructions and stackBytes.
```

Locals use `Fin n` indices, start at zero, and hold unsigned 64-bit words. Word
addition, subtraction and multiplication wrap modulo 2^64. Division and remainder
are unsigned; division by zero faults. Bitwise OR/AND/XOR and left/logical-right/
arithmetic-right shifts are supported. Shift counts are masked to six bits.
Conditions provide equality, unsigned/signed ordering and bit intersection.

`load64` and `store64` use little-endian, possibly unaligned byte offsets into the
input buffer. They cannot address stack or program data. The compiler checks the
maximum offset before adding the VM input base, preventing wrapping pointers from
reaching another region. The engine checks the actual input extent and writability.
Expression evaluation is left to right, including store offset before store value;
a fault evaluating the value precedes validation of the final store address.

`seq`, `ite`, `assign`, `repeat`, `skip` and `ret` are the statement forms. A repeat
count is a compile-time Nat from 0 through 16. Nested repeats are allowed, but runtime
fuel still bounds execution. Return exits the whole program, including nested loops.
Falling through returns zero. Only a zero return commits staged input writes.

Compiler limits: 64 locals, source depth 64 (root depth zero), 2,048 visited syntax
nodes, 4,096 emitted instructions and one 4 KiB scratch frame. Unsupported syntax
bounds fail even in unreachable branches. Locals and expression/loop temporaries
have disjoint stack slots; r1 remains the input base and r10 the frame pointer.
Input is at most 65,536 bytes. Target fuel is 1..100,000 instructions. Source
interpretation uses a separate 1..100,000-node budget, so costs are not comparable.

## Build and verify

Use official Lean 4.36.0 and its bundled Lake/C toolchain. The only Lake dependency
is the sibling owned `engine/` package; there are no fetched third-party packages.

```sh
cd compiler
lake build
.lake/build/bin/compiler-tests
```

From the repository root, `python3 scripts/check_owned_compiler.py --output
 evidence/owned-compiler` also checks the separate application, CLI rejection cases,
fresh package builds, reproducible ELF bytes and native execution with no toolchain
on PATH. Python orchestrates this qualification; the compiler, source evaluator,
engine and application are implemented in Lean. The official Lean bootstrap and C
runtime remain host dependencies.

The finite suite covers boundary/random words, all operations and branch conditions,
nested spills and loops, zero-initialized locals, invalid/wrapping addresses,
readonly input, source limits and rollback after a staged write. This is not a
compiler-equivalence theorem or full Solana compatibility claim. General Lean
elaboration, closures, recursion, arbitrary functions, linking, relocations, syscalls,
Solana account ABI and transactions are not implemented by this compiler.

See [`apps/weighted-records`](https://github.com/TheTradoor/LeanToolkit/tree/main/apps/weighted-records) for a separate
consumer that uses the public language without registers or assembler offsets.
