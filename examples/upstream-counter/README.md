# Upstream Counter integration

This adapter imports `Examples.Counter.entrypoint` directly at upstream
`1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08`. It does not reimplement the transition.
The 13 fixtures cover initialization, increment, addition, zero delta, the exact
u64 maximum, two overflow paths, read-only state, malformed instructions, short
state, and the upstream behavior of accepting trailing instruction bytes.

```sh
python3 external.py --manifest examples/upstream-counter/manifest.json \
  --revision 1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08 \
  --output evidence/counter-integration
```

Recorded result: 13/13 pass. Open the website's External reports page and select
`report.json` plus the exact `manifest.json` copied into the output directory.
The browser verifies their consistency and displays the initial inputs alongside
expected, model, and runtime outcomes. It does not rerun the program.

This is an upstream integration test, not an independent developer pilot.
The one-account non-signer fixture contract excludes the signer-only reset path,
CPI and account resizing. Expected outcomes are supplied by the fixture author.
