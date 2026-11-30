# LeanToolkit website

Static product website, local portable-report import, and recorded-run comparison.

The bundled reports were executed at two pinned upstream revisions. Reference
29a39bb passes 771 corrected-model cases. Candidate 3362ad7 fails six arithmetic
cases. Importing a report does not execute Lean or sBPF.

Report files are parsed and validated in a browser worker and never uploaded.
Checksums, exact integer reference calculations, case identities, verdicts and
summary totals are checked before a report replaces the active data. Imports
remain explicitly self-reported evidence with unauthenticated origin.

Run comparison requires compatible fixture contracts, runtime settings, Lean
versions, oracle sources and fixture programs. Only identical inputs are paired.
Compute-unit deltas additionally require equal runtime executable hashes and
Rust versions. Added, removed and changed-input cases are counted separately.

Run `npm test` for evidence, import validation and comparison checks. Serve `dist/`
as the root. No build step or dependency installation is needed.

The original procedural ASCII motion respects reduced-motion preferences and
has a pause control. All fonts, reports and downloads are self-hosted. Run the viewer locally using the instructions in the root README.

Version 0.2.1 includes the CLI first-run initialization fix. Its bundled reports
were regenerated from a fresh upstream checkout.

Version 0.3.0 adds the tested 5e12d4a report, compiler root-cause evidence, and
external fixture documentation. External execution remains a local CLI feature;
the main comparison workspace accepts built-in portable reports. External reports
use a separate viewer so the two contracts are never mixed.

The External reports page accepts an external-v1 report and its exact manifest.
It verifies the manifest checksum and recomputes verdicts and totals; the origin
of the execution remains unverified. The recorded Counter sample passes 13/13
and imports the upstream implementation without rewriting it.

Version 0.3.1 adds a before/after comparison of 5e12d4a and 1a7b89d.
Six arithmetic failures are resolved upstream; 198 original-model memcmp
failures remain. The Counter recording now uses 1a7b89d.
