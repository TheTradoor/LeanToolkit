#!/usr/bin/env python3
"""Qualify the owned Lean compiler and standalone consumer; no external VM required."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def run(command, cwd=ROOT, expected=0, env=None):
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=240)
    if result.returncode != expected:
        raise RuntimeError(f'{command[0]} exited {result.returncode}, expected {expected}\n{result.stdout}\n{result.stderr}')
    return result.stdout


def qualify(output):
    output.mkdir(parents=True, exist_ok=False)
    for package in ('engine', 'compiler', 'apps/weighted-records'):
        log = run(['lake', 'build'], ROOT / package)
        (output / (package.replace('/', '-') + '-build.log')).write_text(log)
    compiler_tests = json.loads(run([str(ROOT / 'compiler/.lake/build/bin/compiler-tests')]))
    record_tests = json.loads(run([str(ROOT / 'apps/weighted-records/.lake/build/bin/records-tests')]))
    app = ROOT / 'apps/weighted-records/.lake/build/bin/weighted-records'
    engine = ROOT / 'engine/.lake/build/bin/lean-engine'
    artifact = output / 'compiled-records.elf'
    metadata = json.loads(run([str(app), 'compile', str(artifact)]))
    original = artifact.read_bytes()
    run([str(app), 'compile', str(artifact)], expected=2)
    assert artifact.read_bytes() == original
    controls = 1
    results = {}
    for name, expected in [('success', 0), ('failure', 1)]:
        source = 'batch-input.json' if name == 'success' else 'batch-failure-input.json'
        request = json.loads((ROOT / 'web/dist/downloads' / source).read_text())
        request['fuel'] = 10000
        request['trace_limit'] = 256
        path = output / f'compiled-records-{name}-input.json'
        path.write_text(json.dumps(request, indent=2) + '\n')
        result = json.loads(run([str(app), 'run', str(path)], expected=expected))
        loaded = json.loads(run([str(engine), 'run-elf', str(artifact), str(path)], expected=expected))
        assert result == loaded, 'compiled raw and ELF traces differ'
        (output / f'compiled-records-{name}-trace.json').write_text(json.dumps(result, indent=2) + '\n')
        results[name] = result
        if name == 'success':
            memory = bytes(result['memory'])
            assert [int.from_bytes(memory[i:i+8], 'little') for i in [40,72,104]] == [36,19,14]
            assert int.from_bytes(memory[8:16], 'little') == 69
        else:
            assert result['memory'] == request['memory'] and result['staged_memory'] != result['memory']
        controls += 1
    good = json.loads((output / 'compiled-records-success-input.json').read_text())
    invalid = [dict(good, unknown=True), dict(good, fuel=0), dict(good, fuel=100001),
               dict(good, trace_limit=257), dict(good, memory=[256]), dict(good, memory=[-1]),
               dict(good, memory=[0] * 65537), dict(good, writable='true'),
               dict(good, format='unknown')]
    for item in invalid:
        path = output / 'invalid.json'
        path.write_text(json.dumps(item))
        run([str(app), 'run', str(path)], expected=2)
        controls += 1
    for content in (b'\xff', b'{', b' ' * 1048577):
        path = output / 'invalid.json'
        path.write_bytes(content)
        run([str(app), 'run', str(path)], expected=2)
        controls += 1
    (output / 'invalid.json').unlink()
    run([str(app)], expected=2)
    run([str(app), 'run', str(output / 'does-not-exist.json')], expected=2)
    controls += 2
    # Build just the public Lake packages from fresh directories with no cached outputs.
    with tempfile.TemporaryDirectory(prefix='owned-compiler-') as directory:
        clean = Path(directory)
        for package in ('engine', 'compiler', 'apps/weighted-records'):
            shutil.copytree(ROOT / package, clean / package,
                            ignore=shutil.ignore_patterns('.lake', '*.bin', '*.elf'))
        log = run(['lake', 'build'], clean / 'apps/weighted-records')
        (output / 'clean-build.log').write_text(log)
        clean_app = clean / 'apps/weighted-records/.lake/build/bin/weighted-records'
        clean_artifact = clean / 'records.elf'
        env = dict(os.environ, PATH='/nonexistent')
        run([str(clean_app), 'compile', str(clean_artifact)], cwd=clean, env=env)
        assert clean_artifact.read_bytes() == original
        clean_result = json.loads(run([str(clean_app), 'run', str(output / 'compiled-records-success-input.json')], cwd=clean, env=env))
        assert clean_result == results['success']
    paths = []
    for package in ('engine', 'compiler', 'apps/weighted-records'):
        paths.extend(p for p in (ROOT / package).rglob('*') if p.is_file() and '.lake' not in p.parts
                     and (p.suffix in {'.lean','.toml','.json','.md'} or p.name == 'lean-toolchain'))
    paths.append(Path(__file__).resolve())
    hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}
    report = dict(format='lean-compiler/qualification-v1', status='pass',
                  lean_version=run(['lean','--version']).strip(), compiler=compiler_tests, application=record_tests,
                  cli_controls=controls, artifact=metadata, artifact_sha256=hashlib.sha256(original).hexdigest(),
                  standalone_clean_build=True, standalone_execution_path_empty=True,
                  source_sha256=hashes, compiler_equivalence_proof=False,
                  scope='Typed bounded embedded language in Lean, compiled to owned-engine sBPF V3. Not arbitrary Lean or Solana transaction compilation.')
    (output / 'report.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps({k:v for k,v in report.items() if k != 'source_sha256'}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    qualify(parser.parse_args().output.resolve())
