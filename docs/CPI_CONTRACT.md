# Bounded caller/callee CPI

Status: implemented on the pinned sBPF v3 profile. See `examples/cpi/README.md` and
`docs/SBPF_V3.md` for commands and the bounded typed native adapter.

The implementation uses upstream `0b534f9` and a separate `cpi-v1` report
contract. `CpiNative.M` lifts the caller's existing operations into a typed error
channel. At invocation it decodes the real ABI memory and calls the bounded callee
model. A privilege fault aborts the caller continuation as `Failure.runtime`;
ordinary return codes use `Failure.program`. Successful writeback uses the pinned
runtime's address policy. No integer sentinel or post-execution error inference
represents a privilege fault. These checks are tested against the reference VM;
this does not establish general Agave equivalence.

## Programs and observations

Use a small caller and a small callee, with sources, compilation logs, binaries,
and hashes retained for both. Load the callee as an actual executable program
through LiteSVM's program loader. Do not bypass the account adapter's rejection
of arbitrary executable-account fixtures or pretend those fixtures are programs.

The caller owns one counter account and the callee owns a second. The caller's
operation records an attempt, calls the callee to add an unsigned amount, and
records completion only on success. Explicit fixture expectations define both
final counters and all unchanged metadata before execution. One caller mode
returns a deliberate error after a successful CPI. One callee mode writes then
returns a deliberate error. Both must produce the appropriate transaction-level
rollback in the runtime and native observations.

The native model must specify the callee operation independently of fixture
expected outputs. It must bind the callee identity and implement the chosen
account order, signer propagation, ownership checks, and writable privileges.
Record the handler's source/hash and reject unknown programs, extra operations,
unsupported seeds, duplicate accounts, nested CPI and account resizing.

## Acceptance matrix

| Case | Required observation |
| --- | --- |
| Successful call | Both expected counter updates commit |
| Callee rejects before a write | Caller and callee state roll back |
| Callee writes and rejects | Neither partial write commits |
| Caller rejects after successful CPI | Both programs' account state rolls back |
| Valid propagated signer | Callee accepts the authorized signer |
| Missing signer | Callee rejects without committed writes |
| Attempted signer escalation | Both return the exact typed privilege fault and unchanged accounts |
| Read-only callee account | Write is rejected and transaction state is unchanged |
| Attempted writable escalation | Both return the exact typed privilege fault and unchanged accounts |
| Wrong callee program/owner | Explicit rejection under the selected contract |
| Wrong fixture expectation | Gate detects it even if model and runtime agree |

Use normal signature and transaction checks and a separate fee payer, as in the
account runner. Preserve raw runtime errors distinctly from program return codes.
A mismatch in native CPI permission behavior is useful evidence and must remain
visible; do not edit expectations merely to obtain a passing result.

A completed milestone establishes only this bounded pair and its observed
cases. General CPI, SPL Token semantics, PDAs with signer seeds, nested calls,
and arbitrary applications require separate contracts and evidence.

## Separate typed Lean specification

The [bounded CPI specification](CPI_SPECIFICATION.md) adds a typed transaction
model, kernel-checked properties and fresh comparisons. It treats privilege
escalation as a runtime fault. The current native adapter also represents that
fault distinctly. `scripts/check_cpi_spec.py` compares all 70 cases through the
specification, typed native caller and fresh compiled-program execution.

`scripts/native_cpi_source.py` deterministically rebinds the checked-in caller's
effects to `CpiNative`; the generated source is retained with evidence. Caller
checks, arithmetic and ordering are preserved by this tested source translation,
not by a compiler correctness theorem. The old native representation gap remains
visible in historical reports.
