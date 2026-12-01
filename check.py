#!/usr/bin/env python3
"""Reproduce and check a bounded Lean SVM conformance corpus."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

from fixtures import compare, corpus, projection, oracle, reduce_memcmp
from portable import export_report, load_portable

ROOT = Path(__file__).resolve().parent
UPSTREAM = "https://github.com/aeyakovenko/lean-svm.git"
REVISION = "29a39bbc88291bf2954b85514329bfade264b77f"
REGRESSION_REVISION = "3362ad7e9ee77a16002aa3b4e32886e3081de2e4"
LATEST_REVISION = "5e12d4a00f62edc2f6d0b8d72b154fc786dd64b7"
SCRATCH_FIXED_REVISION = "1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08"
ERROR_PROPAGATION_REVISION = "3b8be71ca38256d53f7887c7329eec2fb3b0a83c"
NATIVE_MEMCMP_REVISION = "dd409de0246dbf6ca132a1c615575f659d00e64c"
SBPF_V3_REVISION = "0b534f9df7dbb53c39579a1c89f827b26ae20e42"
NATIVE_MODEL_REVISIONS = (NATIVE_MEMCMP_REVISION, SBPF_V3_REVISION)
SUPPORTED_REVISIONS = (REVISION, REGRESSION_REVISION, LATEST_REVISION, SCRATCH_FIXED_REVISION,
                       ERROR_PROPAGATION_REVISION, *NATIVE_MODEL_REVISIONS)
WORK = ROOT / ".work" / "upstream"
PROOF_SCOPES = {
    "LeanSVM.SvmState.readU64_writeU64_same": "Read after writing the same modeled 64-bit address",
    "LeanSVM.Math.mulDiv64_div_zero": "Modeled division-by-zero rejection",
    "LeanSVM.Math.mulDiv64_fast_exact": "Modeled small-operand multiplication/division path",
    "Examples.Counter.counter_increment_adds_one": "Modeled counter increment under stated preconditions",
    "Examples.Counter.counter_increment_overflow_rejected": "Modeled counter overflow rejection",
    "Examples.Vault.vault_transfer_conserves_lamports": "Modeled lamport transfer with separation and arithmetic preconditions",
    "Examples.Vault.vault_rejects_insufficient_funds": "Modeled transfer rejection for insufficient funds",
    "LeanSVM.sysMemcmp_zero_length": "Zero-length comparison writes a zero result",
    "LeanSVM.sysMemcmp_self": "Comparing a modeled range to itself writes zero",
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def runtime_config(revision):
    if revision not in SUPPORTED_REVISIONS:
        raise ValueError("unsupported upstream revision")
    if revision == SBPF_V3_REVISION:
        return dict(target="sbpf-v3", manifest="runner-v3/Cargo.toml", rust="1.97.1",
                    runtime="LiteSVM 0.18.2 / Agave 4.3.2; default transaction checks")
    return dict(target="sbpf-v0", manifest="runner/Cargo.toml", rust="1.95.0",
                runtime="LiteSVM 0.11.0 / Agave 3.1.3; default transaction checks")


def compile_command(module, entrypoint, binary, revision, dump=False):
    runtime_config(revision)
    command = ["lake", "exe", "lean-svm", "build", module, entrypoint]
    if revision != SBPF_V3_REVISION:
        command += ["--sbpf", "v0"]
    if dump:
        command += ["--dump-asm"]
    return command + ["-o", str(binary)]


def build_runner(revision, name, output):
    config = runtime_config(revision)
    manifest = config["manifest"]
    cargo = ["cargo", "+" + config["rust"]]
    invoke([*cargo, "build", "--locked", "--release", "--manifest-path", manifest,
            "--bin", name], ROOT, output / "runner-build.log")
    metadata = json.loads(capture([*cargo, "metadata", "--locked", "--no-deps",
                                   "--format-version", "1", "--manifest-path", manifest], ROOT))
    return Path(metadata["target_directory"]) / "release" / name


def verify_elf_target(path, revision):
    data = Path(path).read_bytes()
    expected = 3 if runtime_config(revision)["target"] == "sbpf-v3" else 0
    if (len(data) < 64 or data[:6] != b"\x7fELF\x02\x01" or
            int.from_bytes(data[48:52], "little") != expected):
        raise ValueError(f"binary does not declare the required sBPF version {expected}")


def json_write(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def invoke(args, cwd, log, check=True):
    with Path(log).open("w") as output:
        result = subprocess.run(args, cwd=cwd, stdout=output, stderr=subprocess.STDOUT,
                                timeout=1200, check=False)
    if check and result.returncode:
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(map(str, args))}; see {log}")
    return result.returncode


def capture(args, cwd):
    return subprocess.check_output(args, cwd=cwd, text=True, stderr=subprocess.STDOUT,
                                   timeout=120).strip()


def prepare(source, output, revision=REVISION):
    if revision not in SUPPORTED_REVISIONS:
        raise ValueError("unsupported upstream revision")
    WORK.parent.mkdir(exist_ok=True)
    marker = WORK / ".lean-svm-check-owned"
    if WORK.is_symlink():
        raise RuntimeError("managed checkout must not be a symbolic link")
    fresh = not WORK.exists()
    if fresh:
        invoke(["git", "clone", "--no-checkout", "--", source, str(WORK)], ROOT,
               output / "clone.log")
        marker.write_text("lean-svm-check-managed-v1\n")
    if not marker.is_file() or marker.read_text().strip() not in (REVISION, "lean-svm-check-managed-v1"):
        raise RuntimeError("refusing to modify a checkout not created by this tool")
    tracked = ("lakefile.toml", "LeanSVM/Runtime.lean", "scripts/build-and-test.sh", "svm-runner/src/main.rs")
    # A --no-checkout clone has no worktree files to restore or compare yet.
    # Existing worktrees retain the unrelated-modification guard.
    if not fresh:
        for name in tracked:
            content = subprocess.check_output(["git", "show", f"HEAD:{name}"], cwd=WORK)
            (WORK / name).write_bytes(content)
        unexpected = capture(["git", "diff", "HEAD", "--name-only"], WORK)
        if unexpected:
            raise RuntimeError("managed checkout has unexpected tracked modifications; preserve or remove that checkout before rerunning")
    exists = subprocess.run(["git", "cat-file", "-e", f"{revision}^{{commit}}"], cwd=WORK,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    if not exists:
        invoke(["git", "fetch", "--", source, revision], WORK, output / "fetch.log")
    invoke(["git", "checkout", "--detach", revision], WORK, output / "checkout.log")
    for name in ("lakefile.toml", "LeanSVM/Runtime.lean", "scripts/build-and-test.sh", "svm-runner/src/main.rs"):
        content = subprocess.check_output(["git", "show", f"{revision}:{name}"], cwd=WORK)
        (WORK / name).write_bytes(content)
    for path in (ROOT / "overlay").rglob("*.lean"):
        target = WORK / path.relative_to(ROOT / "overlay")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    with (WORK / "lakefile.toml").open("a") as lakefile:
        lakefile.write('\n[[lean_lib]]\nname = "Conformance"\n\n[[lean_exe]]\n'
                       'name = "conformance-model"\nroot = "ConformanceMain"\n')
    apply_patch("0004-optional-rust-benchmarks-dd409de.patch" if revision in NATIVE_MODEL_REVISIONS
                else "0002-optional-rust-benchmarks.patch", output)


def correct_model(revision, output):
    """Keep the upstream model intact when its memcmp implementation is corrected."""
    if revision in NATIVE_MODEL_REVISIONS:
        return "upstream_native"
    apply_patch("0001-memcmp-model.patch", output)
    return "0001-memcmp-model.patch"


def apply_patch(name, output):
    patch = str(ROOT / "patches" / name)
    invoke(["git", "apply", "--check", patch], WORK, output / f"{name}.check.log")
    invoke(["git", "apply", patch], WORK, output / f"{name}.apply.log")


def proof_audit(output):
    log = output / "proof-audit.log"
    invoke(["lake", "env", "lean", "Conformance/ProofAudit.lean"], WORK, log)
    records = []
    for line in log.read_text().splitlines():
        if "PROOF_AUDIT_JSON=" in line:
            record = json.loads(line.split("PROOF_AUDIT_JSON=", 1)[1])
            record["scope"] = PROOF_SCOPES[record["theorem"]]
            record["status"] = "additional_axioms" if record["additional_axioms"] else "core_axioms_only"
            record["binary_refinement"] = "not_established"
            records.append(record)
    if len(records) not in (7, 9) or len({r["theorem"] for r in records}) != len(records):
        raise RuntimeError("incomplete or duplicate proof inventory")
    json_write(output / "proofs.json", records)
    return records


def evaluate(executable, arguments, output, cwd):
    with output.open("w") as stdout, output.with_suffix(".stderr.log").open("w") as stderr:
        subprocess.run([str(executable), *map(str, arguments)], cwd=cwd, stdout=stdout,
                       stderr=stderr, timeout=1200, check=True)
    return [json.loads(line) for line in output.read_text().splitlines() if line]


def reduce_counterexample(case, programs, runner, output):
    attempts = 0
    with tempfile.TemporaryDirectory(prefix="reduction-", dir=ROOT / ".work") as temp:
        temp = Path(temp)
        fixture = temp / "fixture.jsonl"
        def preserves_failure(candidate):
            nonlocal attempts
            attempts += 1
            fixture.write_text(json.dumps(candidate) + "\n")
            model = evaluate(WORK / ".lake/build/bin/conformance-model", [fixture], temp / "model.jsonl", WORK)[0]
            runtime = evaluate(runner, [programs, fixture], temp / "runtime.jsonl", ROOT)[0]
            return (model["code"] == runtime["code"] == 0 and model["data"][4:8] == [0] * 4
                    and runtime["data"][4:8] != [0] * 4 and projection(runtime) == oracle(candidate))
        reduced = reduce_memcmp(case, preserves_failure)
    fixture = output / "reduced-memcmp.jsonl"
    fixture.write_text(json.dumps(reduced, separators=(",", ":")) + "\n")
    model = evaluate(WORK / ".lake/build/bin/conformance-model", [fixture], output / "reduced-model.jsonl", WORK)
    runtime = evaluate(runner, [programs, fixture], output / "reduced-runtime.jsonl", ROOT)
    json_write(output / "reduced-result.json", compare([reduced], model, runtime))
    return dict(fixture=fixture.name, attempts=attempts, method="greedy length and byte reduction",
                scope="preserves equal-prefix misclassification; global minimality not claimed")


def check_mode(mode, cases, fixture_path, runner, output, revision=REVISION):
    output.mkdir()
    if mode == "fixed":
        apply_patch("0001-memcmp-model.patch", output)
    print(f"{mode}: building Lean source, proofs, and native evaluator", flush=True)
    invoke(["lake", "build", "LeanSVM", "Examples", "lean-svm", "Conformance", "conformance-model"],
           WORK, output / "lean-build.log")
    proofs = proof_audit(output)
    programs = output / "programs"
    programs.mkdir()
    for name, entry in (("memcmp", "memcmpEntry"), ("arithmetic", "arithmeticEntry")):
        invoke(compile_command("Conformance.Programs", f"Conformance.{entry}",
                               programs / f"{name}.so", revision), WORK, output / f"compile-{name}.log")
        verify_elf_target(programs / f"{name}.so", revision)
    # A compilation probe is kept separate from the supported execution corpus.
    probe_log = output / "ceiling-compile-probe.log"
    probe_exit = invoke(["lake", "exe", "lean-svm", "build", "Conformance.Programs",
                         "Conformance.ceilingProbe", "-o", str(programs / "ceiling-probe.so")],
                        WORK, probe_log, check=False)
    probe_text = probe_log.read_text()
    if probe_exit and "compile error (Conformance.ceilingProbe):" not in probe_text:
        raise RuntimeError("ceiling probe failed for an operational reason; inspect its log")
    compile_probe = dict(entrypoint="Conformance.ceilingProbe", exit_code=probe_exit,
                         status="unsupported_by_compiler" if probe_exit else "compiled_not_executed",
                         log=probe_log.name)
    print(f"{mode}: evaluating {len(cases)} fixtures in Lean and LiteSVM", flush=True)
    model = evaluate(WORK / ".lake/build/bin/conformance-model", [fixture_path],
                     output / "model.jsonl", WORK)
    runtime = evaluate(runner, [programs, fixture_path], output / "runtime.jsonl", ROOT)
    rows = compare(cases, model, runtime)
    failed = [row for row in rows if not row["passed"]]
    json_write(output / "results.json", rows)
    failing_ids = {row["id"] for row in failed}
    with (output / "failures.jsonl").open("w") as stream:
        for case in cases:
            if case["id"] in failing_ids:
                stream.write(json.dumps(case, separators=(",", ":")) + "\n")
    reduced = None
    if mode == "baseline" and "memcmp/equal-prefix" in failing_ids:
        reduced = reduce_counterexample(next(c for c in cases if c["id"] == "memcmp/equal-prefix"),
                                        programs, runner, output)
    summary = dict(mode=mode, total=len(rows), passed=len(rows) - len(failed), failed=len(failed),
                   failures=[dict(id=row["id"], reasons=row["reasons"]) for row in failed],
                   proofs=proofs, compilation_probe=compile_probe,
                   reduced_counterexample=reduced,
                   artifact_sha256={p.name: digest(p) for p in programs.glob("*.so")},
                   artifact_size_bytes={p.name: p.stat().st_size for p in programs.glob("*.so")},
                   runtime_model_sha256=digest(WORK / "LeanSVM/Runtime.lean"))
    json_write(output / "summary.json", summary)
    print(f"{mode}: {summary['passed']}/{len(rows)} fixtures passed; {len(failed)} failed", flush=True)
    return summary


def upstream_examples(output, revision=REVISION):
    print("running upstream runtime tests; Rust comparisons explicitly disabled", flush=True)
    examples = (("Noop", "noop"), ("Counter", "counter"), ("Vault", "vault"),
                ("HashCheck", "hashcheck"), ("Amm", "amm"), ("Lending", "lending"),
                ("DutchAuction", "dutch_auction"), ("BondingCurve", "bonding_curve"))
    if revision in NATIVE_MODEL_REVISIONS:
        examples += (("CompilerRegression", "compiler_regression"),)
    for module, filename in examples:
        invoke(["lake", "exe", "lean-svm", "build", f"Examples.{module}",
                f"Examples.{module}.entrypoint", "-o", f"build/{filename}.so"], WORK,
               output / f"example-compile-{filename}.log")
    log = output / "upstream-examples.log"
    invoke(["cargo", "+" + runtime_config(revision)["rust"], "run", "--locked", "--release", "--manifest-path", "svm-runner/Cargo.toml",
            "--", "--skip-rust-benchmarks"], WORK, log)
    expected = 10 if revision in NATIVE_MODEL_REVISIONS else 8
    if log.read_text().count("[PASS]") != expected:
        raise RuntimeError(f"upstream runner did not report all {expected} runtime test groups")
    return dict(status="passed", examples=8, runtime_test_groups=expected, rust_comparisons="not_run")


def source_hashes():
    paths = [ROOT / "check.py", ROOT / "fixtures.py", ROOT / "portable.py", ROOT / "runner/Cargo.toml",
             ROOT / "runner/Cargo.lock", ROOT / "runner/src/main.rs", ROOT / "rust-toolchain.toml"]
    paths += list((ROOT / "runner/src/bin").glob("*.rs"))
    paths += list((ROOT / "runner-v3").glob("Cargo.*"))
    paths += list((ROOT / "runner-v3").glob("rust-toolchain.toml"))
    paths += list((ROOT / "runner-v3/src").rglob("*.rs"))
    paths += list((ROOT / "overlay").rglob("*.lean")) + list((ROOT / "patches").glob("*.patch"))
    import lean_checker
    return lean_checker.source_hashes() | {str(path.relative_to(ROOT)): digest(path) for path in sorted(paths)}


def assess_runs(summaries, mode, strict):
    fixed = next((s for s in summaries if s["mode"] == "fixed"), None)
    baseline = next((s for s in summaries if s["mode"] == "baseline"), None)
    reproduced = baseline is not None and any(f["id"] == "memcmp/equal-prefix" and
                    "model_vs_runtime" in f["reasons"] for f in baseline["failures"])
    passed = (fixed["failed"] == 0 and (mode != "both" or reproduced)) if fixed else baseline["failed"] == 0
    if strict and any(p["additional_axioms"] for s in summaries for p in s["proofs"]):
        passed = False
    return passed, reproduced


def run(args):
    if args.revision in NATIVE_MODEL_REVISIONS and args.mode != "baseline":
        raise ValueError("this revision includes the upstream memcmp correction; use --mode baseline to test its unmodified model")
    input_hashes = source_hashes()
    output = Path(args.output).resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError("output directory must be new or empty; existing evidence will not be overwritten")
    output.mkdir(parents=True, exist_ok=True)
    for executable in ("git", "lake", "cargo"):
        if shutil.which(executable) is None:
            raise RuntimeError(f"missing executable: {executable}")
    prepare(args.source, output, args.revision)
    lean_version = capture(["lake", "env", "lean", "--version"], WORK)
    if "version 4.36.0," not in lean_version:
        raise RuntimeError(f"expected Lean 4.36.0, got: {lean_version}")
    cases = corpus(args.seed, args.random_cases)
    fixture_path = output / "fixtures.jsonl"
    fixture_path.write_text("".join(json.dumps(c, separators=(",", ":")) + "\n" for c in cases))
    print("building the pinned LiteSVM runner", flush=True)
    runner = build_runner(args.revision, "lean-svm-check-runner", output)
    modes = ("baseline", "fixed") if args.mode == "both" else (args.mode,)
    summaries = [check_mode(mode, cases, fixture_path, runner, output / mode, args.revision) for mode in modes]
    examples = upstream_examples(output, args.revision) if args.upstream_examples else dict(status="not_run")
    passed, reproduced = assess_runs(summaries, args.mode, args.strict_proof_dependencies)
    if source_hashes() != input_hashes:
        raise RuntimeError("tool sources changed during execution; rerun before treating the report as reproducible")
    import lean_checker
    report = dict(schema_version=1, status="passed" if passed else "failed", upstream_revision=args.revision,
                  verdict_engine=lean_checker.identity(),
                  created_at=datetime.now(timezone.utc).isoformat(), target=runtime_config(args.revision)["target"],
                  runtime=runtime_config(args.revision)["runtime"],
                  seed=args.seed, random_cases=args.random_cases, fixture_count=len(cases),
                  fixture_sha256=digest(fixture_path), baseline_counterexample_reproduced=reproduced,
                  strict_proof_dependencies=args.strict_proof_dependencies,
                  versions={"lean": lean_version,
                            "rust": capture(["rustc", "+" + runtime_config(args.revision)["rust"], "--version"], ROOT),
                            "cargo": capture(["cargo", "+" + runtime_config(args.revision)["rust"], "--version"], ROOT),
                            "python": sys.version.split()[0]},
                  source_sha256=input_hashes, runner_sha256=digest(runner), runs=summaries, upstream_examples=examples,
                  guarantees=dict(binary_refinement="not_established", compiler_correctness="not_established",
                                  general_cpi="unsupported", sha256_model="unsupported", full_clock_model="unsupported"))
    json_write(output / "report.json", report)
    lines = ["# Lean SVM Check execution report", "", f"Upstream: `{args.revision}`", "",
             "| Run | Fixtures | Passed | Failed |", "| --- | ---: | ---: | ---: |"]
    lines += [f"| {s['mode']} | {s['total']} | {s['passed']} | {s['failed']} |" for s in summaries]
    lines += ["", f"Baseline counterexample reproduced: {reproduced}.", "",
              "The ceiling helper is tracked as a separate compilation probe; see each run's summary and log.",
              "Proof dependency inventories include additional axioms where present. They are not silently approved.",
              "These are bounded execution comparisons, not universal compiler or binary correctness proofs.",
              "Full inputs, outcomes, build logs, proof inventories, and hashes are in the adjacent files."]
    (output / "REPORT.md").write_text("\n".join(lines) + "\n")
    export_report(output, output / "portable-report.json")
    print(f"report: {output / 'REPORT.md'}", flush=True)
    return 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    runner = commands.add_parser("run", help="Execute the supported fixture programs")
    runner.add_argument("--mode", choices=["baseline", "fixed", "both"], default="both")
    runner.add_argument("--output", required=True)
    runner.add_argument("--source", default=UPSTREAM, help="Git URL or local clone; revision is pinned")
    runner.add_argument("--revision", choices=SUPPORTED_REVISIONS, default=REVISION,
                        help="Pinned upstream revision; default is the passing reference revision")
    runner.add_argument("--seed", type=int, default=20261125)
    runner.add_argument("--random-cases", type=int, default=128)
    runner.add_argument("--upstream-examples", action="store_true")
    runner.add_argument("--strict-proof-dependencies", action="store_true")
    exporter = commands.add_parser("export", help="Package and validate an existing evidence directory")
    exporter.add_argument("--input", required=True)
    exporter.add_argument("--output", required=True)
    validator = commands.add_parser("validate", help="Check portable report structure and internal consistency")
    validator.add_argument("--input", required=True)
    args = parser.parse_args()
    if args.command == "run" and not 0 <= args.random_cases <= 10000:
        parser.error("--random-cases must be between 0 and 10000")
    if args.command == "run" and not -(2 ** 53 - 1) <= args.seed <= 2 ** 53 - 1:
        parser.error("--seed must fit the portable format's exact JSON integer range")
    try:
        if args.command == "export":
            print(export_report(args.input, args.output))
            return 0
        if args.command == "validate":
            payload = load_portable(args.input)
            print(f"Valid portable report: {payload['report']['fixture_count']} cases; integrity and consistency checked, execution origin not authenticated")
            return 0
        WORK.parent.mkdir(exist_ok=True)
        with (WORK.parent / "run.lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("another run is using the managed checkout") from None
            return run(args)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
