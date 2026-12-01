#!/usr/bin/env python3
"""Execute the bounded CPI pair with explicit expectations and a native callee specification."""

import argparse
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import shutil
import subprocess
import sys
import accounts
import check
import external
import lean_checker
from scripts.cpi_fixtures import FORMAT
from scripts.native_cpi_source import translate


def expected_observation(expected):
    code = expected["code"]
    names = {2: "InvalidArgument", 3: "InvalidInstructionData", 4: "InvalidAccountData",
             5: "AccountDataTooSmall", 7: "IncorrectProgramId", 8: "MissingRequiredSignature",
             11: "NotEnoughAccountKeys", 24: "ArithmeticOverflow"}
    error = (None if code == 0 else "PrivilegeEscalation" if code is None
             else names[code >> 32])
    return expected | dict(runtime_error=f"InstructionError(0, {error})" if error else None,
                           return_data=None)


def compare(fixtures, model, runtime):
    ids = [f["id"] for f in fixtures]
    for label, rows in (("model", model), ("runtime", runtime)):
        if [row.get("id") for row in rows] != ids:
            raise ValueError(f"{label} outcomes must match fixture ordering exactly")
    verdicts = lean_checker.check_cases("cpi", [dict(id=f["id"],
        expected=expected_observation(f["expected"]), model=m, runtime=r)
        for f, m, r in zip(fixtures, model, runtime)])
    return [dict(**v, expected=f["expected"], model=m, runtime=r)
            for f, m, r, v in zip(fixtures, model, runtime, verdicts)]


def load_manifest(path):
    raw = Path(path).read_bytes()
    if len(raw) > external.MAX_MANIFEST:
        raise ValueError("manifest exceeds 512 KiB")
    value = json.loads(
        raw,
        object_pairs_hook=external.unique_object,
        parse_constant=lambda x: (_ for _ in ()).throw(ValueError("non-finite number")),
    )
    external.exact_keys(value, {"format", "fixtures"}, "manifest")
    if value["format"] != FORMAT:
        raise ValueError("unsupported CPI format")
    if (
        not isinstance(value["fixtures"], list)
        or not 1 <= len(value["fixtures"]) <= 256
    ):
        raise ValueError("expected 1..256 fixtures")
    ids = set()
    for f in value["fixtures"]:
        external.exact_keys(
            f, {"id", "data", "accounts", "callee", "expected"}, "fixture"
        )
        if not accounts.identifier(f["id"]) or f["id"] in ids:
            raise ValueError("invalid or duplicate fixture ID")
        ids.add(f["id"])
        external.byte_array(f["data"], 136, "instruction")
        if f["callee"] not in ([10] * 32, [11] * 32):
            raise ValueError("unknown program identity")
        if not isinstance(f["accounts"], list) or len(f["accounts"]) != 2:
            raise ValueError("expected two accounts")
        for a in f["accounts"]:
            accounts.validate_account(a)
            if a["lamports"] < 50_000_000:
                raise ValueError("CPI runner requires 50000000 lamports per account")
        if (
            len({tuple(a["address"]) for a in f["accounts"]}) != 2
            or len({a["id"] for a in f["accounts"]}) != 2
        ):
            raise ValueError("aliased or duplicate account")
        e = f["expected"]
        external.exact_keys(e, {"code", "accounts"}, "expected")
        if e["code"] is not None and (
            type(e["code"]) is not int or e["code"] not in accounts.CODES
        ):
            raise ValueError("unsupported expected code")
        if not isinstance(e["accounts"], list) or len(e["accounts"]) != 2:
            raise ValueError("expected two output accounts")
        for before, after in zip(f["accounts"], e["accounts"]):
            accounts.validate_account(after)
            if any(before[k] != after[k] for k in accounts.FIELDS - {"data"}) or len(
                before["data"]
            ) != len(after["data"]):
                raise ValueError("metadata changes and resizing are unsupported")
        if e["code"] != 0 and e["accounts"] != f["accounts"]:
            raise ValueError("failure must roll back all data accounts")
    return value


def source_hashes():
    return check.source_hashes() | {
        p: check.digest(check.ROOT / p)
        for p in (
            "cpi.py",
            "accounts.py",
            "external.py",
            "scripts/cpi_fixtures.py",
            "scripts/native_cpi_source.py",
            "examples/cpi/Caller.lean",
            "examples/cpi/Callee.lean",
        )
    }


def run(args):
    manifest = load_manifest(args.manifest)
    if args.case:
        selected = [f for f in manifest["fixtures"] if f["id"] == args.case]
        if not selected:
            raise ValueError("unknown case")
        manifest = manifest | {"fixtures": selected}
    hashes = source_hashes()
    output = Path(args.output).resolve()
    if output.exists():
        raise ValueError("output must not exist")
    output.mkdir(parents=True)
    check.json_write(output / "manifest.json", manifest)
    check.WORK = check.ROOT / ".work/cpi"
    check.prepare(args.source, output, check.SBPF_V3_REVISION)
    for name in ("Caller", "Callee"):
        data = (check.ROOT / f"examples/cpi/{name}.lean").read_bytes()
        (check.WORK / f"{name}.lean").write_bytes(data)
        (output / f"{name}.lean").write_bytes(data)
    native = translate((check.ROOT / "examples/cpi/Caller.lean").read_text())
    (check.WORK / "NativeCaller.lean").write_text(native)
    (output / "NativeCaller.lean").write_text(native)
    for name in ("CpiMain", "CpiModel", "CpiNative"):
        shutil.copyfile(check.ROOT / f"overlay/{name}.lean", output / f"{name}.lean")
    with (check.WORK / "lakefile.toml").open("a") as f:
        f.write(
            '\n[[lean_lib]]\nname = "Caller"\n\n[[lean_lib]]\nname = "Callee"\n\n[[lean_lib]]\nname = "CpiModel"\n\n[[lean_lib]]\nname = "CpiNative"\n\n[[lean_lib]]\nname = "NativeCaller"\n\n[[lean_exe]]\nname = "cpi-model"\nroot = "CpiMain"\n'
        )
    print(
        "Building CPI caller, callee and independent native specification", flush=True
    )
    check.invoke(
        ["lake", "build", "LeanSVM", "lean-svm", "Caller", "Callee", "cpi-model"],
        check.WORK,
        output / "lean-build.log",
    )
    for name in ("Caller", "Callee"):
        binary = output / f"{name}.so"
        check.invoke(
            check.compile_command(
                name, f"{name}.entrypoint", binary, check.SBPF_V3_REVISION, True
            ),
            check.WORK,
            output / f"compile-{name}.log",
        )
        check.verify_elf_target(binary, check.SBPF_V3_REVISION)
    runner = check.build_runner(check.SBPF_V3_REVISION, "program-runner", output)
    native_inputs = [
        {k: f[k] for k in ("id", "data", "accounts", "callee")}
        for f in manifest["fixtures"]
    ]
    runtime_inputs = [
        {k: f[k] for k in ("id", "data", "accounts")}
        | {"program_id": [9] * 32, "program_accounts": [f["callee"]]}
        for f in manifest["fixtures"]
    ]
    for name, values in (
        ("native-input", native_inputs),
        ("runtime-input", runtime_inputs),
    ):
        (output / f"{name}.jsonl").write_text(
            "".join(json.dumps(v) + "\n" for v in values)
        )
    registry = [
        {"address": [n] * 32, "binary": str(output / (name + ".so"))}
        for n, name in ((9, "Caller"), (10, "Callee"), (11, "Callee"))
    ]
    check.json_write(output / "programs.json", registry)
    model = check.evaluate(
        check.WORK / ".lake/build/bin/cpi-model",
        [output / "native-input.jsonl"],
        output / "model.jsonl",
        check.WORK,
    )
    runtime = check.evaluate(
        runner,
        [output / "programs.json", output / "runtime-input.jsonl"],
        output / "runtime.jsonl",
        check.ROOT,
    )
    rows = compare(manifest["fixtures"], model, runtime)
    if hashes != source_hashes():
        raise RuntimeError("sources changed during execution")
    passed = sum(r["passed"] for r in rows)
    artifacts = [
        "manifest.json",
        "Caller.lean",
        "Callee.lean",
        "Caller.so",
        "Callee.so",
        "CpiMain.lean",
        "CpiModel.lean",
        "CpiNative.lean",
        "NativeCaller.lean",
        "native-input.jsonl",
        "runtime-input.jsonl",
        "programs.json",
        "model.jsonl",
        "runtime.jsonl",
    ]
    report = dict(
        format=FORMAT,
        comparison_profile="cpi",
        verdict_engine=lean_checker.identity(),
        status="passed" if passed == len(rows) else "failed",
        created_at=datetime.now(timezone.utc).isoformat(),
        upstream_revision=check.SBPF_V3_REVISION,
        target="sbpf-v3",
        runtime=check.runtime_config(check.SBPF_V3_REVISION)["runtime"],
        fixture_count=len(rows),
        passed=passed,
        failed=len(rows) - passed,
        results=rows,
        source_sha256=hashes,
        artifact_sha256={p: check.digest(output / p) for p in artifacts},
        runner_sha256=check.digest(runner),
        native_model_sha256=check.digest(check.WORK / ".lake/build/bin/cpi-model"),
        versions={
            "lean": check.capture(["lake", "env", "lean", "--version"], check.WORK),
            "rust": check.capture(["rustc", "+1.97.1", "--version"], check.ROOT),
        },
        scope={
            "programs": "fixed caller and callee; real loader and signed transactions",
            "data_accounts": 2,
            "native_callee": "independent bounded specification; no fixture expectations read",
            "privilege_faults": "typed native fault aborts at invocation; distinct from program return codes",
            "seeds": "unsupported",
            "nested_cpi": "unsupported",
            "aliases": "rejected",
            "resizing": "unsupported",
        },
    )
    check.json_write(output / "report.json", report)
    print(
        f"{passed}/{len(rows)} CPI cases passed; {output / 'report.json'}", flush=True
    )
    return 0 if passed == len(rows) else 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--source", default=check.UPSTREAM)
    p.add_argument("--case")
    args = p.parse_args()
    try:
        (check.ROOT / ".work").mkdir(exist_ok=True)
        with (check.ROOT / ".work/cpi.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return run(args)
    except (
        OSError,
        ValueError,
        RuntimeError,
        TypeError,
        KeyError,
        subprocess.SubprocessError,
    ) as e:
        print(f"CPI error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
