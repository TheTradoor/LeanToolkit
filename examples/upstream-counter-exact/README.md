# Exact-size upstream Counter

Imports `Examples.Counter.entrypoint` directly at dd409de. The 19 fixtures use
the current exact-eight-byte state contract and retain explicit rejection cases
for other state sizes. The historical `upstream-counter` package is unchanged.

This package uses a program-owned, non-signer account. Wrong-owner testing and
successful signer-only reset operations remain outside this adapter's scope.
