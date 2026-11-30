# Bounded account authorization example

See [the account contract](../../docs/ACCOUNT_FIXTURES.md) for the fixture format,
checks, and exclusions. The source has one/two-account state transitions and a
raw-write boundary probe used only by negative controls.

```bash
python3 scripts/account_fixtures.py --check
python3 scripts/check_accounts.py --output evidence/accounts-local
```

Expected gate result: 41 positive cases pass; one wrong expectation and two raw
runtime faults are detected. Native and compiled execution must both run.
