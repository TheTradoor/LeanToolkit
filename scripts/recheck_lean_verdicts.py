#!/usr/bin/env python3
"""Recheck recorded observations with Lean; this does not rerun a VM or add coverage."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import lean_checker
import cpi


def requests(report, read, parent):
    fmt = report.get('format')
    if 'runs' in report and report.get('schema_version') == 1:
        for run in report['runs']:
            rows = json.loads(read(str(parent / run['mode'] / 'results.json')))
            yield 'builtin', rows, [dict(id=r['id'], expected=r['expected'], model=r['model'], runtime=r['runtime']) for r in rows]
    elif fmt in ('lean-svm-check/external-v1', 'lean-svm-check/accounts-v1', 'lean-svm-check/cpi-v1'):
        rows = report['results']
        typed = fmt == 'lean-svm-check/cpi-v1' and report.get('comparison_profile') == 'cpi'
        yield ('cpi' if typed else 'external' if fmt == 'lean-svm-check/external-v1' else 'accounts'), rows, [
            dict(id=r['id'], expected=cpi.expected_observation(r['expected']) if typed else r['expected'],
                 model=r['model'], runtime=r['runtime']) for r in rows]
    elif fmt == 'lean-svm-check/runtime-matrix-v1':
        rows = report['results']
        yield 'matrix', rows, [dict(id=r['id'], expected=r['expected'],
            model=r['observations']['native_model'], runtime=r['observations']['litesvm'],
            independent=r['observations']['leansol'], require_cu_match=report['require_cu_match']) for r in rows]
    elif fmt == 'lean-svm-check/upgrade-v1':
        manifest = json.loads(read(str(parent / 'manifest.json')))
        rows = report['results']
        if [f['id'] for f in manifest['fixtures']] != [r['id'] for r in rows]:
            raise ValueError('recorded fixture/result IDs differ')
        yield 'upgrade', rows, [dict(id=r['id'], expected=f['expected'],
            candidate_expected=f.get('candidate_expected', f['expected']),
            baseline=r['baseline'], candidate=r['candidate'],
            max_compute_increase=f.get('max_compute_increase', 0),
            max_compute_units=f.get('max_compute_units', 200000))
            for f, r in zip(manifest['fixtures'], rows)]


def run():
    binary = lean_checker.ensure_checker()
    audit = subprocess.run(['lake', 'env', 'lean', 'LeanToolkit/Audit.lean'], cwd=lean_checker.PACKAGE,
                           text=True, capture_output=True, timeout=120, check=True)
    proofs = [json.loads(line.split('CHECKER_PROOF_JSON=', 1)[1]) for line in audit.stdout.splitlines()
              if 'CHECKER_PROOF_JSON=' in line]
    if len(proofs) != 13 or any(set(p['axioms']) - {'propext', 'Quot.sound', 'Classical.choice'} for p in proofs):
        raise RuntimeError('incomplete proof audit')
    groups, seen = [], set()

    def evaluate(name, data, read, parent):
        for profile, rows, cases in requests(json.loads(data), read, parent):
            expected = [{k: r[k] for k in ('id', 'passed', 'reasons')} for r in rows]
            digest = hashlib.sha256(json.dumps([profile, cases, expected], sort_keys=True).encode()).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            try:
                actual = lean_checker.check_cases(profile, cases)
            except (ValueError, RuntimeError) as error:
                raise RuntimeError(f'{name} ({profile}): {error}') from error
            if actual != expected:
                different = [a['id'] for a, b in zip(actual, expected) if a != b]
                raise RuntimeError(f'Lean/recorded verdict mismatch: {name}: {different[:10]}')
            groups.append(dict(source=name, profile=profile, cases=len(rows),
                               passed=sum(r['passed'] for r in actual), failed=sum(not r['passed'] for r in actual),
                               request_and_verdict_sha256=digest,
                               recorded_report_sha256=hashlib.sha256(data).hexdigest()))

    for path in sorted((ROOT / 'evidence').rglob('report.json')):
        evaluate(str(path.relative_to(ROOT)), path.read_bytes(), lambda n: (ROOT / n).read_bytes(),
                 PurePosixPath(path.parent.relative_to(ROOT)))
    for path in sorted((ROOT / 'web/dist/downloads').glob('*.zip')):
        with zipfile.ZipFile(path) as archive:
            for name in sorted(archive.namelist()):
                if PurePosixPath(name).name == 'report.json':
                    evaluate(f'{path.relative_to(ROOT)}!{name}', archive.read(name), archive.read,
                             PurePosixPath(name).parent)
    if not {'builtin', 'external', 'accounts', 'matrix', 'upgrade'} <= {r['profile'] for r in groups}:
        raise RuntimeError('recordings did not exercise every historical checker profile')
    return dict(format='leantoolkit/lean-checker-validation-v1', status='passed',
                created_at=datetime.now(timezone.utc).isoformat(),
                scope='Recorded observation/verdict parity, including known failures. No fresh VM execution; not unique program coverage.',
                source_sha256=lean_checker.source_hashes(), binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
                kernel_proof_audit=proofs, groups=len(groups), cases=sum(r['cases'] for r in groups),
                passed=sum(r['passed'] for r in groups), failed=sum(r['failed'] for r in groups),
                verdict_differences=0, recordings=groups)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError('output must not exist')
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(f"{result['cases']} recorded outcomes; {result['failed']} known failures retained; "
          f"13 kernel-checked properties; no historical verdict differences. {args.output}")


if __name__ == '__main__':
    main()
