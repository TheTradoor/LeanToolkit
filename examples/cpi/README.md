# Bounded CPI pair

`Caller.lean` records an attempt, invokes `Callee.lean`, and records completion.
The callee adds an amount to its own counter after checking the propagated signer
and stored authority. Explicit failure modes reject before a write, after a callee
write, and after a successful CPI. Both accounts must roll back on failure.

`overlay/CpiModel.lean` independently specifies the callee transition. It does not
execute the callee source and does not read fixture expectations. The programs
and native adapter are built at the sBPF v3 pin documented in `docs/SBPF_V3.md`.

```sh
python3 scripts/check_cpi.py --output evidence/my-cpi-run
python3 cpi.py --manifest examples/cpi/manifest.json \
  --case cpi/caller-reject-after-cpi --output evidence/my-cpi-case
```

The suite requires 23 positive cases, one detected wrong expectation, and two
raw privilege-escalation controls. Both now require exact typed-fault and rollback
agreement. The wrong-expectation control must still fail. The native caller uses
`CpiNative.M`; its generated source is preserved with evidence. No general CPI,
signer-seed, nested-call, or alias support is implied.
