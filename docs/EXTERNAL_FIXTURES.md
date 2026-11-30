# External Lean program fixtures

`external.py` compiles one developer-supplied Lean module, runs its entrypoint
natively and as sBPF in LiteSVM, and compares both results with explicit fixture
expectations. The expected result comes from the fixture author. It is not the
independent arithmetic oracle used by the built-in corpus.

## Run the example

Use the same pinned toolchains as the main harness:

```bash
python3 external.py \
  --manifest examples/capped-counter/manifest.json \
  --output evidence/my-counter
```

The included example adds an unsigned amount to a capped counter. Its twelve
fixtures cover normal increments, exact-cap and zero increments, rejection above
the cap, maximum `u64`, arithmetic overflow, read-only state, short or empty state,
malformed instructions, and an invalid initial balance. Trailing bytes must stay
unchanged. Each fixture gets a fresh VM and account.

## Write a fixture package

Place `manifest.json` and `UserFixture.lean` in the same directory. Declare an
entrypoint such as `UserFixture.entrypoint : Ptr → SolanaM Unit`. The source
must be a regular UTF-8 file; symbolic links and alternate source paths are
rejected. Compile only source you trust: this CLI executes developer-supplied
Lean locally and does not provide a sandbox for hostile source code.

The manifest has exactly these fields:

```json
{
  "format": "lean-svm-check/external-v1",
  "source": "UserFixture.lean",
  "entrypoint": "UserFixture.entrypoint",
  "fixtures": [
    {
      "id": "counter/add",
      "data": [2, 0, 0, 0, 0, 0, 0, 0],
      "state": [40, 0, 0, 0, 0, 0, 0, 0, 100, 0, 0, 0, 0, 0, 0, 0],
      "writable": true,
      "expected": {
        "code": 0,
        "data": [42, 0, 0, 0, 0, 0, 0, 0, 100, 0, 0, 0, 0, 0, 0, 0],
        "lamports": 2000000
      }
    }
  ]
}
```

Integers inside byte arrays must be JSON integers from 0 through 255. Duplicate
keys, duplicate IDs, booleans in numeric fields, and unknown fields are rejected.
The limits are 256 cases, 136 instruction bytes, 64 state bytes, 128 KiB source,
and a 512 KiB manifest. The entrypoint operates on one non-signer account owned
by the program. The program and account addresses are fixed to 32 bytes of `9`
and `8`, respectively. Initial lamports are 2,000,000.

Expected codes are success (`0`) or the following builtin Solana errors:

| Error | Encoded value |
| --- | ---: |
| InvalidArgument | 8589934592 |
| InvalidInstructionData | 12884901888 |
| InvalidAccountData | 17179869184 |
| AccountDataTooSmall | 21474836480 |
| ArithmeticOverflow | 103079215104 |

Expected account length and lamports must remain unchanged. Failed transactions
must preserve all original state bytes. Custom errors, account resizing, CPI,
multiple accounts, signer checks, fee-payer balances, and general sysvar models
are outside this adapter's contract. An unsupported runtime error fails the case.

## Interpret the result

Exit `0` means every fixture matched its expectation in both execution paths.
Exit `1` means execution completed but at least one comparison failed. Exit `2`
means invalid input, a build problem, or another operational failure. Missing,
duplicate, or reordered execution records are operational failures.

The output contains source and manifest snapshots, the generated native adapter,
compiler output and assembly, the binary, both execution records, and
`report.json`. The report records tool and artifact hashes, the upstream revision,
and any explicit compiler patch. Historical revisions use the documented memcmp
model correction. At `dd409de`, the upstream native model is used without that
correction. By default the compiler is unpatched at reference revision `29a39bb`.
Select a supported commit with `--revision`.

For example, the isolated wide-mul-div program reproduces all six known errors
at `5e12d4a`. To test the proposed correction explicitly:

```bash
python3 external.py \
  --manifest examples/wide-mul-div/manifest.json \
  --revision 5e12d4a00f62edc2f6d0b8d72b154fc786dd64b7 \
  --compiler-patch proposals/0003-reserve-rematerialization-scratch.patch \
  --output evidence/my-patched-wide
```

External reports use a separate format. Open the website's **External reports**
page and select `report.json` plus the exact `manifest.json` from the same output
directory. The viewer checks the raw manifest checksum, fixture identities,
expectations, verdicts and totals before displaying the run. The main built-in
comparison workspace still accepts only portable reports.

The viewer does not rerun Lean or sBPF, authenticate execution origin, or provide
an independent oracle for your expectations. Inputs and outputs remain visible
as exact byte arrays. File contents stay in your browser. Passing cases do not
establish correctness beyond their input and observation bounds.

The recorded upstream Counter integration imports the original implementation
and passes 13/13 cases. See `examples/upstream-counter/README.md` for reproduction
and excluded paths. The current exact-size Counter at `dd409de` uses the separate
19-case `examples/upstream-counter-exact` manifest. These integrations are not
independent developer pilots.

The separate `examples/sha256` fixture package adds 154 comparisons with expected
digests generated by Python hashlib and a deliberately incorrect-digest control.
Its explicit bounds are documented beside the fixture source. Account metadata and bounded multi-account comparisons use the separate
`accounts.py` adapter documented in `docs/ACCOUNT_FIXTURES.md`. They remain outside
this v1 adapter. The separate bounded CPI contract is documented in `docs/CPI_CONTRACT.md`.
