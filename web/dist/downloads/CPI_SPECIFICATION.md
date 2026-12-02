# Bounded CPI specification in Lean

This example specifies a transaction between a caller and one callee. The caller
increments its counter before invocation and again after success; the callee adds
an amount to its own counter. On failure both data accounts must remain unchanged.
These are application counters, not SOL or SPL Token transfers.

## Reproduce

Use Linux x86-64, Python 3, Git, a C compiler, Lean 4.36.0 and Rust 1.97.1.
The pinned installation recipe is in `.github/workflows/v3.yml`. From the repository:

```sh
python3 scripts/check_cpi_spec.py --output evidence/cpi-spec-first-run
```

The command builds both Lean programs into sBPF v3 with compiler revision
`0b534f9df7dbb53c39579a1c89f827b26ae20e42`, checks the existing 23 CPI fixtures,
builds the separate specification, audits its proofs, and executes all 70 contract
cases through the typed native caller and freshly in LiteSVM 0.18.2 / Agave 4.3.2. No on-chain transaction is sent.
Exit 0 means every assertion passed. Exit 2 means an input, build or check failed.
Use a new output directory for each run.

To reuse a `cpi.py` build from this exact checkout:

```sh
python3 scripts/check_cpi_spec.py \
  --cpi-evidence evidence/ci-v3/cpi/positive \
  --output evidence/cpi-spec-repeat
```

Source hashes, compiled source bytes, ELF hashes, target and compiler revision
must agree. The cached native CPI binary must also exist and match the build
report's SHA-256; otherwise rerun without `--cpi-evidence`. Every case still executes again. This option does not claim a fresh
compilation. Hash checks establish consistency, not the authenticity of supplied
artifacts. CI creates the reused build earlier in the same job.

## What Lean establishes

`specs/cpi/CpiSpec.lean` defines ordered checks, a typed outcome and a committed
transaction state. Ten audited theorems cover:

- Failure atomicity and the conditions necessary for success.
- Exact successful counter changes and their u64 bounds.
- Caller ownership, writable permission and callee identity on success.
- Rejection of signer and writable privilege escalation.
- Rollback when the callee rejects or the caller rejects after CPI.
- Precise privilege rejection after outer checks, distinct from a program error.

`Comparison.lean` supplies two further theorems: acceptance is equivalent to both
the model and runtime matching the independent fixture expectation, and accepted
cases preserve complete ordered account observations. Comparison includes every
account field, the exact error, result code and return data. Compute units are
recorded but are not specified by this model.

`Audit.lean` checks all twelve declarations and rejects proof dependencies beyond
`propext`, `Quot.sound` and `Classical.choice`. There are no admitted proofs or
project-defined axioms. Python projects bytes and runs processes; the model and
per-case equality verdict execute in Lean. Rust hosts the reference VM.

## Coverage and controls

The 70 cases comprise 23 existing program outcomes, two privilege faults, 32
operation/signer/writable combinations, seven arithmetic boundaries and six
check-order or account-layout cases. Expectations are declared independently of
the executable model. Both accounts, including unused suffix bytes, are compared.

Fourteen deliberately corrupted observations must be rejected, including a wrong
model, wrong expectation, modified account fields/order, unexpected return data,
and a runtime privilege fault misrepresented as a program error. Eight malformed
or out-of-range model inputs must fail without producing a result.

The output retains the compiled ELFs, manifest, model inputs and outputs, raw VM
outputs, full comparisons, negative controls, proof audit, source hashes and
`report.json`. The [recorded report](../evidence/cpi-spec-2026-12-02.json) is a
dated experiment, separate from live website counters and the historical
1,225-case headline. Its counts must not be added to those totals.

## Proof boundary

The specification describes committed state at the transaction boundary. Its
rollback theorem follows from that definition; it does not prove the runtime's
memory journal or the intermediate write sequence. The compiled caller/callee
tests separately exercise rejection before a write, after the callee writes,
after successful CPI, and during the caller's completion increment.

The supported projection has two distinct, non-executable data accounts of at
most 64 bytes and one loaded callee. It excludes seeds/PDA signing, nested CPI,
account aliases, resizing, arbitrary programs and general runtime faults. The
input projection and JSON decoding, compiler, native execution and reference VM
remain trust boundaries. Finite comparisons do not prove compiler correctness,
full SVM correctness or universal correspondence to the compiled programs.

The native adapter now uses `CpiModel.Fault` and `CpiNative.Failure` to propagate
privilege faults during invocation, separately from program return codes. All 70
cases also compare that native execution with the independent expectation and
compiled-program observations. The caller source translation, ABI decoding and
native compiler remain tested trust boundaries; these specification proofs do
not prove the translation. Historical reports retain the earlier native gap.
