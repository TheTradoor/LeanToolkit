# Read-only native-mint example

`request.json` pins Solana mainnet's genesis hash and declares SPL Token's
`GetAccountDataSize` instruction (`21`) against the native mint. It expects the
mint to stay unchanged and return the little-endian size `165` under the token
program ID. It requires no instruction signer.

Supply the candidate SPL Token binary you intend to compare, then follow
[the capture guide](../../docs/STATE_CAPTURE.md). The candidate is not downloaded
or substituted automatically. The recorded evaluation used the exact
`spl_token-3.5.0.so` member of the Cargo.lock-pinned LiteSVM 0.18.2 crate.

The deployed program and mint can change after the recorded snapshot. A fresh
capture is a new experiment, not a reproduction of the old slot. Use the saved
comparison directory to reproduce the recorded execution offline.
