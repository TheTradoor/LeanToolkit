# Independent SHA-256 comparisons

This fixture calls upstream `sha256`, which executes the Lean implementation in
the native evaluator and the runtime `sol_sha256` syscall in compiled sBPF.
Python `hashlib.sha256` supplies all expected digest bytes. Three hard-coded
known-answer digests check that reference before fixture generation.

```bash
python3 scripts/sha256_fixtures.py --check
python3 scripts/check_sha256.py --output evidence/my-sha256
```

The command pins `dd409de0246dbf6ca132a1c615575f659d00e64c`, runs 154 fixtures,
then reruns identical instruction bytes with one deliberately incorrect expected
digest. It requires exactly that case to fail. Positive and negative runs must
have identical source, native adapter, compiled ELF, input bytes, and toolchain.

The 154 cases cover three known vectors; lengths 0 through 129 at selected
padding/block boundaries; 0, 1, 2 and 3 slice descriptors; empty slices; splits;
reordered, overlapping and repeated slices; ignored bytes; 64 deterministic
samples; and entrypoint-level validation. Every digest byte is compared and the
bytes before and after the output must stay unchanged.

Instruction layout: a one-byte count, three `(offset:u8, length:u8)` pairs,
then up to 129 payload bytes. Active offsets refer to the payload. The entrypoint
validates each range, constructs aligned descriptors on the stack, and writes
the digest to state bytes `[4, 36)`. Unused descriptors are ignored. State has
at least 40 bytes; one fixture exercises the full 64-byte adapter limit.

This suite does not execute malformed raw pointers, the runtime's 20,000-slice
limit, inaccessible memory, or wrapped addresses. Invalid descriptor ranges in
these fixtures are rejected by the entrypoint before calling the syscall. These
results do not establish a general access-fault model or cryptographic security.

The suite is separate from the historical 771-case corpus and existing 230
external fixtures. Earlier reports and their unsupported-surface declarations
remain unchanged.
