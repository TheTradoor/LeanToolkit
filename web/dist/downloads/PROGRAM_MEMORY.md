# Program data and memory widths

The owned Lean engine supports 21 instructions, including register-based loads
and stores of 8, 16, 32 and 64 bits. It accepts a second bounded ELF profile,
`lean-engine/elf-v3-rodata-v1`, with immutable program constants.

## Memory contract

| Region | Address | Limit | Permission |
| --- | --- | --- | --- |
| ELF program constants | `0` | 65,536 bytes | Read only |
| Program text | `0x100000000` | 32,768 bytes | Execute only |
| Fresh stack | `0x200000000` | 262,144 bytes | Read/write |
| Caller input | `0x400000000` | 65,536 bytes | Read, optionally write |

Text is not exposed as readable memory. The optional program-data region is
absent for raw executions and text-only ELF files. The ELF data region is not a
heap or mutable global storage. Results belong in the input buffer; stack changes
are diagnostics and are discarded after execution.

Effective addresses use wrapping u64 addition, as in the pinned V3 interpreter.
Bounds calculations use unbounded natural numbers. Every access must fit entirely
within one mapped region. Unaligned accesses are supported. Loads zero-extend;
stores truncate to the low 8, 16, 32 or 64 bits. Multi-byte values are little endian.
A failed write changes no bytes. A later fault or nonzero return rolls back all
staged input writes under the existing sandbox commit policy.

| Load | Store from register | Width |
| --- | --- | --- |
| `ldxb` (`71`) | `stxb` (`73`) | 1 byte |
| `ldxh` (`69`) | `stxh` (`6b`) | 2 bytes |
| `ldxw` (`61`) | `stxw` (`63`) | 4 bytes |
| `ldxdw` (`79`) | `stxdw` (`7b`) | 8 bytes |

Store-immediate instructions are outside this profile. All instructions, including
unreachable ones, must have canonical operands; loads cannot write r10.

## ELF data profile

The original text-only profile remains supported. The data profile has exactly
two 56-byte program headers after the 64-byte ELF header. Its first PT_LOAD has
PF_R=4, virtual/physical address zero, file offset 176 and alignment 8. Its data
size is 8..65,536 bytes and a multiple of eight. The second PT_LOAD has PF_X=1,
virtual/physical address `0x100000000`, alignment 8 and file offset
`176 + data_size`. Text is 8..32,768 bytes and a multiple of eight.

File and memory sizes match for each segment. The file ends exactly after text,
with no padding, section table, relocations, symbols, writable segment or zero-fill.
The ELF identification, machine, version and entry constraints match the existing
text profile. Maximum total file size is 98,480 bytes. The loader validates bounds,
validates the text and compares every header byte to a canonical encoding before
accepting an image. This is stricter than the pinned reference loader.

## Use the native tools

From `engine/`, after `lake build`:

```sh
.lake/build/bin/lean-engine assemble examples/mixed-width-sum.json sum.bin
.lake/build/bin/lean-engine pack-elf-data sum.bin constants.bin 0 sum.elf
.lake/build/bin/lean-engine inspect-elf sum.elf
.lake/build/bin/lean-engine run-elf sum.elf examples/sum-input.json
```

`constants.bin` contains exactly these eight bytes: `28 00 00 00 02 00 03 00`.
The example reads 40 as u32, 2 as u16 and 3 as u8, then writes 45 as u64 to input.
The website provides the ready-to-run ELF and input JSON. Output files must be
new; packers refuse replacement, including symlink targets.

Library users can call `Engine.Elf.packData text rodata entryPc` and
`Engine.Elf.execute`. `Engine.Elf.load` returns text, entry PC and read-only data.
`Engine.execute` accepts optional `entryPc` and `rodata` arguments, with empty
program data by default. Runtime program data is capped at 65,536 bytes.

## Evidence and limits

`python3 scripts/check_engine.py --output evidence/my-memory-run` runs the
existing regression cases, width/boundary/permission/rollback comparisons, ELF
data execution comparisons and malformed-data-file rejections. Independent Python
fixtures encode the ELF bytes; the Rust reference uses the pinned official
`solana-sbpf 0.23.0` loader and interpreter. Python and Rust are test tools, not
runtime dependencies. The report binds the tested sources to SHA-256 hashes.

This does not add heap allocation, writable ELF globals, syscalls, accounts,
transactions, CPI, a source compiler or arbitrary Solana-program compatibility.
Finite comparisons and the existing three commit-policy proofs do not establish
loader safety or full interpreter equivalence.
