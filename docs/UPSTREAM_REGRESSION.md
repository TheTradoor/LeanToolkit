> Update: upstream `1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08` resolves all six
> arithmetic cases without the local compiler proposal. See
> [the validated update](UPSTREAM_1A7B89D.md). This document preserves the
> historical reproducer and root-cause evidence.

# Wide multiply/divide execution regressions at 3362ad7

The same 771-case corpus was compiled and executed at two pinned upstream
revisions using the same Lean, Rust, LiteSVM, fixture-entrypoint and oracle
sources. The memcmp model correction was applied in both corrected runs.

At `29a39bbc88291bf2954b85514329bfade264b77f`, all 771 corrected cases pass.
At `3362ad7e9ee77a16002aa3b4e32886e3081de2e4`, six wide multiply/divide cases
produce a runtime value that disagrees with both native Lean evaluation and
the independent integer reference. The transaction still returns success.

## Concrete witness

For `a = 4294967296`, `b = 4294967296`, and `denominator = 2`:

- Expected floor quotient: `9223372036854775808`.
- Native Lean model: `9223372036854775808`.
- Compiled sBPF at `3362ad7`: `9223372039002259455`.
- Compiled sBPF at `29a39bb`: `9223372036854775808`.

The case ID is `arithmetic/wide/2/23`. Its input is a fixed-layout instruction:
one operation byte (`2`), followed by three little-endian `u64` operands.
The output occupies state bytes 4 through 11. Canary bytes, lamports, account
owner and executable status remain unchanged.

| Case suffix | Expected/model | Candidate runtime |
| --- | ---: | ---: |
| 23 | 9223372036854775808 | 9223372039002259455 |
| 24 | 6148914691236517205 | 6148914692668172970 |
| 25 | 4294967297 | 4294967298 |
| 51 | 13835058055282163713 | 13835058057429647359 |
| 52 | 9223372036854775809 | 9223372038286431573 |
| 53 | 6442450945 | 6442450946 |

All IDs have the prefix `arithmetic/wide/2/`.

## Reproduce

From the release directory with the documented toolchain installed:

```bash
python3 check.py run --mode both \
  --revision 29a39bbc88291bf2954b85514329bfade264b77f \
  --output evidence/reference --upstream-examples

python3 check.py run --mode both \
  --revision 3362ad7e9ee77a16002aa3b4e32886e3081de2e4 \
  --output evidence/candidate --upstream-examples
```

The first command exits `0`. The candidate command exits `1`, with 204
baseline failures and six corrected-model failures. Both example suites pass.
Import their portable reports into the website and compare corrected mode
against corrected mode to inspect the six regressions.

## Root cause isolated at 5e12d4a

The same six errors remain at `5e12d4a00f62edc2f6d0b8d72b154fc786dd64b7`.
The generated assembly for `mulDiv128Slow` assigns the low-limb product `p0`
to `r5`, then overwrites it while materializing the mask `0xffffffff`:

```text
mov64 r5, r3
mul64 r5, r4
...
mov32 r5, -1
...
and64 r5, r5
```

Register allocation excludes rematerialized constants from live intervals but
reserves `r5` only when values spill. Code generation uses `r5` to load a
rematerialized right-hand operand even when nothing spills. The live product is
therefore overwritten before its final use. The source arithmetic formula is
unchanged; the discrepancy is introduced by generated register operations.

`proposals/0003-reserve-rematerialization-scratch.patch` keeps `r5` out of the
allocation pool when a function contains rematerialized constants. This is a
conservative correction: functions that could materialize a constant without
using `r5` also lose that allocatable register. Performance and optimal register
allocation are not claimed. The patch is opt-in and does not change the default
compiler used by the main CLI.

Reproduce the before/after corpus and patched upstream examples:

```bash
python3 scripts/check_compiler_patch.py --output evidence/compiler-check
```

Both sides use the corrected memcmp model. The command checks the six exact
failure IDs and disagreement reasons before the compiler patch, then requires
all 771 cases and all eight upstream examples to pass with the patch. The
assembly, executed binaries, exact inputs, native and runtime results, source
hashes and logs are retained. The executed binary hashes are checked again after
assembly dumping.

The smaller `examples/wide-mul-div` program removes the multi-operation dispatcher
and keeps only the multiply/divide entrypoint. Its six fixtures reproduce the
errors independently through `external.py`; it is a reduced reproducer, not a
proof of global minimality. See `docs/EXTERNAL_FIXTURES.md` for replay commands.

No issue or PR has been sent upstream. This is local evidence for a proposed
compiler correction, not an upstream release or a universal correctness proof.

The ceiling-division probe also changes between these revisions: it fails
compilation at the reference revision and compiles at the candidate revision.
It remains outside runtime coverage.
