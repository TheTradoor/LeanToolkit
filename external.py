#!/usr/bin/env python3
"""Compare a developer-supplied Lean program with explicit fixture expectations."""
import argparse
import fcntl
import json
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timezone

import check

FORMAT = "lean-svm-check/external-v1"
MAX_MANIFEST = 512 * 1024
MAX_SOURCE = 128 * 1024
SUPPORTED_CODES = {0, 2 << 32, 3 << 32, 4 << 32, 5 << 32, 24 << 32}


def exact_keys(value, keys, label):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(f"{label}: expected exactly {', '.join(sorted(keys))}")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def byte_array(value, limit, label):
    if (not isinstance(value, list) or len(value) > limit or
            any(type(n) is not int or not 0 <= n <= 255 for n in value)):
        raise ValueError(f"{label}: expected at most {limit} bytes")


def load_manifest(path):
    path = Path(path).resolve()
    raw = path.read_bytes()
    if len(raw) > MAX_MANIFEST:
        raise ValueError("manifest exceeds 512 KiB")
    manifest = json.loads(raw, object_pairs_hook=unique_object,
                          parse_constant=lambda v: (_ for _ in ()).throw(ValueError(f"invalid JSON number: {v}")))
    exact_keys(manifest, {"format", "source", "entrypoint", "fixtures"}, "manifest")
    if manifest["format"] != FORMAT:
        raise ValueError("unsupported external fixture format")
    if manifest["source"] != "UserFixture.lean":
        raise ValueError("source must be UserFixture.lean beside the manifest")
    entry = manifest["entrypoint"]
    if not isinstance(entry, str) or not re.fullmatch(r"UserFixture\.[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*", entry):
        raise ValueError("entrypoint must be a qualified declaration in UserFixture")
    source = path.parent / "UserFixture.lean"
    if source.is_symlink() or source.resolve().parent != path.parent:
        raise ValueError("source must be a regular local file, not a symbolic link")
    source_bytes = source.read_bytes()
    if not source_bytes or len(source_bytes) > MAX_SOURCE:
        raise ValueError("source must contain 1..131072 bytes")
    source_bytes.decode("utf-8")
    fixtures = manifest["fixtures"]
    if not isinstance(fixtures, list) or not 1 <= len(fixtures) <= 256:
        raise ValueError("expected 1..256 fixtures")
    ids = set()
    for fixture in fixtures:
        exact_keys(fixture, {"id", "data", "state", "writable", "expected"}, "fixture")
        ident = fixture["id"]
        if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]{0,119}", ident) or ident in ids:
            raise ValueError("fixture IDs must be distinct, bounded ASCII identifiers")
        ids.add(ident)
        byte_array(fixture["data"], 136, f"{ident}.data")
        byte_array(fixture["state"], 64, f"{ident}.state")
        if type(fixture["writable"]) is not bool:
            raise ValueError(f"{ident}.writable must be boolean")
        expected = fixture["expected"]
        exact_keys(expected, {"code", "data", "lamports"}, f"{ident}.expected")
        if type(expected["code"]) is not int or expected["code"] not in SUPPORTED_CODES:
            raise ValueError(f"{ident}: unsupported expected error code")
        byte_array(expected["data"], 64, f"{ident}.expected.data")
        if len(expected["data"]) != len(fixture["state"]):
            raise ValueError(f"{ident}: account resizing is outside this runner's scope")
        if type(expected["lamports"]) is not int or expected["lamports"] != 2_000_000:
            raise ValueError(f"{ident}: expected lamports must remain 2000000")
        if expected["code"] and expected["data"] != fixture["state"]:
            raise ValueError(f"{ident}: failed transactions must preserve initial account data")
    return manifest, source_bytes


def compare(fixtures, model, runtime):
    ids = [f["id"] for f in fixtures]
    for label, outcomes in (("model", model), ("runtime", runtime)):
        if [row.get("id") for row in outcomes] != ids:
            raise ValueError(f"{label} outcomes must match every fixture exactly once and in order")
    rows = []
    for fixture, native, compiled in zip(fixtures, model, runtime):
        expected = fixture["expected"]
        reasons = []
        native_projection = {key: native[key] for key in expected}
        runtime_projection = {key: compiled[key] for key in expected}
        if native_projection != expected:
            reasons.append("model_vs_expected")
        if runtime_projection != expected:
            reasons.append("runtime_vs_expected")
        if native_projection != runtime_projection:
            reasons.append("model_vs_runtime")
        if compiled["owner_unchanged"] is not True or compiled["executable_unchanged"] is not True:
            reasons.append("account_metadata_changed")
        if compiled["code"] is None or (compiled["code"] == 0 and compiled["runtime_error"] is not None):
            reasons.append("unexpected_runtime_error")
        rows.append(dict(id=fixture["id"], passed=not reasons, reasons=reasons,
                         expected=expected, model=native, runtime=compiled))
    return rows


def adapter(entrypoint):
    source = (check.ROOT / "overlay/ConformanceMain.lean").read_text()
    dispatch = 'let entry := if kind == "memcmp" then Conformance.memcmpEntry else Conformance.arithmeticEntry'
    if source.count(dispatch) != 1 or source.count("import Conformance.Programs") != 1:
        raise RuntimeError("native adapter template changed; update the external adapter")
    return source.replace("import Conformance.Programs", "import UserFixture").replace(dispatch, f"let entry := {entrypoint}")


def run(args):
    manifest, source = load_manifest(args.manifest)
    input_hashes = check.source_hashes() | {"external.py": check.digest(__file__)}
    output = Path(args.output).resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError("output directory must be new or empty")
    patch = Path(args.compiler_patch).read_bytes() if args.compiler_patch else None
    if patch is not None and (not patch or len(patch) > MAX_SOURCE):
        raise ValueError("compiler patch must contain 1..131072 bytes")
    output.mkdir(parents=True, exist_ok=True)
    (output / "UserFixture.lean").write_bytes(source)
    check.json_write(output / "manifest.json", manifest)
    # The normal conformance checkout is untouched. A separate lock guards this checkout.
    check.WORK = check.ROOT / ".work/external"
    check.prepare(args.source, output, args.revision)
    model_correction = check.correct_model(args.revision, output)
    if patch is not None:
        patch_path = output / "compiler.patch"
        patch_path.write_bytes(patch)
        check.invoke(["git", "apply", "--check", str(patch_path)], check.WORK, output / "compiler-patch-check.log")
        check.invoke(["git", "apply", str(patch_path)], check.WORK, output / "compiler-patch-apply.log")
    try:
        (check.WORK / "UserFixture.lean").write_bytes(source)
        native_adapter = adapter(manifest["entrypoint"])
        (check.WORK / "ConformanceMain.lean").write_text(native_adapter)
        (output / "NativeAdapter.lean").write_text(native_adapter)
        with (check.WORK / "lakefile.toml").open("a") as lakefile:
            lakefile.write('\n[[lean_lib]]\nname = "UserFixture"\n')
        lean_version = check.capture(["lake", "env", "lean", "--version"], check.WORK)
        if "version 4.36.0," not in lean_version:
            raise RuntimeError(f"expected Lean 4.36.0, got {lean_version}")
        print(f"building {manifest['entrypoint']} at {args.revision}", flush=True)
        check.invoke(["lake", "build", "LeanSVM", "lean-svm", "UserFixture", "conformance-model"],
                     check.WORK, output / "lean-build.log")
        programs = output / "programs"
        programs.mkdir()
        # Reuse the pinned one-account runner's arithmetic slot for this single program.
        check.invoke(check.compile_command("UserFixture", manifest["entrypoint"],
                                           programs / "arithmetic.so", args.revision, dump=True),
                     check.WORK, output / "compile.log")
        check.verify_elf_target(programs / "arithmetic.so", args.revision)
        runner = check.build_runner(args.revision, "lean-svm-check-runner", output)
        fixtures_path = output / "fixtures.jsonl"
        fixtures_path.write_text("".join(json.dumps({key: f[key] for key in ("id", "data", "state", "writable")} |
                                {"kind": "arithmetic"}, separators=(",", ":")) + "\n" for f in manifest["fixtures"]))
        native = check.evaluate(check.WORK / ".lake/build/bin/conformance-model", [fixtures_path], output / "model.jsonl", check.WORK)
        runtime = check.evaluate(runner, [programs, fixtures_path], output / "runtime.jsonl", check.ROOT)
        rows = compare(manifest["fixtures"], native, runtime)
        if input_hashes != check.source_hashes() | {"external.py": check.digest(__file__)}:
            raise RuntimeError("tool sources changed during execution; rerun to produce reproducible evidence")
        passed = sum(row["passed"] for row in rows)
        report = dict(format=FORMAT, status="passed" if passed == len(rows) else "failed",
                      created_at=datetime.now(timezone.utc).isoformat(), upstream_revision=args.revision,
                      entrypoint=manifest["entrypoint"], fixture_count=len(rows), passed=passed,
                      failed=len(rows) - passed, oracle="fixture_author_expectations", target=check.runtime_config(args.revision)["target"],
                      runtime=check.runtime_config(args.revision)["runtime"],
                      compiler_patch_sha256=check.digest(output / "compiler.patch") if patch is not None else None,
                      model_correction=model_correction, source_sha256=input_hashes,
                      artifact_sha256={str(p.relative_to(output)): check.digest(p) for p in
                                      (output / "manifest.json", output / "UserFixture.lean", output / "NativeAdapter.lean",
                                       fixtures_path, programs / "arithmetic.so")}, runner_sha256=check.digest(runner),
                      versions=dict(lean=lean_version, rust=check.capture(["rustc", "+" + check.runtime_config(args.revision)["rust"], "--version"], check.ROOT),
                                    python=sys.version.split()[0]),
                      scope=dict(accounts=1, signer=False, initial_lamports=2_000_000,
                                 max_instruction_bytes=136, max_state_bytes=64, cpi="not_covered",
                                 resizing="not_covered", binary_refinement="not_established"), results=rows)
        check.json_write(output / "report.json", report)
        print(f"{passed}/{len(rows)} passed; report: {output / 'report.json'}", flush=True)
        return 0 if report["status"] == "passed" else 1
    finally:
        # Undo only the exact patch supplied by this invocation; retain logs and source snapshots.
        if patch is not None:
            check.invoke(["git", "apply", "--reverse", str(output / "compiler.patch")], check.WORK,
                         output / "compiler-patch-restore.log")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--revision", choices=check.SUPPORTED_REVISIONS, default=check.REVISION)
    parser.add_argument("--source", default=check.UPSTREAM)
    parser.add_argument("--compiler-patch", help="Optional local Git patch, recorded in the report")
    args = parser.parse_args()
    try:
        (check.ROOT / ".work").mkdir(exist_ok=True)
        with (check.ROOT / ".work/external.lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("another external run is using the managed checkout") from None
            return run(args)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
