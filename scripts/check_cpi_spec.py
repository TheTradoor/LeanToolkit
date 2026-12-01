#!/usr/bin/env python3
"""Reproduce a bounded Lean CPI contract against freshly executed sBPF v3 programs."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import check
import cpi
import upgrade
from scripts.cpi_fixtures import account, case, controls, manifest, MAX, FORMAT
from scripts.diagnose_fault_cu import invoke

PACKAGE = ROOT / "specs/cpi"
ERRORS = {2: "InvalidArgument", 3: "InvalidInstructionData", 4: "InvalidAccountData",
          5: "AccountDataTooSmall", 7: "IncorrectProgramId",
          8: "MissingRequiredSignature", 24: "ArithmeticOverflow"}


def error_for(code):
    if code == 0:
        return None
    label = "PrivilegeEscalation" if code is None else ERRORS[code >> 32]
    return f"InstructionError(0, {label})"


def fixtures():
    values = manifest()["fixtures"] + controls()[1]["fixtures"]
    # Explicit expected outcomes, independent of the executable Lean model.
    for op in range(8):
        for signer in (False, True):
            for writable in (False, True):
                code = (None if (op == 4 and not signer) or (op == 5 and not writable)
                        else 4 if not writable or op == 6 else 8 if not signer
                        else 2 if op in (1, 2, 3) else 0)
                values.append(case(f"grid/{op}/{int(signer)}/{int(writable)}",
                    [account(1, 40, signer=signer), account(2, 10, writable=writable)],
                    op=op, code=code, balances=[42, 15] if code == 0 else None))
    for n, (caller, callee, amount, code) in enumerate([
        (0, 0, 0, 0), (0, 0, MAX, 0), (MAX-2, 0, MAX, 0),
        (MAX-1, 0, 0, 24), (MAX, 0, 0, 24), (0, MAX, 0, 0), (0, MAX, 1, 24),
    ]):
        values.append(case(f"boundary/{n}", [account(1, caller), account(2, callee)],
            amount=amount, code=code,
            balances=[caller+2, callee+amount] if code == 0 else None))
    a, b = account(1, 40), account(2, 10)
    values += [
        case("order/invalid-before-privilege", [a | {"signer": False}, b], data=[4], code=3),
        case("order/owner-before-privilege", [a | {"signer": False, "owner": [7]*32}, b], op=4, code=7),
        case("order/overflow-before-privilege", [account(1, MAX, signer=False), b], op=4, code=24),
        case("order/privilege-before-callee-owner", [a | {"signer": False}, b | {"owner": [7]*32}], op=4, code=None),
        case("layout/exact-40", [a | {"data": a["data"][:40]}, b | {"data": b["data"][:40]}], balances=[42,15]),
        case("layout/preserve-64", [a | {"data": a["data"]+[19]*22}, b | {"data": b["data"]+[37]*22}], balances=[42,15]),
    ]
    return values


def project(f):
    a, b = f["accounts"]
    data = f["data"]
    return dict(caller=int.from_bytes(bytes(a["data"][32:40]), "little"),
        callee=int.from_bytes(bytes(b["data"][32:40]), "little"),
        amount=int.from_bytes(bytes(data[1:9]), "little"), op=data[0] if data else 0,
        instructionValid=len(data) == 9, callerOwner=a["owner"] == [9]*32,
        callerWritable=a["writable"], callerSize=len(a["data"]),
        calleeIdentity=f["callee"] == [10]*32, calleeOwner=b["owner"] == [10]*32,
        calleeWritable=b["writable"], calleeSize=len(b["data"]), signer=a["signer"],
        authority=b["data"][:32] == a["address"])


def run_json(binary, value):
    result = subprocess.run([str(binary)], input=json.dumps(value), text=True,
        capture_output=True, check=True, timeout=60)
    return json.loads(result.stdout)


def verify_build(source):
    report = json.loads((source / "report.json").read_text())
    if (report["status"] != "passed" or report["failed"] != 0 or
            report["upstream_revision"] != check.SBPF_V3_REVISION or report["target"] != "sbpf-v3"):
        raise ValueError("requires a passing pinned v3 CPI build")
    if report["source_sha256"] != cpi.source_hashes():
        raise ValueError("CPI build source differs from this checkout")
    for name in ("Caller", "Callee"):
        for suffix in (".lean", ".so"):
            filename = name + suffix
            if check.digest(source / filename) != report["artifact_sha256"][filename]:
                raise ValueError(f"CPI artifact changed: {filename}")
        if (source / (name + ".lean")).read_bytes() != (ROOT / "examples/cpi" / (name + ".lean")).read_bytes():
            raise ValueError("compiled CPI source differs")
        check.verify_elf_target(source / (name + ".so"), check.SBPF_V3_REVISION)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cpi-evidence", type=Path, help="Reuse a verified cpi.py build; execute every case again")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    source = args.cpi_evidence.resolve() if args.cpi_evidence else out / "compiled"
    if not args.cpi_evidence:
        subprocess.run([sys.executable, str(ROOT/"cpi.py"), "--manifest",
            str(ROOT/"examples/cpi/manifest.json"), "--output", str(source)],
            cwd=ROOT, check=True, timeout=1800)
    provenance = verify_build(source)
    version = invoke(["lake", "env", "lean", "--version"], PACKAGE)
    if "version 4.36.0," not in version:
        raise RuntimeError("Lean 4.36.0 required")
    (out/"proof-build.log").write_text(invoke(["lake", "build"], PACKAGE))
    audit = invoke(["lake", "env", "lean", "Audit.lean"], PACKAGE)
    if audit.count("CPI_PROOF=") != 12:
        raise RuntimeError("incomplete CPI proof audit")
    (out/"proof-audit.log").write_text(audit)
    spec, compare = (PACKAGE/".lake/build/bin"/name for name in ("cpi-spec", "cpi-compare"))
    values = fixtures()
    (out/"manifest.json").write_text(json.dumps(dict(format=FORMAT, fixtures=values), separators=(",", ":"))+"\n")
    cpi.load_manifest(out/"manifest.json")
    models, inputs = [], []
    for f in values:
        params = project(f)
        transition = run_json(spec, params)
        after = deepcopy(f["accounts"])
        # Failed transactions must preserve even short account buffers byte-for-byte.
        for a, name in zip(after, ("caller", "callee")):
            if len(a["data"]) >= 40:
                a["data"][32:40] = list(transition[name].to_bytes(8, "little"))
            elif transition[name] != params[name]:
                raise ValueError("model changed a short account buffer")
        models.append(dict(code=transition["code"], accounts=after,
            runtime_error=transition["runtime_error"], return_data=None))
        inputs.append(params)
    for name in ("Caller", "Callee"):
        shutil.copyfile(source/(name+".so"), out/(name+".so"))
    check.json_write(out/"programs.json", [dict(address=[n]*32, binary=str(out/(name+".so")))
        for n, name in ((9,"Caller"),(10,"Callee"),(11,"Callee"))])
    runtime_inputs = [{k:f[k] for k in ("id", "data", "accounts")} |
        dict(program_id=[9]*32, program_accounts=[f["callee"]]) for f in values]
    for name, rows in (("runtime-input", runtime_inputs), ("spec-input", inputs), ("model", models)):
        (out/(name+".jsonl")).write_text("".join(json.dumps(row)+"\n" for row in rows))
    invoke(["cargo", "+1.97.1", "build", "--locked", "--release", "--manifest-path",
        ROOT/"runner-v3/Cargo.toml", "--bin", "program-runner"])
    runner = ROOT/"runner-v3/target/release/program-runner"
    raw = invoke([runner, out/"programs.json", out/"runtime-input.jsonl"])
    (out/"runtime.jsonl").write_text(raw)
    runtime = [json.loads(line) for line in raw.splitlines()]
    if [r["id"] for r in runtime] != [f["id"] for f in values]:
        raise ValueError("missing, extra or reordered runtime cases")
    cases = []
    for f, m, r in zip(values, models, runtime):
        expected = f["expected"] | dict(runtime_error=error_for(f["expected"]["code"]), return_data=None)
        observed = {k:r[k] for k in ("code", "accounts", "runtime_error", "return_data")}
        for o in (expected, m, observed):
            upgrade.validate_expected(o, f["accounts"])
        cases.append(dict(expected=expected, model=m, runtime=observed))
    verdicts = run_json(compare, cases)
    if len(verdicts) != len(values) or not all(v is True for v in verdicts):
        failed = [f["id"] for f, v in zip(values, verdicts) if v is not True]
        raise RuntimeError(f"CPI observation mismatch: {failed}")
    # Exercise the byte-level native caller too, including outer-check precedence.
    native_input = out / "native-input.jsonl"
    native_input.write_text("".join(json.dumps({k:f[k] for k in ("id", "data", "accounts", "callee")})+"\n" for f in values))
    native_binary = ROOT / ".work/cpi/.lake/build/bin/cpi-model"
    if check.digest(native_binary) != provenance["native_model_sha256"]:
        raise ValueError("native CPI binary differs from the verified build; rebuild cpi.py")
    native_raw = invoke([native_binary, native_input])
    (out / "native.jsonl").write_text(native_raw)
    native = [json.loads(line) for line in native_raw.splitlines()]
    native_verdicts = cpi.compare(values, native, runtime)
    if not all(r["passed"] for r in native_verdicts):
        raise RuntimeError("typed native CPI adapter differs from explicit expectations")
    # Deliberate corruptions reach the Lean comparator, not a Python equality verdict.
    controls_to_check = []
    for name, field, value in (("data", "data", [1]), ("owner", "owner", [7]*32),
        ("lamports", "lamports", 1), ("signer", "signer", False),
        ("writable", "writable", False), ("executable", "executable", True),
        ("address", "address", [6]*32), ("identity", "id", "wrong")):
        bad = deepcopy(cases[0]); bad["runtime"]["accounts"][1][field] = value
        if field == "signer": bad["runtime"]["accounts"][0][field] = False
        controls_to_check.append((f"runtime-{name}", bad))
    bad = deepcopy(cases[0]); bad["runtime"]["accounts"].reverse()
    controls_to_check.append(("account-order", bad))
    bad = deepcopy(cases[0]); bad["expected"]["accounts"][1]["data"][32] ^= 1
    controls_to_check.append(("wrong-expectation", bad))
    bad = deepcopy(cases[0]); bad["model"]["accounts"][0]["data"][32] ^= 1
    controls_to_check.append(("wrong-model", bad))
    bad = deepcopy(cases[0]); bad["runtime"]["return_data"] = dict(program_id=[9]*32, data=[1])
    controls_to_check.append(("unexpected-return-data", bad))
    bad = deepcopy(cases[23]); bad["model"]["code"] = 2 << 32
    bad["model"]["runtime_error"] = error_for(2 << 32)
    controls_to_check.append(("fault-as-program-error", bad))
    bad = deepcopy(cases[23]); bad["runtime"]["runtime_error"] = "InstructionError(0, OtherFault)"
    controls_to_check.append(("wrong-runtime-fault", bad))
    rejected = run_json(compare, [c for _, c in controls_to_check])
    if len(rejected) != len(controls_to_check) or any(v is not False for v in rejected):
        raise RuntimeError("corrupted observation accepted")
    invalid = [inputs[0] | {"caller": -1}, inputs[0] | {"callee": MAX+1},
        inputs[0] | {"amount": MAX+1}, inputs[0] | {"op": 256},
        inputs[0] | {"callerSize": 65}, inputs[0] | {"signer": 1},
        inputs[0] | {"extra": True}, {k:v for k,v in inputs[0].items() if k != "amount"}]
    for value in invalid:
        r = subprocess.run([str(spec)], input=json.dumps(value), text=True, capture_output=True, timeout=60)
        if r.returncode != 2 or r.stdout:
            raise RuntimeError("invalid specification input accepted")
    check.json_write(out/"comparisons.json", cases)
    check.json_write(out/"negative-controls.json", [dict(name=n, case=c, accepted=v)
        for (n,c), v in zip(controls_to_check, rejected)])
    check.json_write(out/"report.json", dict(format="leantoolkit/cpi-spec-v1", status="passed",
        created_at=datetime.now(timezone.utc).isoformat(), checked_properties=12,
        contract_properties=10, comparison_properties=2, cases=len(values),
        results=[dict(id=f["id"], passed=v, code=r["code"], runtime_error=r["runtime_error"],
            compute_units=r["compute_units"]) for f,r,v in zip(values,runtime,verdicts)],
        negative_controls=[dict(name=n, accepted=v) for (n,_),v in zip(controls_to_check,rejected)],
        invalid_inputs_rejected=len(invalid), upstream_revision=provenance["upstream_revision"],
        typed_native_cases=len(native_verdicts), typed_native_binary_sha256=check.digest(native_binary),
        build_report_sha256=check.digest(source/"report.json"), runner_sha256=check.digest(runner),
        harness_sha256={n:check.digest(ROOT/n) for n in ("scripts/check_cpi_spec.py",
            "scripts/cpi_fixtures.py", "cpi.py", "upgrade.py", "runner-v3/Cargo.lock",
            "runner-v3/src/bin/program-runner.rs")},
        spec_source_sha256={p.name:check.digest(p) for p in PACKAGE.iterdir() if p.is_file()},
        spec_binary_sha256=check.digest(spec), comparison_binary_sha256=check.digest(compare),
        artifact_sha256={p.name:check.digest(p) for p in out.iterdir() if p.is_file()},
        scope="Transaction-boundary specification for two distinct accounts, one callee, no seeds, nesting, aliases or resizing. Kernel-checked model properties plus finite typed-native and LiteSVM comparisons; not a compiler, runtime or full-SVM proof."))
    print(json.dumps(dict(status="passed", cases=len(values), properties=12,
        negative_controls=len(rejected), invalid_inputs_rejected=len(invalid))))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as e:
        print(f"CPI specification check failed: {e}", file=sys.stderr)
        raise SystemExit(2)
