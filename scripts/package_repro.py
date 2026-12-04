#!/usr/bin/env python3
"""Build a deterministic source handoff ZIP without local caches or credentials."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = ('README.md', 'REPRODUCE.md', 'RELEASE_NOTES.md',
              'check.py', 'external.py', 'accounts.py', 'runtime_matrix.py', 'fixtures.py', 'portable.py', 'cpi.py', 'upgrade.py', 'minimize.py',
              'capture.py', 'lean_checker.py', 'lean-toolchain', 'rust-toolchain.toml',
              'checker/lakefile.toml', 'checker/lake-manifest.json', 'checker/lean-toolchain')
DIRECTORIES = ('scripts', 'tests', 'overlay', 'patches', 'proposals', 'examples', 'docs', 'contributions', 'adapters')
SUFFIXES = {'.py', '.lean', '.patch', '.json', '.md', '.log'}
PIN = '0b534f9df7dbb53c39579a1c89f827b26ae20e42'


def source_files(root):
    paths = [root / name for name in ROOT_FILES]
    paths += [root / 'runner/Cargo.toml', root / 'runner/Cargo.lock', root / 'runner/src/main.rs',
              root / '.github/workflows/conformance.yml']
    paths += list((root / 'runner/src/bin').glob('*.rs'))
    paths += [p for p in (root / 'runner-v3').glob('*') if p.is_file() and p.suffix in {'.toml', '.lock'}]
    paths += list((root / 'runner-v3/src').rglob('*.rs'))
    paths += list((root / '.github/workflows').glob('*.yml'))
    paths += list((root / 'checker').glob('*.lean'))
    paths += list((root / 'checker/LeanToolkit').glob('*.lean'))
    for name in DIRECTORIES:
        paths += [p for p in (root / name).rglob('*') if p.is_file() and p.suffix in SUFFIXES
                  and '__pycache__' not in p.parts]
    # Include the viewer only when its complete entrypoint is present.
    if (root / 'web/dist/index.html').is_file():
        paths += [p for p in (root / 'web/dist').rglob('*') if p.is_file()
                  and p.suffix in {'.html', '.css', '.js', '.svg', '.json', '.ttf', '.woff', '.woff2', '.md', '.log', '.txt', '.zip', '.elf'}]
        paths += [p for p in (root / 'web').glob('*') if p.is_file() and p.suffix in {'.json', '.md'}]
        paths += list((root / 'web/tests').glob('*.mjs'))
    for spec in ('transfer', 'cpi'):
        paths += [p for p in (root / 'specs' / spec).glob('*') if p.is_file() and p.name != 'build.log']
    for package in ('engine', 'compiler', 'apps/weighted-records'):
        paths += [p for p in (root / package).rglob('*') if p.is_file() and '.lake' not in p.parts
                  and (p.suffix in {'.lean', '.toml', '.json', '.md'} or p.name == 'lean-toolchain')]
    paths = sorted(set(paths))
    for path in paths:
        if path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent != root.parent):
            raise ValueError(f'symbolic links are not packaged: {path}')
    result = {}
    for path in paths:
        relative = path.relative_to(root).as_posix()
        result[relative] = path.read_bytes()
    return result


def build(output, root=ROOT):
    files = source_files(root)
    files['PACKAGE.json'] = (json.dumps(dict(
        format='lean-svm-check/reproduction-package-v1', upstream_revision=PIN,
        source_tree_sha256=hashlib.sha256(''.join(
            hashlib.sha256(data).hexdigest() + '  ' + name + '\n'
            for name, data in sorted(files.items())).encode()).hexdigest(),
        purpose='Reproducible developer evaluation; finite execution evidence, not an adoption claim.',
        command='python3 scripts/validate_v3.py --output evidence/first-run',
        engine_guide='engine/README.md',
        compiler_guide='compiler/README.md',
        compiler_command='cd apps/weighted-records && lake build && .lake/build/bin/weighted-records compile records.elf',
        engine_command='cd engine && lake build && .lake/build/bin/lean-engine example nested-counter nested-counter.bin && .lake/build/bin/lean-engine run nested-counter.bin examples/counter-input.json',
        viewer_included='web/dist/index.html' in files,
        historical_revision='dd409de0246dbf6ca132a1c615575f659d00e64c',
        account_command=f'python3 scripts/check_accounts.py --revision {PIN} --output evidence/account-run',
        runtime_matrix_guide='docs/RUNTIME_MATRIX_V3.md',
        runtime_matrix_source_lock='adapters/leansol-v3/source-lock.json',
        scope='Owned typed bounded Lean compiler and standalone weighted-record application on an independent 58-opcode Lean engine with bounded ELF loading, fixed stack and internal calls, plus supporting pinned sBPF v3 conformance, typed bounded CPI, and SPL Token/Pinocchio upgrade evaluation. Historical v0 tools remain available.'),
        indent=2, sort_keys=True) + '\n').encode()
    checksums = ''.join(hashlib.sha256(data).hexdigest() + '  ' + name + '\n'
                        for name, data in sorted(files.items()))
    files['SHA256SUMS'] = checksums.encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents silently replacing a handed-off archive.
    with output.open('xb') as handle:
        with zipfile.ZipFile(handle, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for name, data in sorted(files.items()):
                info = zipfile.ZipInfo('lean-svm-check/' + name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data, compresslevel=9)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError('ZIP CRC validation failed')
        if set(archive.namelist()) != {'lean-svm-check/' + name for name in files}:
            raise RuntimeError('ZIP file inventory mismatch')
        for name, data in files.items():
            if archive.read('lean-svm-check/' + name) != data:
                raise RuntimeError(f'ZIP bytes changed: {name}')
    return dict(files=len(files), sha256=hashlib.sha256(output.read_bytes()).hexdigest(), bytes=output.stat().st_size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.output.resolve()), indent=2))


if __name__ == '__main__':
    main()
