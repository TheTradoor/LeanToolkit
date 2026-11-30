"""Portable recorded evidence. Integrity checks do not authenticate execution."""
import hashlib
import json
from pathlib import Path
import re

from fixtures import compare

FORMAT = "lean-svm-check/portable"
CONTRACT = "lean-svm-check/fixtures-v1"
VERSION = 1
MAX_BYTES = 64 * 1024 * 1024
MAX_CASES = 25000
SAFE_INTEGER = (1 << 53) - 1


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def strict_loads(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result
    return json.loads(text, object_pairs_hook=pairs, parse_constant=lambda _: fail("non-finite number"))


def fail(message):
    raise ValueError(message)


def require(condition, message):
    if not condition:
        fail(message)


def safe_tree(value, depth=0):
    require(depth <= 40, "JSON nesting exceeds supported depth")
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, int):
        require(abs(value) <= SAFE_INTEGER, "integer exceeds interoperable JSON range")
    elif isinstance(value, str):
        require(len(value) <= MAX_BYTES, "string exceeds supported size")
        require(not any(0xD800 <= ord(c) <= 0xDFFF for c in value), "invalid Unicode surrogate")
    elif isinstance(value, list):
        for item in value:
            safe_tree(item, depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            require(key.isascii() and len(key) <= 256 and key not in ("__proto__", "constructor", "prototype"), "unsupported object key")
            safe_tree(item, depth + 1)
    else:
        fail("only integer JSON numbers are supported")


def is_uint(value, maximum=SAFE_INTEGER):
    return type(value) is int and 0 <= value <= maximum


def is_hash(value, size=64):
    return isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{size}}}", value) is not None


def byte_array(value, maximum):
    return isinstance(value, list) and len(value) <= maximum and all(is_uint(n, 255) for n in value)


def validate_payload(payload):
    safe_tree(payload)
    require(set(payload) == {"contract", "report", "fixtures_jsonl", "runs"}, "unexpected portable payload fields")
    require(payload["contract"] == CONTRACT, "unsupported fixture contract")
    report = payload["report"]
    require(isinstance(report, dict) and type(report.get("schema_version")) is int and report["schema_version"] == 1, "unsupported execution report")
    require(is_hash(report.get("upstream_revision"), 40), "invalid upstream revision")
    require(report.get("target") in ("sbpf-v0", "sbpf-v3"), "unsupported execution target")
    require(isinstance(report.get("runtime"), str) and 1 <= len(report["runtime"]) <= 256, "invalid runtime metadata")
    require(type(report.get("strict_proof_dependencies")) is bool, "missing proof policy")
    require(isinstance(report.get("source_sha256"), dict) and report["source_sha256"] and all(is_hash(v) for v in report["source_sha256"].values()), "invalid source hashes")
    require(is_hash(report.get("runner_sha256")), "invalid runtime runner hash")
    require(isinstance(report.get("versions"), dict) and all(isinstance(report["versions"].get(k), str) for k in ("lean", "rust", "cargo", "python")), "missing toolchain versions")
    raw = payload["fixtures_jsonl"]
    require(isinstance(raw, str) and sha(raw) == report.get("fixture_sha256"), "fixture bytes do not match recorded hash")
    fixtures = [strict_loads(line) for line in raw.splitlines() if line]
    require(is_uint(report.get("fixture_count")) and 0 < len(fixtures) <= MAX_CASES and len(fixtures) == report["fixture_count"], "fixture count mismatch")
    ids = set()
    for f in fixtures:
        require(isinstance(f, dict) and set(f) == {"id", "kind", "writable", "state", "data"}, "unexpected fixture fields")
        ident = f["id"]
        require(isinstance(ident, str) and re.fullmatch(r"[A-Za-z0-9_./-]{1,200}", ident) and ident not in ids, "invalid or duplicate case ID")
        ids.add(ident)
        require(f["kind"] in ("memcmp", "arithmetic") and type(f["writable"]) is bool, "invalid fixture kind or writability")
        require(byte_array(f["data"], 136) and byte_array(f["state"], 64), "fixture byte bounds exceeded")
    require(isinstance(payload["runs"], list) and 1 <= len(payload["runs"]) <= 2, "one or two execution modes required")
    summaries = report.get("runs")
    require(isinstance(summaries, list) and len(summaries) == len(payload["runs"]), "summary count mismatch")
    modes = set()
    for run, summary in zip(payload["runs"], summaries):
        require(isinstance(summary, dict), "invalid execution summary")
        require(isinstance(run, dict) and set(run) == {"mode", "results"}, "unexpected execution mode fields")
        mode = run["mode"]
        require(mode in ("baseline", "fixed") and mode not in modes and summary.get("mode") == mode, "duplicate or inconsistent modes")
        modes.add(mode)
        rows = run["results"]
        require(isinstance(rows, list) and len(rows) == len(fixtures), "missing execution rows")
        for f, row in zip(fixtures, rows):
            require(isinstance(row, dict) and row.get("id") == f["id"] and row.get("kind") == f["kind"], "reordered or inconsistent execution rows")
            require(type(row.get("passed")) is bool and isinstance(row.get("reasons"), list), "invalid result status")
            for name in ("model", "runtime", "expected"):
                result = row.get(name)
                require(isinstance(result, dict) and result.get("id") == f["id"], "execution identity mismatch")
                require((name == "runtime" and result.get("code") is None) or is_uint(result.get("code")), "invalid exit code")
                require(byte_array(result.get("data"), 64) and is_uint(result.get("lamports")), "invalid state outcome")
            runtime = row["runtime"]
            require(is_uint(runtime.get("compute_units"), 1_000_000_000), "invalid compute units")
            require(all(type(runtime.get(k)) is bool for k in ("owner_unchanged", "executable_unchanged")), "invalid metadata preservation flags")
            require(runtime.get("runtime_error") is None or isinstance(runtime.get("runtime_error"), str), "invalid runtime error")
        computed = compare(fixtures, [r["model"] for r in rows], [r["runtime"] for r in rows])
        for row, expected in zip(rows, computed):
            require(all(row.get(k) == expected[k] for k in ("passed", "reasons", "expected")), "recorded verdict or reference does not match execution bytes")
        failed = [r for r in rows if not r["passed"]]
        require(all(is_uint(summary.get(k)) for k in ("total", "failed", "passed")) and summary["total"] == len(rows) and summary["failed"] == len(failed) and summary["passed"] == len(rows) - len(failed), "summary totals disagree")
        require(summary.get("failures") == [{"id": r["id"], "reasons": r["reasons"]} for r in failed], "summary failure list disagrees")
        require(isinstance(summary.get("proofs"), list) and all(isinstance(p, dict) and isinstance(p.get("additional_axioms"), list) for p in summary["proofs"]), "invalid recorded proof inventory")
        require(isinstance(summary.get("artifact_sha256"), dict) and all(is_hash(v) for v in summary["artifact_sha256"].values()), "invalid artifact hashes")
        require(is_hash(summary.get("runtime_model_sha256")), "invalid model source hash")
        sizes = summary.get("artifact_size_bytes", {})
        require(isinstance(sizes, dict) and all(is_uint(v) for v in sizes.values()) and set(sizes) <= set(summary["artifact_sha256"]), "invalid artifact sizes")
    baseline = next((s for s in summaries if s["mode"] == "baseline"), None)
    fixed = next((s for s in summaries if s["mode"] == "fixed"), None)
    reproduced = baseline is not None and any(f["id"] == "memcmp/equal-prefix" and "model_vs_runtime" in f["reasons"] for f in baseline["failures"])
    passed = (fixed["failed"] == 0 and (baseline is None or reproduced)) if fixed else baseline["failed"] == 0
    if report["strict_proof_dependencies"] and any(p["additional_axioms"] for s in summaries for p in s["proofs"]):
        passed = False
    require(report.get("baseline_counterexample_reproduced") is reproduced and report.get("status") == ("passed" if passed else "failed"), "overall report status disagrees")
    return fixtures


def export_report(directory, destination):
    directory, destination = Path(directory), Path(destination)
    require(not destination.exists(), "export destination already exists")
    report = strict_loads((directory / "report.json").read_text())
    require(isinstance(report, dict) and isinstance(report.get("runs"), list)
            and 1 <= len(report["runs"]) <= 2
            and all(isinstance(r, dict) and r.get("mode") in ("baseline", "fixed") for r in report["runs"]),
            "invalid report modes; no result files were opened")
    payload = {"contract": CONTRACT, "report": report,
               "fixtures_jsonl": (directory / "fixtures.jsonl").read_text(),
               "runs": [{"mode": r["mode"], "results": strict_loads((directory / r["mode"] / "results.json").read_text())} for r in report["runs"]]}
    validate_payload(payload)
    raw = canonical(payload)
    envelope = {"format": FORMAT, "version": VERSION, "payload_json": raw, "payload_sha256": sha(raw)}
    text = canonical(envelope) + "\n"
    require(len(text.encode("utf-8")) <= MAX_BYTES, "portable report exceeds 64 MiB")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x") as stream:
        stream.write(text)
    return destination


def load_portable(path):
    path = Path(path)
    require(path.stat().st_size <= MAX_BYTES, "portable report exceeds 64 MiB")
    envelope = strict_loads(path.read_text())
    require(set(envelope) == {"format", "version", "payload_json", "payload_sha256"}, "unexpected envelope fields")
    require(envelope["format"] == FORMAT and type(envelope["version"]) is int and envelope["version"] == VERSION, "unsupported portable format")
    raw = envelope["payload_json"]
    require(isinstance(raw, str) and sha(raw) == envelope["payload_sha256"], "payload checksum mismatch")
    payload = strict_loads(raw)
    validate_payload(payload)
    require(canonical(payload) == raw, "payload must use canonical JSON")
    return payload
