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

The execution graph, suite matrix and page transitions respect reduced-motion
preferences and have a pause control. All fonts, reports and downloads are self-hosted. Run the viewer locally using the instructions in the root README.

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

## Website structure

The overview at `/` introduces capture, binary comparison and failure reduction.
Its graph replays a recorded regression; it does not execute a program or make
RPC requests. The suite matrix reads the bundled v3 evaluation report.

- `/workspace.html`: portable-report imports, case inspection and run comparison.
- `/docs.html`: setup, capture, compare, reduce and evidence limits.
- `/upgrades.html`: upgrade examples, captured state and reduction evidence.
- `/external.html`: separate external-v1 report and manifest validation.
- `/runtime.html`: historical sBPF v0 three-path evidence.

The shared shell includes keyboard search, a mobile navigation menu, command
copying and a motion toggle. Previous homepage evidence and comparison anchors
redirect to the workspace. All scripts, fonts and report data are self-hosted.
The deployed Site distributes a curated CLI source archive; this repository
edition links to GitHub's source archive instead.

The December 2026 layout uses a dark developer workspace with restrained mint
accents, a node canvas, compact evaluation cells and a persistent inspector.
Animations reflect recorded execution stages and user actions. The reviewed
Dribbble shots were static images, so their animation timing was not verifiable.

Validation: 46 existing viewer tests pass; six routes were checked at viewport
widths 360, 390, 768 and 1280 px, including contained table scrolling. Case dialogs,
comparison presets, suite selection, mobile navigation, search, command copying
and motion controls were exercised in the browser.
