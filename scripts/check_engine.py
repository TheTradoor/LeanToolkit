#!/usr/bin/env python3
"""Qualify the independent Lean engine against a pinned, test-only sBPF interpreter."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import shutil
import tempfile
from engine_integer_vectors import vectors as integer_vectors
from check_engine_integer import qualify as qualify_integer
from engine_memory_vectors import vectors as memory_vectors
from check_engine_memory import qualify as qualify_memory
from engine_stack_vectors import vectors as stack_vectors
from check_engine_elf import qualify as qualify_elf

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine"
BINARY = ENGINE / ".lake/build/bin/lean-engine"
REFERENCE = ROOT / "runner-v3/target/release/engine-reference"
MAX = 2**64 - 1


def invoke(args, *, cwd=ROOT, allowed=(0,)):
    result = subprocess.run(list(map(str, args)), cwd=cwd, capture_output=True, text=True, timeout=180)
    if result.returncode not in allowed:
        raise RuntimeError(f"{args}: exit {result.returncode}\n{result.stdout}\n{result.stderr}")
    return result


def ins(op, dst=0, src=0, offset=0, imm=0):
    return struct.pack("<BBhi", op, dst | src << 4, offset, imm)


EXIT = ins(0x95)


def memory(*values):
    return list(b"".join(n.to_bytes(8, "little") for n in values))


def source_hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(ENGINE.rglob("*")) if p.is_file() and ".lake" not in p.parts}


def cli_controls(out):
    directory = out / "cli-controls"
    directory.mkdir()
    program, request = directory / "program.bin", directory / "input.json"
    program.write_bytes(EXIT)
    valid = dict(format="lean-engine/input-v1", memory=[], writable=True, fuel=1, trace_limit=0)
    bad_inputs = [valid | {field: value} for field, value in (
        ("memory", [-1]), ("memory", [256]), ("memory", [True]),
        ("memory", [0]*65537), ("writable", 1), ("fuel", 0), ("fuel", 100001),
        ("fuel", 1.5), ("trace_limit", 257), ("format", "unknown"), ("extra", 0))]
    bad_inputs.append({k:v for k,v in valid.items() if k != "writable"})
    rows = []
    def rejected(name, args):
        result = invoke(args, allowed=(2,))
        if result.stdout or not result.stderr:
            raise RuntimeError(f"invalid input produced a result or no diagnostic: {name}")
        rows.append(dict(id=name, exit_code=result.returncode, stderr=result.stderr))
    for i, data in enumerate(bad_inputs):
        request.write_text(json.dumps(data))
        rejected(f"input-{i}", [BINARY, "run", program, request])
    for text in ("{", "[]", " " * 1048577):
        request.write_text(text)
        rejected(f"json-{len(rows)}", [BINARY, "run", program, request])
    request.write_text(json.dumps(valid))
    for code in (b"", EXIT[:-1], b"\xff" + EXIT[1:], EXIT * 4097,
                 ins(0xb7, 10)+EXIT, ins(0x05, offset=-2)+EXIT):
        program.write_bytes(code)
        rejected(f"bytecode-{len(rows)}", [BINARY, "run", program, request])
    invalid_calls = [ins(0x85), ins(0x85, src=2), ins(0x85, dst=1, src=1),
                     ins(0x85, src=1, offset=1), ins(0x85, src=1, imm=-2**31),
                     ins(0x85, src=1, imm=2**31-1), ins(0x8d, dst=10),
                     ins(0x8d, src=1), ins(0x8d, offset=1), ins(0x8d, imm=1)]
    for index, call in enumerate(invalid_calls):
        for prefix in (b"", EXIT):
            program.write_bytes(prefix + call + EXIT)
            rejected(f"invalid-call-{index}-prefix-{len(prefix)}", [BINARY, "run", program, request])
    assembly = directory / "assembly.json"
    assembly.write_text(json.dumps(dict(format="lean-engine/program-v1", instructions=[
        dict(op="mov64_imm", dst=0, src=0, offset=0, imm=-1),
        dict(op="exit", dst=0, src=0, offset=0, imm=0)])))
    assembled = directory / "assembled.bin"
    invoke([BINARY, "assemble", assembly, assembled])
    expected = ins(0xb7, imm=-1) + EXIT
    if assembled.read_bytes() != expected:
        raise RuntimeError("assembler differs from independent instruction encoding")
    rejected("overwrite", [BINARY, "assemble", assembly, assembled])
    if assembled.read_bytes() != expected:
        raise RuntimeError("existing output changed")
    link = directory / "existing-link.bin"
    link.symlink_to(assembled.name)
    rejected("symlink-overwrite", [BINARY, "example", "counter", link])
    if assembled.read_bytes() != expected:
        raise RuntimeError("symlink target changed")
    link.unlink()
    call_assembly = directory / "calls.json"
    call_assembly.write_text(json.dumps(dict(format="lean-engine/program-v1", instructions=[
        dict(op="call_imm", dst=0, src=1, offset=0, imm=1),
        dict(op="exit", dst=0, src=0, offset=0, imm=0),
        dict(op="callx", dst=3, src=0, offset=0, imm=0),
        dict(op="exit", dst=0, src=0, offset=0, imm=0)])))
    call_bytes = directory / "calls.bin"
    invoke([BINARY, "assemble", call_assembly, call_bytes])
    if call_bytes.read_bytes() != ins(0x85, src=1, imm=1) + EXIT + ins(0x8d, 3) + EXIT:
        raise RuntimeError("call assembler differs from independent V3 encoding")
    (directory / "results.json").write_text(json.dumps(rows, indent=2)+"\n")
    return len(rows)


def standalone(out):
    # Copy only the engine package, not the reference runner, Python or upstream code.
    with tempfile.TemporaryDirectory(prefix="lean-engine-standalone-") as temp:
        path = Path(temp)/"engine"
        shutil.copytree(ENGINE, path, ignore=shutil.ignore_patterns(".lake"))
        build = invoke(["lake", "build"], cwd=path)
        tests = invoke([path/".lake/build/bin/engine-tests"], cwd=path)
        (out/"standalone-build.log").write_text(build.stdout+build.stderr+tests.stdout+tests.stderr)
        # The generated native program can run without a Lean, Python or Rust command on PATH.
        binary = path/".lake/build/bin/lean-engine"
        program, request = path/"nested-counter.bin", path/"input.json"
        invoke([binary, "example", "nested-counter", program], cwd=path)
        request.write_text(json.dumps(dict(format="lean-engine/input-v1", memory=memory(40,2),
            writable=True, fuel=100, trace_limit=64)))
        result = subprocess.run([str(binary), "run", str(program), str(request)], cwd=path,
            env={"PATH":"/nonexistent"}, capture_output=True, text=True, timeout=30, check=True)
        observation = json.loads(result.stdout)
        if (observation["memory"] != memory(42,2) or observation["status"] != "committed"
                or observation["call_depth"] != 0
                or max(row["call_depth"] for row in observation["trace"]) != 2):
            raise RuntimeError("standalone nested counter result differs")
        (out/"standalone-result.json").write_text(result.stdout)
        elf = path/"nested-counter.elf"
        invoke([binary, "pack-elf", program, 0, elf], cwd=path)
        elf_result = subprocess.run([str(binary), "run-elf", str(elf), str(request)], cwd=path,
            env={"PATH":"/nonexistent"}, capture_output=True, text=True, timeout=30, check=True)
        if elf_result.stdout != result.stdout:
            raise RuntimeError("standalone ELF and raw-text execution differ")
        (out/"standalone-elf-result.json").write_text(elf_result.stdout)
        batch = path/"weighted-batch.bin"
        invoke([binary, "example", "weighted-batch", batch], cwd=path)
        batch_result = subprocess.run([str(binary), "run", str(batch), str(path/"examples/batch-input.json")],
            cwd=path, env={"PATH":"/nonexistent"}, capture_output=True, text=True, timeout=30, check=True)
        result = json.loads(batch_result.stdout)
        if result["status"] != "committed" or int.from_bytes(bytes(result["memory"])[8:16], "little") != 69:
            raise RuntimeError("standalone weighted batch differs")
        (out/"standalone-batch-result.json").write_text(batch_result.stdout)


def vectors():
    for imm in (-2**31, -1, 0, 1, 2**31-1):
        yield f"mov/{imm}", ins(0xb7, imm=imm)+EXIT, [], True, 20
    bounds = (0, 1, 2**31-1, 2**31, 2**32, 2**63, MAX)
    for op in (0x0f, 0x1f, 0xbf):
        for a in bounds:
            for b in bounds:
                code = ins(0x79, 0, 1)+ins(0x79, 2, 1, 8)+ins(op, 0, 2)+EXIT
                yield f"reg/{op}/{a}/{b}", code, memory(a, b), True, 20
    for op in (0x07, 0x17):
        for a in bounds:
            for imm in (-2**31, -1, 0, 1, 2**31-1):
                yield f"imm/{op}/{a}/{imm}", ins(0x79, 0, 1)+ins(op, imm=imm)+EXIT, memory(a), True, 20
    for op in (0x1d, 0xad):
        for a, b in ((0, 0), (0, MAX), (MAX, 0), (MAX, MAX), (2**63, 2**63-1)):
            code = ins(0x79, 2, 1)+ins(0x79, 3, 1, 8)+ins(op, 2, 3, 2)
            code += ins(0xb7, imm=5)+EXIT+ins(0xb7, imm=9)+EXIT
            yield f"branch/{op}/{a}/{b}", code, memory(a, b), True, 20
    for value in (0, 1, MAX):
        code = ins(0x79, 2, 1)+ins(0x15, 2, offset=2, imm=-1)
        code += ins(0xb7, imm=5)+EXIT+ins(0xb7, imm=9)+EXIT
        yield f"eq-immediate/{value}", code, memory(value), True, 20
    for offset in (0, 1, 7, 8, 16, 24):
        code = ins(0x79, 2, 1, offset)+ins(0x7b, 1, 2, 0)+EXIT
        yield f"unaligned/{offset}", code, list(range(32)), True, 20
    yield "negative-offset", ins(0x07, 1, imm=8)+ins(0x79, 0, 1, -8)+EXIT, memory(MAX), True, 20
    yield "before-input", ins(0x79, 0, 1, -1)+EXIT, memory(1), True, 20
    for size in (0, 1, 7, 8):
        yield f"read-bound/{size}", ins(0x79, 0, 1)+EXIT, [3]*size, True, 20
        yield f"write-bound/{size}", ins(0x7b, 1, 0)+EXIT, [3]*size, True, 20
    yield "readonly", ins(0x7b, 1, 0)+EXIT, memory(3), False, 20
    for failing in (ins(0x79, 0, 1, 8), ins(0xb7, imm=3)):
        yield f"rollback/{failing.hex()}", ins(0xb7, 2, imm=99)+ins(0x7b, 1, 2)+failing+EXIT, memory(7), True, 20
    # A backwards branch with an intervening instruction exercises fuel and repeated writes.
    loop = ins(0x07, imm=1)+ins(0x05, offset=-2)+EXIT
    for fuel in (1, 2, 3, 99, 100):
        yield f"budget/{fuel}", loop, [], True, fuel
    yield "exact-budget", EXIT, [], True, 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    hashes = source_hashes()
    (out / "lean-build.log").write_text(invoke(["lake", "build"], cwd=ENGINE).stdout)
    (out / "lean-tests.log").write_text(invoke([ENGINE/".lake/build/bin/engine-tests"]).stdout)
    audit = invoke(["lake", "env", "lean", "Engine/Audit.lean"], cwd=ENGINE).stdout
    if audit.count("ENGINE_COMMIT_PROOF=") != 3:
        raise RuntimeError("incomplete engine proof audit")
    (out / "proof-audit.log").write_text(audit)
    controls = cli_controls(out)
    standalone(out)
    reference_build = invoke(["cargo", "+1.97.1", "build", "--locked", "--release", "--manifest-path",
                              ROOT/"runner-v3/Cargo.toml", "--bin", "engine-reference"])
    (out / "reference-build.log").write_text(reference_build.stdout + reference_build.stderr)
    cases = list(vectors()) + list(stack_vectors())
    for example in ("counter", "transfer", "nested-counter"):
        path = out / (example + ".bin")
        invoke([BINARY, "example", example, path])
        for a, b, amount in ((40, 10, 5), (0, 0, 0), (MAX, 0, 1), (10, MAX, 1), (10, 5, 11)):
            data = memory(a, b, amount) if example == "transfer" else memory(a, amount)
            cases.append((f"example/{example}/{a}/{b}/{amount}", path.read_bytes(), data, True, 100))
    elf_cases = list(cases)
    cases.extend(memory_vectors())
    cases.extend(integer_vectors())
    results = []
    for index, (name, code, data, writable, fuel) in enumerate(cases):
        directory = out / f"case-{index:04}"
        directory.mkdir()
        program = directory / "program.bin"
        program.write_bytes(code)
        request = directory / "input.json"
        request.write_text(json.dumps(dict(format="lean-engine/input-v1", memory=data,
                                          writable=writable, fuel=fuel, trace_limit=256)))
        actual = invoke([BINARY, "run", program, request], allowed=(0, 1))
        reference = invoke([REFERENCE, program, request])
        (directory/"lean.json").write_text(actual.stdout)
        (directory/"reference.json").write_text(reference.stdout)
        a, r = json.loads(actual.stdout), json.loads(reference.stdout)
        fields = ("return_code", "fault", "memory", "staged_memory", "stack_words", "call_depth")
        if any(a[k] != r[k] for k in fields):
            raise RuntimeError(f"engine/reference difference: {name}: {[(k,a[k],r[k]) for k in fields if a[k]!=r[k]]}")
        # Reference fault accounting may charge the refused instruction differently.
        # Record both counts. Normal-return step counts and registers must be identical.
        if a["fault"] is None and (a["steps"] != r["steps"] or a["registers"] != r["registers"]):
            raise RuntimeError(f"normal-return register/instruction-count difference: {name}")
        trace = [{k: row[k] for k in ("pc", "registers")} for row in a["trace"]]
        if trace != r["trace"]:
            raise RuntimeError(f"pre-instruction trace difference: {name}")
        if actual.returncode != (0 if a["return_code"] == 0 else 1):
            raise RuntimeError("incorrect CLI exit status")
        results.append(dict(id=name, matched=True, lean_steps=a["steps"], reference_steps=r["steps"],
                            fault=a["fault"], return_code=a["return_code"],
                            program_sha256=hashlib.sha256(code).hexdigest()))
    elf_report = qualify_elf(out, BINARY, REFERENCE, invoke, elf_cases, ins, memory)
    memory_report = qualify_memory(out, BINARY, REFERENCE, invoke)
    integer_report = qualify_integer(out, BINARY, REFERENCE, invoke)
    if hashes != source_hashes():
        raise RuntimeError("engine source changed during qualification")
    report = dict(format="lean-engine/qualification-v1", status="passed",
        created_at=datetime.now(timezone.utc).isoformat(), cases=len(results), results=results, elf=elf_report, program_memory=memory_report, integer_records=integer_report,
        rejected_cli_controls=controls, standalone_package_build="passed",
        profile="58-opcode sBPF v3 raw text, input + 256 KiB stack, internal calls and bounded ELF V3 loading; no syscalls/transactions",
        proof_scope="three sandbox commit-policy properties; not interpreter or compiler equivalence",
        reference="solana-sbpf 0.23.0 interpreter; test-only dependency",
        source_sha256=hashes, engine_sha256=hashlib.sha256(BINARY.read_bytes()).hexdigest(),
        reference_sha256=hashlib.sha256(REFERENCE.read_bytes()).hexdigest(),
        harness_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), ROOT/"scripts/engine_stack_vectors.py", ROOT/"scripts/engine_integer_vectors.py", ROOT/"scripts/check_engine_integer.py", ROOT/"scripts/engine_memory_vectors.py", ROOT/"scripts/check_engine_memory.py", ROOT/"scripts/engine_elf_vectors.py", ROOT/"scripts/check_engine_elf.py", ROOT/"runner-v3/src/bin/engine-reference.rs",
                      ROOT/"runner-v3/Cargo.toml", ROOT/"runner-v3/Cargo.lock")})
    (out/"report.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(dict(status="passed", cases=len(results), elf_cases=elf_report["cases"], elf_rejected_files=elf_report["rejected_files"], proof_scope=report["proof_scope"])))


if __name__ == "__main__":
    main()
