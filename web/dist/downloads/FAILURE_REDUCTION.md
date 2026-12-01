# Reduce a failing upgrade fixture

Start from a completed, failed `upgrade.py run` evidence directory. The reducer
first re-executes the selected original case, tries smaller fixtures in fresh
VMs, and independently executes the final fixture again.

```sh
python3 upgrade.py minimize --input evidence/upgrade \
  --case your-case-id --output evidence/reduced --max-trials 128
python3 upgrade.py verify-reduction --input evidence/reduced
python3 upgrade.py replay --input evidence/reduced/replay \
  --case your-case-id --output evidence/replayed-reduction
```

The first command returns `0` when reduction and independent replay complete.
It may finish without removing anything; check `reduced`, `before`, `after`,
and `stop_reason` in `reduction.json`. Invalid inputs, a failure that no longer
reproduces, runner errors, and changed final observations return `2`.
The final replay remains a **failed comparison**, so its expected exit is `1`.
Verification returning `0` means consistent evidence, not a passing program.

`REDUCTION.md` summarizes the size change. `original/` records a fresh original
execution. `trials/` retains every attempted manifest, exact binaries, raw
observations and verdict. `replay/` is a standalone upgrade evidence directory:
copy it and replay without the original source paths. The default budget is
128 trial pairs, configurable from 1 to 2,048. The initial and final executions
are additional pairs. Evidence storage grows with the binaries and trial count.

## What is preserved

The acceptance signature fixes all failure reasons, every mismatched value and
field, both raw error/result-code outcomes, return data, and whether the fixture
declares an intentional behavior change. Account paths are matched by their
stable fixture ID when an earlier account is removed. A different error or a
different wrong byte is rejected. The baseline and candidate binaries,
dependency registry, runtime executable, compute limits and remaining expected
values stay fixed. Compute observations can change, but all original budget
failure reasons must remain present and no new failure reason may appear.

The reducer can:

- Remove an account only when **both declared outcomes** leave that complete
  account unchanged, and the original failure signature survives its removal.
- Remove program account metas while retaining the fixed dependency binaries.
- Shorten instruction data or replace instruction bytes with zero, keeping
  the supplied expected outcomes.
- Trim an account-data suffix only when both declared outcomes leave every
  removed byte equal to the initial input. The same suffix is projected out of
  the input and expectations; no new expected value is inferred.

Every proposal executes both binaries. Rejected trials are retained. An
execution/setup failure aborts the operation instead of being counted as a
preserved program failure. The final replay must match the accepted trial's
complete observations, including logs and compute units.

## Recorded regression control

The extra-increment fixture was expanded with unused account data and one unused
account. On LiteSVM 0.18.2, reduction used 44 trial pairs and removed that account
and unchanged suffixes: three accounts / 254 account-data bytes became two
accounts / 40 bytes. The nine instruction bytes stayed intact. The candidate
still wrote 16 where the expectation was 15 at state byte 32; the baseline
continued to satisfy its expectation. Replay from a separately copied final
evidence directory matched the full observations.

An exhausted one-trial budget correctly reported no reduction, and a modified
reduction summary was rejected. `scripts/check_upgrade.py` now runs these
controls as part of the complete v3 evaluation.

## Limits

This is a deterministic, greedy search over bounded transformations. It does
not claim the globally smallest reproducer or infer the intended application
specification. It does not rewrite source code, recompile binaries, reduce
transaction sequences, capture RPC state, or establish general correctness.
Account removal/suffix trimming explicitly narrows the original observation
projection; changed fields and the complete failure signature cannot be removed.
The original evidence directory is preserved.

`verify-reduction` recomputes each comparison and acceptance decision from the
saved observations, verifies program/runner/source consistency and report
checksums, and checks the final replay. It does not run a VM or authenticate who
produced the files. Use `replay` for fresh execution. The included regression is
a deliberately modified fixture program, not a newly discovered upstream bug.
