# SPL Token to Pinocchio transfer fixtures

Six explicit expected state transitions for the SPL Token Transfer instruction.
The token account layout is 165 bytes; balances are little-endian u64 values at
bytes 64 through 71. The authority is a public deterministic test key. All account
funding is local and synthetic.

The integration gate locates both binaries in the locked LiteSVM 0.18.2 crate,
checks their bytes against the locked published crate archive, and compares the original SPL Token
program with the bundled Pinocchio token implementation. See
`docs/PROGRAM_UPGRADES.md` for inputs, error representation, and replay.

Run the full evaluation with `python3 scripts/validate_v3.py --output evidence/new-run`.
No transactions are submitted to Solana.
