# Independent Lean execution system

## Product direction

Build an independently implemented system in Lean that developers can embed and
build applications on. The first developer workflow is local, deterministic
program execution with inspectable state changes and precise failures. The
existing conformance toolkit supports its development and release qualification.

The implementation is staged, but the target is a working system: compilation,
execution, state processing, developer interfaces and their correctness
properties. A proof-only model or a wrapper around an external engine does not
meet that target. The eventual product name and broader network role are not
decided by this initial implementation.

## First executable component

`engine/` contains our original Lean bytecode decoder, operand validator,
interpreter, bounded input-memory access, instruction budget, execution trace,
sandbox commit policy and CLI. Its library does not import LeanClient, lean-svm,
LiteSVM, Agave, Python or Rust. It does not spawn an external engine.

The current profile supports 58 sBPF v3 opcodes in raw bytecode and a bounded
ELF V3 profile. The owned loader validates one execute-only segment and its
aligned entrypoint, with an optional bounded read-only data segment; sections and relocations are rejected. A small
assembler produces those bytes in Lean. The owned runtime maps a zeroed 256 KiB
stack, supports direct and register-based internal calls, restores saved
registers on return and enforces a 64-frame limit including entry. Counter,
bounded value-transfer and a three-function nested counter use the same library
and interpreter. These examples demonstrate local composition, not third-party
adoption or production token handling.

The assembler is not a Lean-to-sBPF compiler. This component does not load arbitrary Solana ELF files,
implement a Solana account ABI, execute CPI or syscalls, verify signatures, replay
blocks, serve RPC, participate in consensus or send transactions. Unimplemented
instructions are rejected before execution, including in unreachable code.

Builds currently use official Lean 4.36.0 and its native C backend/runtime. Host
file I/O and the operating system remain dependencies. This is not a self-hosted
compiler or a zero-dependency native binary. Dependency ownership must be
described per component rather than inferred from a repository language chart.

## Component ownership and order

| Stage | Owned implementation | Completion evidence |
| --- | --- | --- |
| Execution seed | Bytecode decoding, validation, interpreter, faults and memory in Lean | Two runnable examples, malformed-input controls, bounded reference comparisons and independent package build |
| Program loading and VM coverage | ELF loader, relocations, instruction families, stack/heap, functions and syscall boundaries in Lean | Pinned compatibility vectors, independently generated programs and explicit unsupported-feature rejection |
| Transaction execution | Account store, privileges, instruction context, CPI, atomic state updates and deterministic scheduling in Lean | Multiple programs per transaction, failure injection and comparison against pinned execution fixtures |
| Compilation | Our own intermediate representation, lowering, code generation and connection to Lean source | Source-to-bytecode examples executed by our engine, with explicit translation-correctness obligations |
| Developer product | Stable embeddable library, versioned interfaces, CLI and state/trace inspection | Separate applications consume the same core without custom engine patches |
| Network integration | Required protocol codecs, verification, state synchronization and network services in Lean | Bounded protocol vectors before live observation; resource and correctness tests before broader operation |

Stack, internal calls and [bounded ELF loading](ELF_LOADER.md) complete parts of
the second stage. Read-only program-data mapping and all four register load/store widths are supported. Relocation, heap, additional instruction
families and syscall boundaries remain unimplemented. The 64-bit integer and branch
extension supports a bounded [weighted-record consumer](INTEGER_EXECUTION.md). Arbitrary Solana programs
cannot yet be executed by this engine.

These are architecture stages, not claims that the corresponding features
already exist. Compiler and VM work can be developed together once their common
instruction and calling conventions are specified. Full validator operation is
a separate scope decision; a first bytecode interpreter does not establish it.

## Independence and validation

The shipped execution path must execute owned capabilities itself. External
implementations are test references, not hidden fallbacks. If an operation is
unsupported, return an explicit failure instead of routing it through another VM.

The test-only `runner-v3/engine-reference` uses the pinned `solana-sbpf 0.23.0`
interpreter. Its presence in the toolkit does not become a dependency of the
`engine/` Lake package. The old CPI comparison workflow still uses upstream
lean-svm and LiteSVM, with its own stated scope.

Track four distinct kinds of evidence: executable behavior, finite cross-runtime
agreement, kernel-checked properties of the implemented definitions, and any
future compiler/VM refinement proof. Never promote one into another. The current
three engine proofs concern the sandbox commit policy only.

## Toolkit closeout boundary

The bounded CPI adapter now distinguishes runtime privilege faults from program
return codes at the invocation boundary. Qualification includes early caller
errors, callee errors, exact raw faults and byte-for-byte rollback. Historical
reports remain dated evidence; they are not rewritten to erase previous gaps.

Existing reproduction, comparison and upgrade commands remain available. PDA
signing, nested CPI and historical mainnet replay are not automatic extensions of
this closeout. New effort goes into the independent system, while concrete
toolkit regressions continue to be fixed.

## Owned source compilation milestone (4 December 2026)

The bounded compiler stage now has an executable path: typed source constructed in
Lean, owned instruction selection/stack allocation/branch fixups, canonical ELF,
and owned engine execution. A separate weighted-record application depends on the
public compiler package. See [compiler scope](../compiler/README.md). Arbitrary Lean
compilation, transaction/account processing and network interfaces remain future
stages. This does not change the reference-only role of external VMs.
