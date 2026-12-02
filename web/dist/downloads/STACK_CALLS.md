# Fixed stack and internal calls

This milestone extends the owned `engine/` Lean implementation to 15 sBPF v3
opcodes. It runs raw text sections; it does not load ELF files or dispatch syscalls.
The compatibility reference is the **interpreter** in `solana-sbpf 0.23.0` with
4,096-byte frames and maximum call depth 64. No reference VM is invoked by the
Lean package.

## Memory and registers

| Item | Behavior |
| --- | --- |
| Stack | 262,144 bytes at `0x200000000`, zeroed per execution |
| Initial r10 | `0x200001000`, the top of the entry frame |
| Internal call | Save return PC, r6–r9 and r10; advance r10 by 4,096 |
| Callee exit | Restore saved registers and PC; preserve current r0–r5 |
| Entry exit | Return r0 as the program result |
| Depth | Entry plus at most 63 active callees; next push faults |
| Input permission | Controls only the input region; stack remains writable |

V3 frames are contiguous, without V0-style gaps. The bounds check covers the
entire stack region, not the current frame: a program may explicitly pass a
pointer into a caller's frame or access another part of the region. Returned
frames retain their bytes for reuse during the same execution. Neither behavior
is a memory-isolation guarantee. A new execution starts with zeroed stack bytes.

Eight-byte loads and stores may be unaligned. All eight bytes must fit in one
mapped region. An invalid store changes neither input nor stack bytes. Effective
addresses use u64 wrapping; bounds checks use the resulting address and natural
number arithmetic. The raw text address is not mapped for data reads.

## Call encodings and failures

`call_imm` is opcode `0x85`, src=1, dst=0, offset=0. Its signed i32 immediate
selects `pc + 1 + imm`. Every direct target, even in unreachable code, must be an
instruction inside the validated program. Src=0 syscalls and other selectors
are rejected before execution.

`callx` is opcode `0x8d`, dst=r0–r9, with other fields zero. It reads the register
before modifying call state. The target PC is `(address - 0x100000000) / 8`, using
u64 subtraction and unsigned division. This reproduces the pinned interpreter's
discarding of the low three address bits; it does not impose a new alignment
restriction. An out-of-text register target raises `call_outside_text_segment`.
R10 as the callx register is rejected by the profile validator.

Calls save the caller and check depth before advancing r10 and checking a
register target. A refused push retains a saved-caller count of 64 but does not
advance r10. A bad target below that limit leaves the new frame in diagnostic
state. Both faults terminate execution immediately. If fuel has already run out,
the instruction is not executed and `instruction_budget_exhausted` takes priority.

The input commit policy is unchanged: only a final entry return of zero commits
staged input bytes. A nonzero return or fault preserves the original input. The
stack snapshot and staged input remain inspectable after failure; stack memory
is never committed as persistent state. A nonzero *callee* return is an ordinary
function result until entry decides what to return.

## Reproduce and inspect

```sh
cd engine
lake build
.lake/build/bin/engine-tests
.lake/build/bin/lean-engine example nested-counter nested-counter.bin
.lake/build/bin/lean-engine run nested-counter.bin examples/counter-input.json
```

Use a new output filename on subsequent runs. Entry calls `checkedAdd`, which
calls `add`. All three use their own `r10 - 8` slot; r6 is deliberately changed
in the callees. The result commits the first u64 from 40 to 42. Expected nonzero
stack words have byte offsets 4,088 (40), 8,184 (40), and 12,280 (999). The final
saved-caller count is zero; pre-instruction traces reach depth two.

From the repository root:

```sh
python3 scripts/check_engine.py --output evidence/stack-calls
```

The qualification retains all 270 previous example/profile comparisons and
adds 154 independently encoded stack/call vectors plus five nested-counter
cases, for 429 comparisons. It also runs 43 CLI rejection controls, library
assertions, the existing three commit-policy proof audits and a clean standalone
build. The isolated native demo runs with no language tools on PATH.

Both input snapshots, exact outcome/fault, sparse stack contents, call depth and
the retained pre-instruction PC/register trace must match the pinned interpreter.
Successful and nonzero returns also compare final registers and step counts.
Fault step counts are recorded without claiming general compute-unit equivalence.
The independently encoded vectors cover region edges, unaligned accesses, frame
reuse, pointers into caller frames, scratch/saved registers, direct/indirect and
mixed calls, recursion, exact fuel, depth-vs-target priority, and rollback after
callee writes. Strict validator rejection controls are intentionally separate
from reference execution; the profile accepts fewer encodings than the full VM.

These are finite compatibility checks, not a proof of interpreter equivalence.
The three existing proofs concern input commit policy only. ELF, heap, syscalls,
account processing, CPI and source compilation remain separate milestones.

Pinned source references: [interpreter](https://docs.rs/crate/solana-sbpf/0.23.0/source/src/interpreter.rs),
[version rules](https://docs.rs/crate/solana-sbpf/0.23.0/source/src/program.rs),
[verifier](https://docs.rs/crate/solana-sbpf/0.23.0/source/src/verifier.rs),
[VM configuration](https://docs.rs/crate/solana-sbpf/0.23.0/source/src/vm.rs).
