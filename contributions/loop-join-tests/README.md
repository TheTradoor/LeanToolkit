# Recursive-loop join structure

`LoopJoin.lean` constructs the exact LCNF continuation changed by upstream
3b8be71 and checks that the join retains a constructor tag and payload. The same
file fails its targeted assertion at 1a7b89d and passes at 3b8be71 and dd409de.

Run `python3 scripts/check_loop_join.py --output evidence/new-loop-join`.

This is a structural lowering check, not a source-level runtime reproducer.
The unused-result call may be eliminated by Lean before ordinary source code
reaches this branch. No public upstream contribution has been submitted.
