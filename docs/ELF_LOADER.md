# Bounded ELF loading in Lean

The owned engine now loads, validates and executes a small, explicit ELF profile.
`Engine.Elf` is implemented in Lean. It neither invokes another loader nor falls
back to LeanClient, lean-svm, LiteSVM or Agave. Unsupported files return an error
before execution. This is a local execution capability, not a complete Solana
program loader, compiler, transaction runtime or network client.

## Run an ELF

From the `engine/` directory, with Lean 4.36.0 and a C toolchain:

```sh
lake build
.lake/build/bin/lean-engine example nested-counter nested-counter.bin
.lake/build/bin/lean-engine pack-elf nested-counter.bin 0 nested-counter.elf
.lake/build/bin/lean-engine inspect-elf nested-counter.elf
.lake/build/bin/lean-engine run-elf nested-counter.elf examples/counter-input.json
```

Use new output filenames. The packer creates files exclusively and refuses to
replace an existing file or symlink target. Its integer argument is an instruction
index, not a byte address. It packages assembled bytecode; it does not compile Lean
source, resolve symbols or perform relocations. An independently produced ELF
matching the profile can be supplied directly to `inspect-elf` or `run-elf`.

The nested counter loads an ELF containing three functions, executes 20 instructions,
and commits the input buffer's first u64 from 40 to 42. Both internal call forms,
stack restoration, faults and rollback use the same owned runtime as raw bytecode.
The `run` command remains the raw-bytecode interface with entry PC zero.

`run-elf` uses the existing `lean-engine/input-v1` request and
`lean-engine/execution-v1` response. Exit codes are 0 for committed success,
1 for program error or runtime fault, and 2 for invalid input or I/O failure.
Malformed ELF produces a diagnostic on stderr and no execution JSON.
`inspect-elf` also validates every instruction; it does not execute the program.

## Accepted profile: `lean-engine/elf-v3-text-v1`

| Field | Required value |
| --- | --- |
| ELF identification | ELF64, little endian, version 1, System V OSABI, zero ABI version and padding |
| File type / machine / version | ET_DYN (3), EM_BPF (247), EV_CURRENT (1) |
| `e_flags` | 3, selecting sBPF V3 |
| ELF / program-header sizes | 64 / 56 bytes |
| Program-header table | Offset 64, exactly one entry |
| Section table | Offset, entry size, count and string-table index all zero |
| Segment | PT_LOAD (1), PF_X (1), alignment 8 |
| Text file offset | 120, immediately after both headers |
| Virtual and physical text address | `0x100000000` |
| Text size | 8–32,768 bytes, divisible by eight; file size equals memory size |
| File extent | Exactly 120 + text size; at most 32,888 bytes |
| Entry address | An eight-byte-aligned instruction inside the text segment |
| Instructions | The engine's existing 21-opcode V3 subset, validated even if unreachable |

Entry PC is `(entry_address - 0x100000000) / 8`. Starting at a nonzero PC does
not execute the prefix. Direct calls remain relative to their own instruction;
register calls still use the fixed text address. Calls may target validated
instructions before or after the entrypoint.

The profile follows the segment layout of the pinned `solana-sbpf 0.23.0` strict
V3 loader, with additional explicit restrictions. That loader accepts cases
outside this profile. Compatibility is asserted only for accepted, tested files,
not for identical rejection rules across the two loaders.

The text-only profile has no data segment. The optional
[`elf-v3-rodata-v1` profile](PROGRAM_MEMORY.md) adds read-only constants.
Neither profile supports writable ELF data, BSS/zero-fill, heap, section
metadata, symbol table, dynamic linking, relocation processing or syscall support.
Any section table, undeclared segment or trailing payload is rejected.
Section names are therefore not required or interpreted. Ordinary compiler output
is not automatically compatible. Extra instruction families and a declared syscall ABI remain separate milestones.

## Library interface and trust boundary

Import `Engine.Elf` and use:

- `Engine.Elf.load bytes`: validated text, read-only data and entry PC.
- `Engine.Elf.pack text entryPc`: deterministic ELF bytes for validated bytecode.
- `Engine.Elf.describe image`: versioned metadata JSON for a loaded image.
- `Engine.Elf.execute bytes memory writable fuel traceLimit`: validate and execute.
- `Engine.commit before result`: apply the sandbox's existing commit policy.

`Engine.execute` also accepts an optional entry PC and read-only data, defaulting to zero and empty.
It rejects an entry beyond the decoded program. Both ELF library loading and CLI
reading enforce size bounds. The CLI reads at most one byte beyond its limit;
it does not rely solely on filesystem metadata. Fixed header reads occur only
after the complete 120-byte header region is present. Offset and extent checks
use arbitrary-precision natural numbers, avoiding u64 arithmetic wraparound.

The JSON parser, Lean compiler and native C runtime, filesystem and host OS remain
trust boundaries. The existing three kernel-checked properties cover sandbox
commit behavior only. There is no loader-safety or interpreter-equivalence proof.

## Reproduce qualification

From the repository root:

```sh
python3 scripts/check_engine.py --output evidence/my-elf-run
```

Python and Rust are test tooling only. The command preserves the 429 raw-bytecode
comparisons and 43 CLI rejection controls, then embeds those programs in ELF and
adds nonzero-entry and maximum-size cases. The reference path uses
`solana-sbpf 0.23.0`'s `Executable::load`, not text extraction by our encoder.
Loader metadata, return values, faults, staged and committed bytes, stack snapshots,
call depth and pre-instruction register/PC traces are compared. Normal returns
also compare final registers and instruction counts. Fault instruction counts
are recorded without claiming compute-unit equivalence.

Independent fixtures exercise every truncated prefix of a representative ELF,
invalid identification and header fields, huge offsets, unsupported segments,
trailing data, entry bounds, text bounds and invalid instructions. Each must fail
both inspection and execution. Packer overwrite and invalid-entry controls run
separately. A copied standalone engine package builds and executes both formats
without Python, Rust or other commands available at runtime.

The generated `report.json` binds the results to engine and test-source SHA-256
hashes. `elf/report.json` and `elf/rejections.json` retain the ELF case inventory.
These are finite test results, not a proof about all files or production readiness.
