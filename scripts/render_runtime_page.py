#!/usr/bin/env python3
"""Publish a static, inspectable page from the recorded runtime matrix evidence."""
import argparse
import hashlib
import html
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def esc(value):
    return html.escape(str(value), quote=True)


def render(evidence, destination):
    suite = json.loads((evidence / 'report.json').read_text())
    reports = {}
    for name in ('positive', 'wrong-expectation', 'runtime-faults'):
        path = evidence / name / 'report.json'
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != suite['reports'][name + '/report.json']:
            raise ValueError('recorded report hash mismatch')
        reports[name] = json.loads(raw)
    positive = reports['positive']
    downloads = destination / 'downloads'
    downloads.mkdir(parents=True, exist_ok=True)
    for name in reports:
        shutil.copyfile(evidence / name / 'report.json', downloads / ('matrix-' + name + '.json'))
    shutil.copyfile(ROOT / 'docs/RUNTIME_MATRIX.md', downloads / 'RUNTIME_MATRIX.md')
    sections = []
    headings = {'positive': '41 cases that agree', 'wrong-expectation': 'Agreement can still be wrong',
                'runtime-faults': 'Two rejected writes. Different CU accounting.'}
    descriptions = {'positive': 'Account authorization, arithmetic boundaries, ordering and rollback. Open any case to compare recorded observations.',
        'wrong-expectation': 'The expected counter is deliberately wrong. All three executions agree with one another; all three fail the expectation.',
        'runtime-faults': 'Both VMs reject each unauthorized write and preserve the accounts. The native model reports its permission-model gap. These remain failing conformance cases.'}
    for name, report in reports.items():
        cases = []
        for row in report['results']:
            table = []
            for label, key in (('Native Lean model', 'native_model'), ('LiteSVM', 'litesvm'), ('Independent Lean VM', 'leansol')):
                observation = row['observations'][key]
                code = observation['code']
                outcome = ('success' if code == 0 else f'program code {code}') if code is not None else 'raw runtime fault'
                table.append('<tr><th scope="row">' + label + '</th><td>' + esc(outcome) + '</td><td>' +
                             esc(f"{observation['compute_units']:,}" if 'compute_units' in observation else 'n/a') + '</td></tr>')
            detail = '<p class="muted">Reasons: ' + esc(', '.join(row['reasons']) or 'All observations match the explicit expectation.') + '</p>'
            if row['differences']:
                detail += '<p>Exact differences (left = observation, right = expectation or reference):</p><pre>' + esc(json.dumps(row['differences'], indent=2)) + '</pre>'
            if name == 'runtime-faults':
                detail += '<p>LiteSVM: ' + esc(row['observations']['litesvm']['runtime_error']) + '<br>Lean VM: ' + esc(row['observations']['leansol']['outcome']) + '</p>'
            state = 'PASS' if row['passed'] else 'EXPECTED FAILURE'
            cases.append('<details><summary><span class="mono">' + esc(row['id']) + '</span><span class="case-result ' +
                ('lime-text' if row['passed'] else 'coral-text') + '">' + state + '</span></summary><div class="table-wrap"><table><thead><tr><th>Observation</th><th>Program result</th><th>CU</th></tr></thead><tbody>' +
                ''.join(table) + '</tbody></table></div>' + detail + '</details>')
        sections.append('<section class="external-card" id="' + name + '"><h2>' + headings[name] + '</h2><p>' +
            descriptions[name] + '</p><p><a download href="/downloads/matrix-' + name + '.json">Download complete observations ↓</a></p>' + ''.join(cases) + '</section>')
    document = '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Runtime comparison · Lean SVM Check</title><meta name="description" content="Inspect identical account fixtures across a native Lean model, LiteSVM and an independent Lean sBPF VM.">
<link rel="icon" href="/assets/icon.svg" type="image/svg+xml"><link rel="stylesheet" href="/assets/style.css"><link rel="stylesheet" href="/assets/external.css">
<style>.matrix-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin:36px 0}.matrix-stat{padding:24px;border:1px solid #343a30;border-radius:12px}.matrix-stat strong{display:block;font-size:46px;letter-spacing:-.05em;margin-bottom:8px}.matrix-stat span{font-size:13px;line-height:1.6;color:#c3c8bc}.matrix-links{display:flex;flex-wrap:wrap;gap:20px;margin:28px 0}.matrix-links a{color:#c4f46a;text-decoration:underline}.case-result{float:right;font-size:11px;margin-left:20px}.external-card summary{padding:4px 0}.external-card table{min-width:480px}.external-card td,.external-card th{padding:14px 12px;text-align:left}.matrix-provenance{line-height:1.8;overflow-wrap:anywhere}@media(max-width:600px){.matrix-stats{grid-template-columns:1fr;gap:10px}.matrix-stat{display:flex;align-items:center;gap:24px;padding:18px}.matrix-stat strong{font-size:36px;min-width:60px;margin:0}.case-result{float:none;display:block;margin:6px 0 0}.external-card table{font-size:12px;min-width:400px}}</style></head>
<body><a class="skip-link" href="#main">Skip to content</a><header class="site-header"><a class="brand" href="/">lean svm <b>check</b></a><nav aria-label="Main navigation"><a href="/">Evidence workspace ↗</a><a href="/external.html">External reports</a></nav></header>
<main id="main" class="external-main"><p class="eyebrow">RECORDED COMPARISON / 27 NOV 2026</p><h1>Three paths.<br><span class="highlight">One input.</span></h1><p class="external-intro">Check a Lean model and the same compiled program in two runtime implementations. Inspect where their answers agree, and where the comparison stops.</p>
<div class="matrix-stats"><div class="matrix-stat"><strong class="lime-text">41</strong><span>Positive cases match<br>state, result and VM compute units</span></div><div class="matrix-stat"><strong>3</strong><span>Negative controls detected<br>one wrong expectation + two raw faults</span></div><div class="matrix-stat"><strong class="coral-text">2</strong><span>Fault paths with different CU usage<br>200,000 in LiteSVM · 26 in the Lean VM</span></div></div>
<div class="external-warning">The two VMs reject both unauthorized writes and roll back the accounts. The CU difference is specific to these pinned configurations; it is not evidence of a security exploit. Raw faults remain failures, even when rollback agrees.</div>
<div class="matrix-links"><a href="#positive">Matching cases ↓</a><a href="#wrong-expectation">Wrong expectation ↓</a><a href="#runtime-faults">Error-path comparison ↓</a><a href="/downloads/RUNTIME_MATRIX.md" download>Reproduce locally ↓</a></div>
'''+''.join(sections)+'''
<section class="external-card" aria-labelledby="scope-title"><h2 id="scope-title">What this recording establishes</h2><p>Native Lean and LiteSVM observations are reused from validated account evidence. The independent Lean VM was executed freshly for every case. A separate fresh LiteSVM replay reproduced both fault results.</p><p>This adapter checks sBPF v0 programs within the bounded account contract: up to three distinct test accounts, fixed account sizes and explicit expectations. It does not establish transaction-level equivalence, CPI compatibility, arbitrary mainnet replay or compiler correctness.</p><p><a href="/downloads/RUNTIME_CU_DIAGNOSTIC.md" download>Follow-up CU diagnostic ↓</a>: disabling only Agave’s CU-depletion rule changes these fault measurements from 200,000 to 24 CU, with the same errors and account state. The independent VM remains at 26 CU; that remaining difference is not isolated.</p><p>The independent VM receives signer flags directly. LiteSVM executes signed local transactions. Hashes provide integrity, not proof that a claimed run happened.</p><details><summary>Exact revisions and implementation</summary><div class="matrix-provenance"><p>Lean source/compiler: <code>dd409de0246dbf6ca132a1c615575f659d00e64c</code><br>Reference: LiteSVM 0.11.0 / Agave 3.1.3<br>Independent VM: <a href="https://github.com/MidTermDev/lean-Solana-client/tree/496af7456abcf56e7a470251a87cf042de4913b5" target="_blank" rel="noopener noreferrer">MidTermDev/lean-Solana-client at 496af745</a></p><p>The independent compiler was built from pinned C sources. The observation adapter calls the unmodified loader and interpreter. No gossip client or network transaction runs.</p></div></details><p><a href="/downloads/Lean_SVM_Check_Runtime_Matrix_2026-11-27.zip" download>Download the runtime comparison source package ↓</a></p></section>
</main></body></html>
'''
    (destination / 'runtime.html').write_text(document)
    return dict(cases=sum(len(r['results']) for r in reports.values()), positive=positive['passed'], output=str(destination / 'runtime.html'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, default=ROOT / 'evidence/runtime-matrix-496af74-v1')
    parser.add_argument('--destination', type=Path, default=ROOT / 'web/dist')
    args = parser.parse_args()
    print(json.dumps(render(args.evidence.resolve(), args.destination.resolve()), indent=2))
