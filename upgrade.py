#!/usr/bin/env python3
"""Compare two program binaries on identical signed local transactions and explicit expectations."""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import accounts
import check
import external
import lean_checker
from runtime_matrix import differences, integer, decode

FORMAT = "lean-svm-check/upgrade-v1"
OBSERVATION = {"code", "accounts", "runtime_error", "return_data"}
MAX_FILE = 10 * 1024 * 1024


def read_file(path, limit=MAX_FILE):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"expected bounded regular file: {path}")
    return path.read_bytes()


def key(value):
    external.byte_array(value, 32, "pubkey")
    if len(value) != 32:
        raise ValueError("pubkey must have 32 bytes")


def validate_account(a, observed=False):
    external.exact_keys(a, accounts.FIELDS, "account")
    if not accounts.identifier(a["id"]):
        raise ValueError("invalid account ID")
    key(a["address"])
    key(a["owner"])
    for flag in ("signer", "writable", "executable"):
        if type(a[flag]) is not bool:
            raise ValueError("account flag must be boolean")
    if a["executable"]:
        raise ValueError("executable accounts belong in the dependency registry")
    integer(
        a["lamports"],
        0 if observed else 1,
        2**64 - 1,
        "lamports",
    )
    external.byte_array(a["data"], 4096, "account data")
    if a["signer"] and a["address"] not in accounts.KEYS:
        raise ValueError("unsupported signer; use a public test key")


def validate_expected(e, initial):
    external.exact_keys(e, OBSERVATION, "expected outcome")
    if e["code"] is not None:
        integer(e["code"], 0, 2**64 - 1, "result code")
    error = e["runtime_error"]
    if error is not None and (
        not isinstance(error, str) or not 1 <= len(error) <= 1024
    ):
        raise ValueError("invalid runtime error")
    if (e["code"] == 0) != (error is None):
        raise ValueError("inconsistent code and error")
    after = e["accounts"]
    if not isinstance(after, list) or len(after) != len(initial):
        raise ValueError("incomplete account expectations")
    for before, a in zip(initial, after):
        validate_account(a, observed=True)
        if any(before[k] != a[k] for k in ("id", "address", "signer", "writable")):
            raise ValueError("account identity/order changed")
        if len(before["data"]) != len(a["data"]):
            raise ValueError("resizing is outside this contract")
    if error and initial != after:
        raise ValueError("failed transaction must roll back account state")
    ret = e["return_data"]
    if ret is not None:
        external.exact_keys(ret, {"program_id", "data"}, "return data")
        key(ret["program_id"])
        external.byte_array(ret["data"], 1024, "return data")
        if not ret["data"]:
            raise ValueError("empty return data must be null")


def validate_manifest(value):
    external.exact_keys(
        value, {"format", "program_id", "dependencies", "fixtures"}, "manifest"
    )
    if value["format"] != FORMAT:
        raise ValueError("unsupported upgrade format")
    key(value["program_id"])
    if not isinstance(value["dependencies"], list) or len(value["dependencies"]) > 8:
        raise ValueError("at most eight dependencies")
    programs = {tuple(value["program_id"])}
    for d in value["dependencies"]:
        external.exact_keys(d, {"address", "binary"}, "dependency")
        key(d["address"])
        if tuple(d["address"]) in programs:
            raise ValueError("duplicate program identity")
        programs.add(tuple(d["address"]))
        if not isinstance(d["binary"], str) or not d["binary"]:
            raise ValueError("missing dependency path")
    if (
        not isinstance(value["fixtures"], list)
        or not 1 <= len(value["fixtures"]) <= 256
    ):
        raise ValueError("expected 1..256 fixtures")
    ids = set()
    for f in value["fixtures"]:
        required = {"id", "data", "accounts", "program_accounts", "expected"}
        if (
            not isinstance(f, dict)
            or not required <= set(f)
            or set(f)
            - required
            - {"candidate_expected", "max_compute_increase", "max_compute_units"}
        ):
            raise ValueError("unexpected fixture fields")
        if not accounts.identifier(f["id"]) or f["id"] in ids:
            raise ValueError("invalid or duplicate fixture ID")
        ids.add(f["id"])
        external.byte_array(f["data"], 1024, "instruction")
        if not isinstance(f["accounts"], list) or len(f["accounts"]) > 32:
            raise ValueError("at most 32 data accounts")
        addresses = set()
        names = set()
        for a in f["accounts"]:
            validate_account(a)
            address = tuple(a["address"])
            if address in addresses or address in programs or a["id"] in names:
                raise ValueError("aliased account or program collision")
            addresses.add(address)
            names.add(a["id"])
        if (
            not isinstance(f["program_accounts"], list)
            or len(f["program_accounts"]) > 8
        ):
            raise ValueError("at most eight program accounts")
        for a in f["program_accounts"]:
            key(a)
            address = tuple(a)
            if (
                address not in programs
                or address in addresses
                or a == value["program_id"]
            ):
                raise ValueError("invalid program account")
            addresses.add(address)
        validate_expected(f["expected"], f["accounts"])
        if "candidate_expected" in f:
            validate_expected(f["candidate_expected"], f["accounts"])
        integer(
            f.get("max_compute_increase", 0), 0, 1_400_000, "compute increase budget"
        )
        integer(f.get("max_compute_units", 200_000), 1, 1_400_000, "compute limit")
    return value


def load_manifest(path):
    return validate_manifest(decode(read_file(path, 4 * 1024 * 1024)))


def project(row):
    return {k: row[k] for k in OBSERVATION}


def compare(manifest, baseline, candidate):
    ids = [f["id"] for f in manifest["fixtures"]]
    for rows in (baseline, candidate):
        if [r.get("id") for r in rows] != ids:
            raise ValueError("outcome IDs/order differ from fixtures")
        for f, r in zip(manifest["fixtures"], rows):
            external.exact_keys(
                r, OBSERVATION | {"id", "compute_units", "logs"}, "runtime observation"
            )
            validate_expected(project(r), f["accounts"])
            integer(r["compute_units"], 0, 1_400_000, "observed compute units")
            if not isinstance(r["logs"], list) or any(
                not isinstance(x, str) for x in r["logs"]
            ):
                raise ValueError("invalid logs")
    verdicts = lean_checker.check_cases("upgrade", [dict(
        id=f["id"], expected=f["expected"], candidate_expected=f.get("candidate_expected", f["expected"]),
        baseline=a, candidate=b, max_compute_increase=f.get("max_compute_increase", 0),
        max_compute_units=f.get("max_compute_units", 200_000))
        for f, a, b in zip(manifest["fixtures"], baseline, candidate)])
    results = []
    for f, a, b, verdict in zip(manifest["fixtures"], baseline, candidate, verdicts):
        expected_b = f.get("candidate_expected", f["expected"])
        diff = {
            name: d
            for name, d in (
                ("baseline_vs_expected", differences(project(a), f["expected"])),
                ("candidate_vs_expected", differences(project(b), expected_b)),
            )
            if d
        }
        delta = b["compute_units"] - a["compute_units"]
        results.append(
            dict(
                **verdict,
                differences=diff,
                baseline_vs_candidate=differences(project(a), project(b)),
                compute_units_delta=delta,
                max_compute_increase=f.get("max_compute_increase", 0),
                max_compute_units=f.get("max_compute_units", 200_000),
                intentional_behavior_change="candidate_expected" in f
                and expected_b != f["expected"],
                baseline=a,
                candidate=b,
            )
        )
    return results


def source_hashes():
    return check.source_hashes() | {
        p: check.digest(check.ROOT / p)
        for p in (
            "upgrade.py",
            "minimize.py",
            "runtime_matrix.py",
            "accounts.py",
            "external.py",
        )
    }


def verify_evidence(directory):
    directory = Path(directory).resolve()
    report = decode(read_file(directory / "report.json", 64 * 1024 * 1024))
    if (
        report.get("format") != FORMAT
        or report.get("runtime")
        != check.runtime_config(check.SBPF_V3_REVISION)["runtime"]
    ):
        raise ValueError("unsupported evidence runtime or format")
    artifacts = report.get("artifact_sha256")
    if not isinstance(artifacts, dict):
        raise ValueError("missing evidence checksums")
    manifest = load_manifest(directory / "manifest.json")
    required = {
        "manifest.json",
        "baseline.so",
        "candidate.so",
        "fixtures.jsonl",
        "baseline.jsonl",
        "candidate.jsonl",
    }
    required |= {f"dependency-{i}.so" for i in range(len(manifest["dependencies"]))}
    if set(artifacts) != required:
        raise ValueError("incomplete or unexpected evidence files")
    for name, digest in artifacts.items():
        if check.digest(directory / name) != digest:
            raise ValueError(f"evidence checksum mismatch: {name}")
        read_file(directory / name)
    for i, d in enumerate(manifest["dependencies"]):
        if d["binary"] != f"dependency-{i}.so":
            raise ValueError("noncanonical dependency path")
    inputs = [
        {k: f[k] for k in ("id", "data", "accounts", "program_accounts")}
        | {"program_id": manifest["program_id"]}
        for f in manifest["fixtures"]
    ]
    if [
        decode(l) for l in (directory / "fixtures.jsonl").read_text().splitlines()
    ] != inputs:
        raise ValueError("execution inputs differ from manifest")
    results = compare(
        manifest,
        *[
            [decode(l) for l in (directory / f"{name}.jsonl").read_text().splitlines()]
            for name in ("baseline", "candidate")
        ],
    )
    passed = sum(r["passed"] for r in results)
    if (
        results != report.get("results")
        or report.get("passed") != passed
        or report.get("failed") != len(results) - passed
        or report.get("fixture_count") != len(results)
        or report.get("status") != ("passed" if passed == len(results) else "failed")
    ):
        raise ValueError("report verdict disagrees with execution evidence")
    return report, manifest


def run(args, *, runner=None):
    manifest_path = Path(args.manifest).resolve()
    manifest = load_manifest(manifest_path)
    if args.case:
        selected = [f for f in manifest["fixtures"] if f["id"] == args.case]
        if not selected:
            raise ValueError("unknown case")
        manifest = manifest | {"fixtures": selected}
    baseline = read_file(args.baseline)
    candidate = read_file(args.candidate)
    for binary in (baseline, candidate):
        if (
            len(binary) < 64
            or binary[:6] != b"\x7fELF\x02\x01"
            or int.from_bytes(binary[48:52], "little") not in (0, 3)
        ):
            raise ValueError("expected an sBPF v0 or v3 ELF64 binary")
    deps = [
        read_file(manifest_path.parent / d["binary"]) for d in manifest["dependencies"]
    ]
    hashes = source_hashes()
    output = Path(args.output).resolve()
    if output.exists():
        raise ValueError("output must not exist")
    output.mkdir(parents=True)
    manifest = deepcopy(manifest)
    for i, (d, data) in enumerate(zip(manifest["dependencies"], deps)):
        d["binary"] = f"dependency-{i}.so"
        (output / d["binary"]).write_bytes(data)
    check.json_write(output / "manifest.json", manifest)
    (output / "baseline.so").write_bytes(baseline)
    (output / "candidate.so").write_bytes(candidate)
    inputs = [
        {k: f[k] for k in ("id", "data", "accounts", "program_accounts")}
        | {"program_id": manifest["program_id"]}
        for f in manifest["fixtures"]
    ]
    (output / "fixtures.jsonl").write_text(
        "".join(json.dumps(v) + "\n" for v in inputs)
    )
    if runner is None:
        runner = check.build_runner(check.SBPF_V3_REVISION, "program-runner", output)
    observations = {}
    for name in ("baseline", "candidate"):
        registry = [
            dict(address=manifest["program_id"], binary=str(output / f"{name}.so"))
        ]
        registry += [
            dict(address=d["address"], binary=str(output / d["binary"]))
            for d in manifest["dependencies"]
        ]
        check.json_write(output / f"{name}-programs.json", registry)
        observations[name] = check.evaluate(
            runner,
            [output / f"{name}-programs.json", output / "fixtures.jsonl"],
            output / f"{name}.jsonl",
            check.ROOT,
        )
    results = compare(manifest, observations["baseline"], observations["candidate"])
    passed = sum(r["passed"] for r in results)
    if hashes != source_hashes():
        raise RuntimeError("sources changed during execution")
    artifact_names = [
        "manifest.json",
        "baseline.so",
        "candidate.so",
        "fixtures.jsonl",
        "baseline.jsonl",
        "candidate.jsonl",
    ]
    artifact_names += [d["binary"] for d in manifest["dependencies"]]
    report = dict(
        format=FORMAT,
        verdict_engine=lean_checker.identity(),
        status="passed" if passed == len(results) else "failed",
        created_at=datetime.now(timezone.utc).isoformat(),
        runtime=check.runtime_config(check.SBPF_V3_REVISION)["runtime"],
        fixture_count=len(results),
        passed=passed,
        failed=len(results) - passed,
        source_sha256=hashes,
        runner_sha256=check.digest(runner),
        artifact_sha256={n: check.digest(output / n) for n in artifact_names},
        versions={"rust": check.capture(["rustc", "+1.97.1", "--version"], check.ROOT)},
        results=results,
        scope={
            "execution": "one signed transaction per fixture; fresh local VM for each binary",
            "fee_payer": "separate; excluded from state comparisons",
            "programs": "supplied sBPF v0/v3 binaries; dependencies fixed",
            "signers": "three public deterministic test keys; no private key input",
            "aliases": "rejected",
            "resizing": "unsupported",
            "onchain_upgrade": "not performed",
            "historical_mainnet_replay": "not performed",
            "proof_of_correctness": "not established",
        },
    )
    check.json_write(output / "report.json", report)
    failed = {r["id"] for r in results if not r["passed"]}
    if failed:
        check.json_write(
            output / "failures.json",
            manifest
            | {"fixtures": [f for f in manifest["fixtures"] if f["id"] in failed]},
        )
    lines = [
        "# Program upgrade comparison",
        "",
        f"Status: **{report['status']}**. {passed}/{len(results)} fixtures passed.",
        "",
        "| Fixture | Result | CU change | Reasons |",
        "| --- | --- | ---: | --- |",
    ]
    lines += [
        f"| {r['id']} | {'PASS' if r['passed'] else 'FAIL'} | {r['compute_units_delta']:+d} | {', '.join(r['reasons'])} |"
        for r in results
    ]
    lines += [
        "",
        "Replay a selected case from this directory:",
        "",
        "```sh",
        "python upgrade.py replay --input PATH_TO_THIS_DIRECTORY --case CASE_ID --output NEW_DIRECTORY",
        "```",
        "",
        "Results cover these inputs and this runtime configuration. No on-chain transaction is submitted.",
        "Checksums detect changed files; they do not authenticate who produced the evidence.",
    ]
    (output / "REPORT.md").write_text("\n".join(lines) + "\n")
    verify_evidence(output)
    print(
        f"{passed}/{len(results)} upgrade fixtures passed; {output / 'REPORT.md'}",
        flush=True,
    )
    return 0 if passed == len(results) else 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    runp = commands.add_parser("run")
    runp.add_argument("--manifest", required=True)
    runp.add_argument("--baseline", required=True)
    runp.add_argument("--candidate", required=True)
    runp.add_argument("--output", required=True)
    runp.add_argument("--case")
    replay = commands.add_parser("replay")
    replay.add_argument("--input", required=True)
    replay.add_argument("--case")
    replay.add_argument("--output", required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--input", required=True)
    reducep = commands.add_parser(
        "minimize", help="reduce one saved failure and independently replay it"
    )
    reducep.add_argument("--input", required=True)
    reducep.add_argument("--case", required=True)
    reducep.add_argument("--output", required=True)
    reducep.add_argument("--max-trials", type=int, default=128)
    verify_reduced = commands.add_parser("verify-reduction")
    verify_reduced.add_argument("--input", required=True)
    capturep = commands.add_parser(
        "capture", help="capture declared RPC state and programs for an offline upgrade"
    )
    capturep.add_argument("--request", required=True)
    capturep.add_argument("--candidate", required=True)
    capturep.add_argument("--output", required=True)
    source = capturep.add_mutually_exclusive_group()
    source.add_argument("--rpc-url-env", default="LEANTOOLKIT_RPC_URL")
    source.add_argument(
        "--rpc-recording", help="import recorded responses; not a live RPC capture"
    )
    capture_verify = commands.add_parser("verify-capture")
    capture_verify.add_argument("--input", required=True)
    args = p.parse_args()
    try:
        if args.command == "capture":
            from capture import capture

            return capture(args)
        if args.command == "verify-capture":
            from capture import verify_capture

            report = verify_capture(args.input)
            print(
                f"Consistent capture at slot {report['metadata']['capture_context']['slot']}; RPC origin not authenticated"
            )
            return 0
        if args.command == "verify-reduction":
            from minimize import verify_reduction

            report = verify_reduction(args.input)
            print(
                f"Consistent reduction: {report['status']}; execution origin not authenticated"
            )
            return 0
        if args.command == "minimize":
            from minimize import minimize

            return minimize(args)
        if args.command == "verify":
            report, _ = verify_evidence(args.input)
            print(
                f"Consistent evidence: {report['status']}; execution origin not authenticated"
            )
            return 0
        if args.command == "replay":
            verify_evidence(args.input)
            directory = Path(args.input).resolve()
            args.manifest = directory / "manifest.json"
            args.baseline = directory / "baseline.so"
            args.candidate = directory / "candidate.so"
        return run(args)
    except (
        OSError,
        ValueError,
        RuntimeError,
        TypeError,
        KeyError,
        subprocess.SubprocessError,
    ) as e:
        print(f"upgrade error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
