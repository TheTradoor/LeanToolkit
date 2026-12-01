"""Transport and build management for the authoritative Lean verdict checker.

No comparison rules or fallback verdicts live here. Python still validates input
contracts, constructs expectations, runs VMs, and renders diagnostic differences.
"""
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
PACKAGE = ROOT / "checker"
BINARY = PACKAGE / ".lake/build/bin/lean-verdict"
STAMP = PACKAGE / ".lake/verified-build.json"
PROTOCOL = "leantoolkit/verdict-v1"
MAX_INPUT = 64 * 1024 * 1024
_verified = None


def source_paths():
    return sorted([ROOT / "lean_checker.py", PACKAGE / "lakefile.toml",
                   PACKAGE / "lake-manifest.json", PACKAGE / "lean-toolchain",
                   PACKAGE / "Main.lean", * (PACKAGE / "LeanToolkit").glob("*.lean")])


def source_hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in source_paths()}


def _binary_hash():
    return hashlib.sha256(BINARY.read_bytes()).hexdigest()


def ensure_checker(force=False):
    """Build with Lean 4.36.0 and audit proofs; reuse only this source/binary pair."""
    global _verified
    sources = source_hashes()
    if not force and _verified and _verified[0] == sources and BINARY.is_file():
        if BINARY.stat() == _verified[1]:
            return BINARY
    (ROOT / ".work").mkdir(exist_ok=True)
    with (ROOT / ".work/lean-checker.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            stamp = json.loads(STAMP.read_text())
        except (OSError, ValueError):
            stamp = {}
        if (not force and BINARY.is_file() and stamp.get("source_sha256") == sources
                and stamp.get("binary_sha256") == _binary_hash()):
            _verified = (sources, BINARY.stat())
            return BINARY
        try:
            version = subprocess.run(["lake", "env", "lean", "--version"], cwd=PACKAGE,
                                     text=True, capture_output=True, timeout=60, check=True)
            if "version 4.36.0," not in version.stdout:
                raise RuntimeError("the verdict checker requires Lean 4.36.0")
            print("Building and auditing the Lean verdict checker", file=sys.stderr, flush=True)
            build = subprocess.run(["lake", "build"], cwd=PACKAGE, text=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
            (ROOT / ".work/lean-checker-build.log").write_text(build.stdout)
            if build.returncode:
                raise RuntimeError("Lean checker build/proof audit failed; see .work/lean-checker-build.log")
            if source_hashes() != sources:
                raise RuntimeError("checker sources changed during the build")
            stamp = dict(protocol=PROTOCOL, lean=version.stdout.strip(), source_sha256=sources,
                         binary_sha256=_binary_hash())
            STAMP.write_text(json.dumps(stamp, indent=2) + "\n")
        except (OSError, subprocess.SubprocessError) as error:
            raise RuntimeError("Lean checker unavailable; install Lean 4.36.0 and run "
                               "python3 lean_checker.py build. No Python verdict fallback is used.") from error
        _verified = (sources, BINARY.stat())
        return BINARY


def check_cases(profile, cases):
    payload = json.dumps(dict(protocol=PROTOCOL, profile=profile, cases=cases),
                         allow_nan=False, separators=(",", ":"))
    if len(payload.encode()) > MAX_INPUT:
        raise ValueError("Lean checker request exceeds 64 MiB")
    binary = ensure_checker()
    try:
        result = subprocess.run([str(binary)], input=payload, text=True,
                                capture_output=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError("Lean verdict checker failed; no verdict was produced") from error
    if result.returncode:
        raise ValueError("Lean verdict checker rejected the request: " + result.stderr.strip()[:1000])
    try:
        response = json.loads(result.stdout)
        rows = response["results"]
        if (set(response) != {"protocol", "results"} or response["protocol"] != PROTOCOL
                or not isinstance(rows, list) or len(rows) != len(cases)):
            raise ValueError("invalid checker response")
        for case, row in zip(cases, rows):
            if (set(row) != {"id", "passed", "reasons"} or row["id"] != case["id"]
                    or type(row["passed"]) is not bool or not isinstance(row["reasons"], list)
                    or any(not isinstance(r, str) or not r for r in row["reasons"])
                    or row["passed"] != (not row["reasons"])):
                raise ValueError("invalid checker verdict")
        return rows
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError("invalid Lean checker response; no verdict was accepted") from error


def identity():
    ensure_checker()
    return dict(protocol=PROTOCOL, implementation="Lean 4.36.0",
                binary_sha256=_binary_hash(), source_sha256=source_hashes())


if __name__ == "__main__":
    if sys.argv[1:] != ["build"]:
        raise SystemExit("usage: python3 lean_checker.py build")
    try:
        print(ensure_checker(force=True))
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(2)
