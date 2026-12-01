#!/usr/bin/env python3
"""Exercise a controlled RPC fixture service, real VMs, reduction and offline replay."""

import argparse
import base64
from contextlib import contextmanager
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capture
import check
import minimize
import upgrade


def rpc_account(data, owner, executable=False, lamports=50_000_000):
    return dict(
        data=[base64.b64encode(bytes(data)).decode(), "base64"],
        owner=owner,
        executable=executable,
        lamports=lamports,
        rentEpoch=0,
        space=len(data),
    )


def request_from_manifest(manifest):
    """Preserve supplied expectations; never infer them from an execution."""
    f = deepcopy(manifest["fixtures"][0])
    for name in ("expected", "candidate_expected"):
        if name not in f:
            continue
        for before, after in zip(f["accounts"], f[name]["accounts"]):
            patch = {"id": before["id"]}
            for field in ("data", "owner", "lamports"):
                if after[field] != before[field]:
                    patch[field] = (
                        capture.base58(after[field])
                        if field == "owner"
                        else after[field]
                    )
            after.clear()
            after.update(patch)
        if f[name]["return_data"]:
            f[name]["return_data"]["program_id"] = capture.base58(
                f[name]["return_data"]["program_id"]
            )
    f["accounts"] = [
        {k: a[k] for k in ("id", "signer", "writable")}
        | {"address": capture.base58(a["address"])}
        for a in f["accounts"]
    ]
    f["program_accounts"] = [capture.base58(a) for a in f["program_accounts"]]
    return dict(
        format=capture.REQUEST_FORMAT,
        program_id=capture.base58(manifest["program_id"]),
        dependencies=[capture.base58(d["address"]) for d in manifest["dependencies"]],
        commitment="finalized",
        fixture=f,
    )


def fixture_trace(manifest, binaries, *, legacy=False):
    """Synthetic RPC envelopes, backed by supplied real state/binaries in integration tests."""
    spec = request_from_manifest(manifest)
    programs = [spec["program_id"], *spec["dependencies"]]
    values, pointers = {}, []
    for index, (program, binary) in enumerate(zip(programs, binaries)):
        if legacy:
            values[program] = rpc_account(
                binary, "BPFLoader2111111111111111111111111111111111", True
            )
        else:
            pointer = capture.base58([200 + index] * 32)
            pointers.append(pointer)
            values[program] = rpc_account(
                (2).to_bytes(4, "little") + bytes(capture.address(pointer)),
                capture.LOADER,
                True,
            )
            values[pointer] = rpc_account(
                (3).to_bytes(4, "little")
                + (50).to_bytes(8, "little")
                + bytes(33)
                + binary,
                capture.LOADER,
            )
    for a in manifest["fixtures"][0]["accounts"]:
        values[capture.base58(a["address"])] = rpc_account(
            a["data"], capture.base58(a["owner"]), a["executable"], a["lamports"]
        )
    keys = [a["address"] for a in spec["fixture"]["accounts"]] + programs + pointers
    calls = [("getGenesisHash", [], capture.base58([100] * 32))]
    for addresses, minimum, slot in [(programs, 0, 100), (keys, 100, 101)]:
        calls.append(
            (
                "getMultipleAccounts",
                [
                    addresses,
                    dict(
                        encoding="base64",
                        commitment="finalized",
                        minContextSlot=minimum,
                    ),
                ],
                dict(
                    context=dict(slot=slot, apiVersion="fixture-service-not-a-cluster"),
                    value=[deepcopy(values[k]) for k in addresses],
                ),
            )
        )
    return spec, [
        dict(
            request=dict(jsonrpc="2.0", id=i, method=method, params=params),
            response=dict(jsonrpc="2.0", id=i, result=result),
        )
        for i, (method, params, result) in enumerate(calls, 1)
    ]


@contextmanager
def fixture_server(trace):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            value = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            index = len(requests)
            requests.append(value)
            if index >= len(trace) or value != trace[index]["request"]:
                self.send_error(400)
                return
            raw = json.dumps(trace[index]["response"]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/fixture", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def command(args, expected=0, env=None):
    result = subprocess.run(
        [sys.executable, str(check.ROOT / "upgrade.py"), *map(str, args)],
        cwd=check.ROOT,
        env=env,
        check=False,
        timeout=1800,
    )
    if result.returncode != expected:
        raise RuntimeError(
            f"capture command expected {expected}, got {result.returncode}"
        )


def validate_capture(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    _, original = upgrade.verify_evidence(source)
    output.mkdir(parents=True, exist_ok=False)
    spec, trace = fixture_trace(
        original,
        [
            (source / "baseline.so").read_bytes(),
            *[(source / d["binary"]).read_bytes() for d in original["dependencies"]],
        ],
    )
    check.json_write(output / "request.json", spec)
    with fixture_server(trace) as (url, requests):
        command(
            [
                "capture",
                "--request",
                output / "request.json",
                "--candidate",
                source / "candidate.so",
                "--output",
                output / "captured",
            ],
            env=os.environ | {"LEANTOOLKIT_RPC_URL": url + "?api-key=fixture-secret"},
        )
        if len(requests) != 3:
            raise RuntimeError("capture did not use the expected bounded RPC sequence")
    # The service is stopped before execution. No original source files are needed by replay.
    report = capture.verify_capture(output / "captured")
    if any(
        b"fixture-secret" in p.read_bytes() for p in (output / "captured").iterdir()
    ):
        raise RuntimeError("RPC URL credentials leaked into evidence")
    for name in ("baseline.so", "candidate.so"):
        if (source / name).read_bytes() != (output / "captured" / name).read_bytes():
            raise RuntimeError("captured binary differs")
    if upgrade.load_manifest(output / "captured/manifest.json") != original:
        raise RuntimeError("capture did not preserve the supplied fixture")
    command(
        [
            "run",
            "--manifest",
            output / "captured/manifest.json",
            "--baseline",
            output / "captured/baseline.so",
            "--candidate",
            output / "captured/candidate.so",
            "--output",
            output / "comparison",
        ],
        1,
    )
    original_report, _ = upgrade.verify_evidence(source)
    compared, _ = upgrade.verify_evidence(output / "comparison")
    if original_report["results"] != compared["results"]:
        raise RuntimeError("captured fixture observations differ")
    case = original["fixtures"][0]["id"]
    command(
        [
            "minimize",
            "--input",
            output / "comparison",
            "--case",
            case,
            "--output",
            output / "reduced",
        ]
    )
    reduced = minimize.verify_reduction(output / "reduced")
    if not reduced["reduced"]:
        raise RuntimeError("captured regression was not reduced")
    with tempfile.TemporaryDirectory() as tmp:
        isolated = Path(tmp) / "saved"
        shutil.copytree(output / "reduced/replay", isolated)
        command(
            ["replay", "--input", isolated, "--output", output / "offline-replay"],
            1,
            env=os.environ
            | {
                "CARGO_NET_OFFLINE": "true",
                "LEANTOOLKIT_RPC_URL": "http://127.0.0.1:1",
            },
        )
    if (
        upgrade.verify_evidence(output / "offline-replay")[0]["results"]
        != upgrade.verify_evidence(output / "reduced/replay")[0]["results"]
    ):
        raise RuntimeError("offline captured replay changed")
    result = dict(
        status="passed",
        source="controlled local RPC fixture service; not a public cluster",
        actual_program_execution=True,
        service_stopped_before_execution=True,
        unchanged_observations=True,
        offline_replay=True,
        endpoint_credentials_omitted=True,
        before=reduced["before"],
        after=reduced["after"],
        capture_sha256=check.digest(output / "captured/capture.json"),
        capture_context=report["metadata"]["capture_context"],
    )
    check.json_write(output / "validation.json", result)
    return result


def validate_dependency_capture(cpi_source, output):
    """Capture a real caller/callee pair and execute the fixed dependency offline."""
    from scripts.cpi_fixtures import manifest as cpi_manifest

    cpi_source, output = Path(cpi_source).resolve(), Path(output).resolve()
    provenance = json.loads((cpi_source / "report.json").read_text())
    for name in ("Caller.so", "Callee.so"):
        if check.digest(cpi_source / name) != provenance["artifact_sha256"][name]:
            raise ValueError("CPI program checksum differs from saved evidence")
    fixture = cpi_manifest()["fixtures"][0]
    fixture.pop("callee")
    fixture["program_accounts"] = [[10] * 32]
    fixture["expected"].update(runtime_error=None, return_data=None)
    # Retain exact balances outside the old synthetic 50M..1B window.
    for initial, expected, balance in zip(
        fixture["accounts"], fixture["expected"]["accounts"], (2_000_000, 2_000_000_000)
    ):
        initial["lamports"] = expected["lamports"] = balance
    manifest = dict(
        format=upgrade.FORMAT,
        program_id=[9] * 32,
        dependencies=[dict(address=[10] * 32, binary="dependency-0.so")],
        fixtures=[fixture],
    )
    spec, trace = fixture_trace(
        manifest,
        [(cpi_source / name).read_bytes() for name in ("Caller.so", "Callee.so")],
    )
    output.mkdir(parents=True, exist_ok=False)
    check.json_write(output / "request.json", spec)
    with fixture_server(trace) as (url, _):
        command(
            [
                "capture",
                "--request",
                output / "request.json",
                "--candidate",
                cpi_source / "Caller.so",
                "--output",
                output / "captured",
            ],
            env=os.environ | {"LEANTOOLKIT_RPC_URL": url},
        )
    capture.verify_capture(output / "captured")
    command(
        [
            "run",
            "--manifest",
            output / "captured/manifest.json",
            "--baseline",
            output / "captured/baseline.so",
            "--candidate",
            output / "captured/candidate.so",
            "--output",
            output / "comparison",
        ]
    )
    command(
        [
            "replay",
            "--input",
            output / "comparison",
            "--output",
            output / "offline-replay",
        ],
        env=os.environ
        | {"CARGO_NET_OFFLINE": "true", "LEANTOOLKIT_RPC_URL": "http://127.0.0.1:1"},
    )
    report, _ = upgrade.verify_evidence(output / "comparison")
    if (
        report["results"]
        != upgrade.verify_evidence(output / "offline-replay")[0]["results"]
    ):
        raise RuntimeError("dependency replay differs")
    dependency = output / "captured/dependency-0.so"
    if dependency.read_bytes() != (cpi_source / "Callee.so").read_bytes():
        raise RuntimeError("captured dependency bytes differ")
    result = dict(
        status="passed",
        source="controlled RPC fixture service; not a public cluster",
        actual_cpi_execution=True,
        unchanged_dependency=True,
        offline_replay=True,
        initial_lamports=[2_000_000, 2_000_000_000],
        dependency_sha256=check.digest(dependency),
    )
    check.json_write(output / "validation.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--cpi-evidence", type=Path)
    args = parser.parse_args()
    validate_capture(args.input, args.output)
    if args.cpi_evidence:
        validate_dependency_capture(args.cpi_evidence, args.output / "dependency")
