# Owned bounded Lean compiler (unreleased)

- Add typed source expressions/statements, local slots, branch fixups, bounded
  repeats and source-to-sBPF/ELF code generation implemented in Lean.
- Add independent source interpretation, differential raw/ELF qualification,
  wrapping-address rejection and exact rollback checks.
- Add a separate weighted-records application consuming the public compiler library,
  checked against a mathematical oracle and the earlier assembled example.
- Keep the source boundary explicit: this is an embedded language, not arbitrary
  Lean compilation, a full Solana ABI or a compiler-correctness proof.
- See [the compiler contract](compiler/README.md) for commands and limits.

# Bounded Lean ELF loading (unreleased)

## Owned integer execution and weighted records

- Extend the Lean profile to 58 V3 opcodes with 64-bit multiply/divide/remainder,
  bitwise operations, shifts, and unsigned/signed conditional branches.
- Reject invalid immediate divisors and shifts before execution. Register division
  by zero faults and preserves the sandbox rollback policy.
- Add a bounded weighted-record consumer, native and assembler examples, independent
  arithmetic/validation vectors, raw/ELF comparisons and a record-output oracle.
- Synchronize the website, runnable examples, recorded results and scope documentation.


## Owned program memory

- Add 8/16/32-bit register loads and stores alongside existing 64-bit access.
- Add bounded, immutable ELF program data at V3 address zero and `pack-elf-data`.
- Preserve text-only ELF, input permissions, stack behavior and sandbox rollback.
- Add independent width, boundary, permission and ELF data qualification.
- See [program memory](docs/PROGRAM_MEMORY.md) for the precise profile and limits.


- Add an owned Lean ELF64 little-endian sBPF V3 loader and deterministic packer.
- Validate the single execute-only segment, all header fields, file bounds,
  aligned entrypoint and existing 15-opcode instruction profile before execution.
- Add `pack-elf`, `inspect-elf` and `run-elf`, with library access and nonzero entry PCs.
- Bound CLI program reads and preserve exclusive output creation.
- Compare loaded ELF metadata and execution against the pinned test-only loader,
  alongside the unchanged raw-bytecode suite and malformed-file controls.
- Section tables, data segments, relocations, heap, syscalls and Solana transactions
  remain unsupported. See [the exact profile](docs/ELF_LOADER.md).

# Lean stack and internal function calls (previous milestone, unreleased)

- Extend the owned Lean engine from 13 to 15 opcodes with V3 internal `call_imm`
  and destination-register `callx`. Preserve r6–r9 and r10 on function return;
  enforce the 64-frame limit including the entry frame.
- Map a fresh, zero-initialized 256 KiB stack with contiguous 4 KiB frames.
  Stack writes remain available when input memory is read-only. Reject reads and
  writes that cross the mapped region. V3 frames share the mapped stack; calls
  do not provide memory isolation.
- Add a three-function nested counter, sparse diagnostic stack snapshots and
  call depth in execution results and traces. Keep the existing input schema and
  sandbox input commit/rollback policy.
- Expand the pinned interpreter comparison with independent stack/call vectors,
  exact stack bytes, call depth and bounded pre-instruction register traces.
  ELF loading, syscalls, heap and transaction processing remain outside this profile.

# Independent Lean engine and typed CPI closeout (previous milestone, unreleased)

- Add an original Lean package for a 13-opcode sBPF v3 raw-bytecode profile:
  decoding, operand validation, assembly, interpretation, bounded memory, fuel,
  traces and sandbox commit policy. Include runnable counter and value-transfer
  examples, plus three kernel-checked commit-policy properties.
- Add isolated package-build checks, CLI rejection controls and finite comparisons
  against the test-only `solana-sbpf 0.23.0` interpreter. This is an execution seed,
  not a full SVM, token program, Lean compiler, RPC service or network client.
- Represent native CPI privilege faults at invocation through a typed error
  channel. Preserve caller check ordering and distinguish raw runtime faults from
  program errors. Recheck the 70-case contract against the typed native caller.
- Add the full CPI observation contract to the Lean verdict checker, increasing
  its audited properties from 12 to 13. Historical evidence remains unchanged.
- Document the independent system's ownership and implementation stages. The
  existing conformance toolkit remains available as a supporting component.

# State and dependency capture

`upgrade.py capture` fetches declared RPC accounts, the deployed entrypoint and
fixed dependencies into a self-contained upgrade input folder. The final account
batch supplies all state and executable bytes at one reported context. Explicit
expectations, loader linkage, cluster identity and per-file hashes are retained;
`verify-capture` reconstructs derived inputs from the recorded RPC transcript.

A live read-only mainnet native-mint query passed local comparison and offline
replay. Controlled RPC services also passed actual Lean regression reduction and
caller/callee execution after their servers stopped. These controls now run in
the v3 gate. Initial account balances are preserved across the positive u64 range;
local transaction and rent checks remain enabled. Arbitrary wallet signers,
recursive dependency discovery and historical cluster replay remain unsupported.

# Failure reduction

`upgrade.py minimize` now reduces a saved failing fixture while preserving exact
mismatch values, errors, budgets and binary/dependency identities. Every trial
executes both binaries; final evidence is independently replayed and includes a
verifiable trial history. `verify-reduction` validates that history without
running a VM. Packaging includes the reducer and its tests.

The deliberate extra-increment control reduces three accounts / 254 account-data
bytes to two accounts / 40 bytes in 44 trials. The candidate still produces 16
instead of 15. A separately copied final evidence directory replays identically.
No-progress and modified-summary controls are included in the v3 CI evaluation.
No independent developer pilot or new upstream defect is claimed.

# Development after the v0.3.2 candidate

- Add a pinned developer quickstart, prerequisite checks, and a deterministic
  reproduction-package builder with an explicit source inventory.
- Add 154 SHA-256 comparisons against Python hashlib, covering complete digests,
  selected padding boundaries, bounded slice descriptors and surrounding bytes.
- Require an intentionally wrong digest to produce exactly one comparison failure
  with identical executable inputs and binaries.
- Add a pilot intake record and explicit account/authorization/CPI milestones.

This development work does not change the prepared v0.3.2 archive. An independent
developer pilot, multi-account adapter and general CPI comparisons remain pending.

# v0.3.2 candidate

- Validate dd409de without the historical memcmp patch: 771/771 corpus cases.
- Execute 230 external fixtures, including 155 ceiling-division cases and the
  current 19-case exact-size Counter contract.
- Verify ten upstream runtime groups, six allocator checks, and one intentionally
  incorrect expectation that the harness must reject.
- Exercise the changed loop-join branch with an identical synthetic LCNF test
  before and after the fix. This is structural evidence, not a runtime witness.
- Preserve historical reports and rerun reference/helper regression comparisons.
- Add current evidence and a memcmp-fix comparison to the private website.
- Correct the website's copied quickstart archive name.

Local execution and viewer checks are recorded in `docs/UPSTREAM_DD409DE.md`.
The GitHub Actions workflow includes the new gates. Consult GitHub Actions for
the CI result at the source commit. GitHub release publication is pending; the v0.3.1 archive remains unchanged.

# Unreleased

- Adds pinned upstream `3b8be71` validation: 771 corrected-model cases, eight
  upstream examples, Counter 13/13, wide arithmetic 6/6, six allocator cases,
  and a deliberately incorrect expectation control.
- Adds 21 nested-helper fixtures. Ten cases reproduce false success and
  committed writes at `1a7b89d`; all 21 pass at `3b8be71`.
- Adds 17 bounded recursive-loop controls, which pass at both revisions.
  These controls do not isolate the modified loop-join branch.
- Adds an end-to-end CI comparison that checks identical source and fixtures,
  exact failure identities, committed account state, and exit codes.

The published v0.3.1 archive is unchanged. No new upstream PR or independent
developer pilot is claimed by this validation.

# v0.3.1

Validates upstream `1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08` and packages the
external report viewer with its upstream Counter integration.

- The corrected-model corpus passes 771/771 without our compiler proposal.
  The original model still has the 198 known memcmp failures.
- All eight upstream examples pass. Counter passes 13/13; the isolated wide
  arithmetic example passes 6/6. An incorrect expectation still produces one
  failure and CLI exit 1.
- Six focused allocator cases pass at the corrected upstream revision. The
  suite fails on the old compiler, preserving a useful regression reproducer.
- The website adds a direct before/after comparison for the upstream fix.
  The external viewer validates the manifest checksum, outcomes and totals.
- The old compiler-fix proposal is marked superseded. A replacement test
  contribution is prepared but has not been submitted upstream.
- Independent developer pilot testing remains incomplete. Repository discovery
  found no separate application to validate; fork code is not counted as adoption.

This release preserves historical evidence and its original provenance. The
new upstream proofs do not change this toolkit's bounded execution claims.
The ceiling probe remains compile-only; Rust comparison benchmarks are skipped.

# v0.3.0

Adds a local external-program runner and an isolated compiler regression check.

- `5e12d4a` retains the six known wide multiply/divide failures. All eight
  unpatched upstream examples pass, so those examples do not detect this defect.
- Assembly identifies a live product in `r5` overwritten by a rematerialized
  constant. The opt-in register-allocation proposal prevents this collision.
- At that exact commit, the corrected-model corpus changes from 765/771 to
  771/771 with the compiler proposal. Eight patched upstream examples pass.
- A reduced, single-operation external program reproduces all six failures and
  passes all six with the proposal. No upstream issue or PR has been submitted.
- `external.py` accepts one Lean source module and explicit expectations within
  a documented one-account contract. The capped-counter example passes 12 cases.
- A negative control deliberately changes one expected byte: the real CLI exits
  with `1` and identifies exactly that fixture even though both executions agree.
- 45 Python tests and 22 JavaScript tests pass locally. CI adds the full compiler
  comparison, external example, and negative control to the existing gates.
- The website offers the latest pinned report and updated fixture and compiler
  documentation. External execution is a CLI feature; its report format is not
  accepted by the built-in browser importer.

The release keeps reference and candidate evidence from v0.2.1 with their original
source hashes, alongside the new evidence directories. Each report identifies the
sources used for that run. The compiler proposal is not applied by default.
External developer pilot testing is prepared but has not taken place. GitHub
Actions records the clean-checkout result for the published commit.

# v0.2.1

Fixes first-run initialization of the managed upstream checkout. A fresh
`git clone --no-checkout` has no working files or populated directories. The
previous preparation path attempted to restore tracked files before checkout
and failed before executing fixtures. Existing prepared workspaces were not
affected.

Fresh clones now check out the pinned revision before overlay installation.
Reused checkouts retain the guard against unrelated tracked modifications.
Three network-free tests exercise fresh cloning at an older revision, revision
switching, and preservation of unrelated edits using real Git repositories.
The Python suite now has 30 passing tests; the viewer suite has 20.

The GitHub run at commit `534b238` exposed the initialization failure after
its harness and viewer checks passed. This patch preserves that failed run
as diagnostic evidence and requires a new full run before release. The GitHub release page records
the final CI result and links to its retained logs and artifacts.

The two bundled revision reports were regenerated with the corrected harness.
The corrected reference still passes 771 cases. The candidate still fails the
same six arithmetic cases; this patch does not change compiler behavior.

# v0.2.0

This release adds portable execution reports and local browser comparison.
It also records six arithmetic execution regressions at upstream revision
`3362ad7`, relative to the passing corrected-model reference at `29a39bb`.

## Changes

- `run --revision` selects either of two pinned revisions. The default is the
  passing reference revision. The managed checkout refuses unrelated tracked
  modifications before changing revisions.
- Completed runs export a portable report, including when execution checks fail.
- `export` packages an existing evidence directory without running code.
- `validate` checks integrity and internal consistency without claiming origin
  authentication.
- The website imports one or two reports locally, supports single-mode reports,
  filters and inspects cases, and compares matching inputs.
- Comparisons detect regressions, resolved failures and output changes. They
  report CU deltas only under compatible runtime conditions and show binary sizes.
- The arithmetic oracle now rejects reserved opcode 3, matching the fixture
  entrypoint; the original default corpus did not exercise that opcode.

## Validation

- Reference revision: 573/771 original-model cases pass; 771/771 corrected cases pass.
- Candidate revision: 567/771 original-model cases pass; 765/771 corrected cases pass.
- Eight upstream example programs pass at both revisions.
- Ceiling probe: compilation fails at the reference revision and succeeds at
  the candidate revision. It has not been executed.
- 27 Python unit tests and 20 JavaScript tests pass.
- Browser checks cover local import, rejected-file recovery, comparison export,
  candidate case inspection, and mobile/tablet layout widths.
- Harness and viewer validation include corrupted reports, forged verdicts,
  duplicate IDs and keys, unsafe integers, unknown runtime errors, single-mode
  reports, incompatible configurations, and changed-input exclusions.

GitHub Actions execution and developer pilot testing are not claimed in this
release note. The workflow is prepared; actual publication status is reported
separately. No upstream issue or PR has been submitted.

## Unreleased: bounded account conformance

- Add a separate account adapter with deterministic local signers and normal
  transaction checks, complete account observations, and a distinct report format.
- Pass 41 owner/signer, one/two-account, rollback, and alignment fixtures.
- Detect one incorrect expectation and two native-model/runtime permission gaps.
- Preserve the existing external-v1 format and immutable v0.3.2 candidate archive.
- Add CI gates, contract documentation, and reproducible account-suite packaging.
