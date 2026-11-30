# Ceiling division execution

155 fixtures execute `Math.mulDiv64Ceil` in native Lean and LiteSVM at upstream
`dd409de0246dbf6ca132a1c615575f659d00e64c`. The fixture generator uses Python
arbitrary-precision integers; it does not copy the helper's implementation.

Run `python3 scripts/ceiling_fixtures.py --check` to verify the manifest. Run
`python3 scripts/check_current_upstream.py --output evidence/new-current` to
execute this suite together with the other bounded current-upstream checks.

See `docs/UPSTREAM_DD409DE.md` for boundary cases and scope.
