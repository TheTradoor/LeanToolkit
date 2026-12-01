"""Capture declared RPC state and program binaries for bounded offline upgrades."""

import base64
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import accounts
import check
import external
import upgrade
from runtime_matrix import decode, integer

FORMAT = "lean-svm-check/capture-v1"
REQUEST_FORMAT = "lean-svm-check/capture-request-v1"
ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
LOADER = "BPFLoaderUpgradeab1e11111111111111111111111"
LEGACY = {
    "BPFLoader1111111111111111111111111111111111",
    "BPFLoader2111111111111111111111111111111111",
}
MAX_RESPONSE = 64 * 1024 * 1024
U64 = 2**64 - 1


def address(value):
    if not isinstance(value, str) or not 32 <= len(value) <= 44:
        raise ValueError("expected a base58 public key")
    number = 0
    for c in value:
        if c not in ALPHABET:
            raise ValueError("invalid base58 public key")
        number = number * 58 + ALPHABET.index(c)
    raw = b"\0" * (len(value) - len(value.lstrip("1")))
    raw += number.to_bytes((number.bit_length() + 7) // 8, "big")
    if len(raw) != 32:
        raise ValueError("public key must decode to 32 bytes")
    return list(raw)


def base58(value):
    upgrade.key(value)
    raw = bytes(value)
    number, encoded = int.from_bytes(raw, "big"), ""
    while number:
        number, remainder = divmod(number, 58)
        encoded = ALPHABET[remainder] + encoded
    return "1" * (len(raw) - len(raw.lstrip(b"\0"))) + encoded


def validate_request(spec):
    required = {"format", "program_id", "dependencies", "commitment", "fixture"}
    if (
        not isinstance(spec, dict)
        or not required <= spec.keys()
        or spec.keys() - required - {"min_context_slot", "expected_genesis_hash"}
    ):
        raise ValueError("unexpected capture request fields")
    if spec["format"] != REQUEST_FORMAT or spec["commitment"] not in (
        "confirmed",
        "finalized",
    ):
        raise ValueError("unsupported capture format or commitment")
    address(spec["program_id"])
    deps = spec["dependencies"]
    if not isinstance(deps, list) or len(deps) > 8:
        raise ValueError("at most eight explicitly declared dependencies")
    programs = [spec["program_id"], *deps]
    for key in programs:
        address(key)
    if len(set(programs)) != len(programs):
        raise ValueError("duplicate program identity")
    if "expected_genesis_hash" in spec:
        address(spec["expected_genesis_hash"])
    integer(spec.get("min_context_slot", 0), 0, U64, "minimum context slot")
    f = spec["fixture"]
    fields = {"id", "data", "accounts", "program_accounts", "expected"}
    if (
        not isinstance(f, dict)
        or not fields <= f.keys()
        or f.keys()
        - fields
        - {"candidate_expected", "max_compute_increase", "max_compute_units"}
    ):
        raise ValueError("unexpected capture fixture fields")
    if not accounts.identifier(f["id"]):
        raise ValueError("invalid fixture ID")
    external.byte_array(f["data"], 1024, "instruction data")
    if not isinstance(f["accounts"], list) or len(f["accounts"]) > 32:
        raise ValueError("at most 32 data accounts")
    names, seen = set(), set(programs)
    for a in f["accounts"]:
        external.exact_keys(
            a, {"id", "address", "signer", "writable"}, "capture account"
        )
        key = address(a["address"])
        if not accounts.identifier(a["id"]) or a["id"] in names or a["address"] in seen:
            raise ValueError("duplicate account identity or program collision")
        if type(a["signer"]) is not bool or type(a["writable"]) is not bool:
            raise ValueError("account flags must be boolean")
        if a["signer"] and key not in accounts.KEYS:
            raise ValueError(
                "signer unavailable: only public deterministic test keys are supported"
            )
        names.add(a["id"])
        seen.add(a["address"])
    metas = f["program_accounts"]
    if (
        not isinstance(metas, list)
        or len(metas) > 8
        or any(p not in deps for p in metas)
        or len(set(metas)) != len(metas)
    ):
        raise ValueError("program accounts must be distinct declared dependencies")
    integer(f.get("max_compute_increase", 0), 0, 1_400_000, "compute increase budget")
    integer(f.get("max_compute_units", 200_000), 1, 1_400_000, "compute limit")
    for name in ("expected", "candidate_expected"):
        if name in f:
            validate_expectation(f[name], [a["id"] for a in f["accounts"]])
    return spec


def validate_expectation(e, ids):
    external.exact_keys(e, upgrade.OBSERVATION, "capture expectation")
    if not isinstance(e["accounts"], list) or len(e["accounts"]) != len(ids):
        raise ValueError("declare every expected account in input order")
    for patch, name in zip(e["accounts"], ids):
        if (
            not isinstance(patch, dict)
            or patch.get("id") != name
            or patch.keys() - {"id", "data", "lamports", "owner"}
        ):
            raise ValueError("invalid expected account patch")
        if "data" in patch:
            external.byte_array(patch["data"], 4096, "expected data")
        if "lamports" in patch:
            integer(patch["lamports"], 0, U64, "expected lamports")
        if "owner" in patch:
            address(patch["owner"])
    if e["code"] is not None:
        integer(e["code"], 0, U64, "expected code")
    error = e["runtime_error"]
    if error is not None and (
        not isinstance(error, str) or not 1 <= len(error) <= 1024
    ):
        raise ValueError("invalid expected runtime error")
    if (e["code"] == 0) != (error is None):
        raise ValueError("inconsistent expected code and error")
    if e["return_data"] is not None:
        ret = e["return_data"]
        external.exact_keys(ret, {"program_id", "data"}, "expected return data")
        address(ret["program_id"])
        external.byte_array(ret["data"], 1024, "expected return bytes")
        if not ret["data"]:
            raise ValueError("empty return data must be null")


def response_result(response, request):
    external.exact_keys(
        response, {"jsonrpc", "id", "result"}, "successful RPC response"
    )
    if (
        response["jsonrpc"] != "2.0"
        or type(response["id"]) is not int
        or response["id"] != request["id"]
    ):
        raise ValueError("RPC response identity mismatch")
    return response["result"]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("RPC redirects are not accepted")


class Rpc:
    def __init__(self, endpoint):
        url = urlsplit(endpoint)
        if (
            not url.hostname
            or url.fragment
            or url.username
            or url.password
            or not (
                url.scheme == "https"
                or url.scheme == "http"
                and url.hostname in ("127.0.0.1", "localhost", "::1")
            )
        ):
            raise ValueError(
                "RPC requires HTTPS, or loopback HTTP; credentials belong in a URL query or path"
            )
        self.endpoint, self.trace = endpoint, []

    def __call__(self, method, params):
        request = dict(
            jsonrpc="2.0", id=len(self.trace) + 1, method=method, params=params
        )
        try:
            req = Request(
                self.endpoint,
                data=json.dumps(request).encode(),
                headers={"Content-Type": "application/json"},
            )
            with build_opener(NoRedirect).open(req, timeout=30) as response:
                raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ValueError("RPC response exceeds 64 MiB")
            value = decode(raw)
        except (URLError, OSError, ValueError) as error:
            # Never expose an authenticated URL or untrusted remote error message.
            raise ValueError(
                "RPC request failed or returned invalid data; endpoint details omitted"
            ) from None
        if isinstance(value, dict) and "error" in value:
            raise ValueError("RPC rejected the request; remote error text omitted")
        result = response_result(value, request)
        self.trace.append(dict(request=request, response=value))
        return result


class Recording:
    def __init__(self, trace):
        if not isinstance(trace, list) or len(trace) != 3:
            raise ValueError("capture requires exactly three recorded RPC exchanges")
        self.trace, self.position = trace, 0

    def __call__(self, method, params):
        request = dict(
            jsonrpc="2.0", id=self.position + 1, method=method, params=params
        )
        entry = self.trace[self.position]
        external.exact_keys(entry, {"request", "response"}, "RPC exchange")
        if entry["request"] != request:
            raise ValueError("recorded RPC request differs from capture plan")
        self.position += 1
        return response_result(entry["response"], request)


def rpc_account(value):
    required = {"data", "owner", "lamports", "executable", "rentEpoch"}
    if (
        not isinstance(value, dict)
        or not required <= value.keys()
        or value.keys() - required - {"space"}
    ):
        raise ValueError("missing account or unsupported RPC account fields")
    data = value["data"]
    if (
        not isinstance(data, list)
        or len(data) != 2
        or data[1] != "base64"
        or not isinstance(data[0], str)
    ):
        raise ValueError("expected complete base64 account data")
    if len(data[0]) > ((upgrade.MAX_FILE + 45 + 2) // 3) * 4:
        raise ValueError("RPC account data is too large")
    raw = base64.b64decode(data[0], validate=True)
    if len(raw) > upgrade.MAX_FILE + 45:
        raise ValueError("RPC account data is too large")
    if "space" in value and value["space"] is not None:
        integer(value["space"], 0, upgrade.MAX_FILE + 45, "account space")
        if value["space"] != len(raw):
            raise ValueError("account data is truncated")
    integer(value["lamports"], 0, U64, "RPC lamports")
    integer(value["rentEpoch"], 0, U64, "RPC rent epoch")
    address(value["owner"])
    if type(value["executable"]) is not bool:
        raise ValueError("invalid executable flag")
    return raw


def batch(rpc, keys, commitment, minimum):
    config = dict(encoding="base64", commitment=commitment, minContextSlot=minimum)
    result = rpc("getMultipleAccounts", [keys, config])
    external.exact_keys(result, {"context", "value"}, "RPC account batch")
    context = result["context"]
    if (
        not isinstance(context, dict)
        or "slot" not in context
        or context.keys() - {"slot", "apiVersion"}
    ):
        raise ValueError("missing RPC context")
    integer(context["slot"], minimum, U64, "RPC context slot")
    if "apiVersion" in context and (
        not isinstance(context["apiVersion"], str) or len(context["apiVersion"]) > 100
    ):
        raise ValueError("invalid RPC API version")
    if not isinstance(result["value"], list) or len(result["value"]) != len(keys):
        raise ValueError("RPC account count differs from request")
    for a in result["value"]:
        rpc_account(a)
    return context, dict(zip(keys, result["value"]))


def program_pointer(account):
    raw = rpc_account(account)
    if not account["executable"]:
        raise ValueError("declared program is not executable")
    if account["owner"] in LEGACY:
        return None
    if account["owner"] != LOADER:
        raise ValueError(
            "unsupported program loader; only legacy BPF and upgradeable loader v3 are supported"
        )
    if len(raw) != 36 or raw[:4] != (2).to_bytes(4, "little"):
        raise ValueError("invalid upgradeable Program account")
    return base58(list(raw[4:]))


def validate_elf(binary):
    if (
        not 64 <= len(binary) <= upgrade.MAX_FILE
        or binary[:6] != b"\x7fELF\x02\x01"
        or int.from_bytes(binary[48:52], "little") not in (0, 3)
    ):
        raise ValueError("expected a bounded sBPF v0 or v3 ELF64 binary")


def expectation(spec, initial):
    value = deepcopy(spec)
    result = []
    for before, patch in zip(initial, value["accounts"]):
        patch = deepcopy(patch)
        if "owner" in patch:
            patch["owner"] = address(patch["owner"])
        result.append(deepcopy(before) | patch)
    value["accounts"] = result
    if value["return_data"] is not None:
        value["return_data"]["program_id"] = address(value["return_data"]["program_id"])
    return value


def collect(spec, rpc):
    validate_request(spec)
    genesis = rpc("getGenesisHash", [])
    address(genesis)
    if spec.get("expected_genesis_hash", genesis) != genesis:
        raise ValueError("RPC genesis hash differs from the requested cluster")
    programs = [spec["program_id"], *spec["dependencies"]]
    context, discovery = batch(
        rpc, programs, spec["commitment"], spec.get("min_context_slot", 0)
    )
    pointers = {key: program_pointer(discovery[key]) for key in programs}
    data_keys = [a["address"] for a in spec["fixture"]["accounts"]]
    extra = [p for p in pointers.values() if p is not None]
    if len(set(extra)) != len(extra) or set(extra) & set(programs + data_keys):
        raise ValueError("ProgramData alias or role collision")
    keys = data_keys + programs + extra
    # One final request contains all data accounts, programs and ProgramData accounts.
    # Discovery is used only to find pointers, never as replay state.
    final, values = batch(rpc, keys, spec["commitment"], context["slot"])
    artifacts, program_info = {}, []
    for index, key in enumerate(programs):
        account = values[key]
        pointer = program_pointer(account)
        if pointer != pointers[key] or account["owner"] != discovery[key]["owner"]:
            raise ValueError(
                "program linkage changed during discovery; take a new capture"
            )
        info = dict(address=key, loader=account["owner"], programdata=pointer)
        if pointer is None:
            binary = rpc_account(account)
        else:
            pd = values[pointer]
            raw = rpc_account(pd)
            if (
                pd["owner"] != LOADER
                or pd["executable"]
                or len(raw) < 45
                or raw[:4] != (3).to_bytes(4, "little")
                or raw[12] not in (0, 1)
            ):
                raise ValueError("invalid ProgramData account")
            slot = int.from_bytes(raw[4:12], "little")
            if slot > final["slot"]:
                raise ValueError("program deployment is after the capture slot")
            info.update(
                last_deploy_slot=slot,
                upgrade_authority=base58(list(raw[13:45])) if raw[12] else None,
            )
            binary = raw[45:]
        validate_elf(binary)
        name = "baseline.so" if index == 0 else f"dependency-{index-1}.so"
        artifacts[name] = binary
        program_info.append(
            info | dict(binary=name, sha256=hashlib.sha256(binary).hexdigest())
        )
    fixture = deepcopy(spec["fixture"])
    initial = []
    for meta in fixture["accounts"]:
        a = values[meta["address"]]
        initial.append(
            meta
            | dict(
                address=address(meta["address"]),
                owner=address(a["owner"]),
                data=list(rpc_account(a)),
                lamports=a["lamports"],
                executable=a["executable"],
            )
        )
    fixture["accounts"] = initial
    fixture["program_accounts"] = [address(key) for key in fixture["program_accounts"]]
    for name in ("expected", "candidate_expected"):
        if name in fixture:
            fixture[name] = expectation(fixture[name], initial)
    manifest = dict(
        format=upgrade.FORMAT,
        program_id=address(spec["program_id"]),
        dependencies=[
            dict(address=address(key), binary=f"dependency-{i}.so")
            for i, key in enumerate(spec["dependencies"])
        ],
        fixtures=[fixture],
    )
    upgrade.validate_manifest(manifest)
    metadata = dict(
        genesis_hash=genesis,
        commitment=spec["commitment"],
        discovery_context=context,
        capture_context=final,
        account_order=keys,
        programs=program_info,
        state_source="one final getMultipleAccounts response; discovery state excluded",
        scope={
            "dependencies": "explicit registry only; no recursive CPI discovery",
            "runtime": "local LiteSVM defaults; cluster sysvars and feature state not restored",
            "rent_epoch": "retained in RPC evidence; local runner uses zero",
            "history": "current selected state, not historical transaction replay",
            "integrity": "checksums and structural consistency, not RPC authenticity",
        },
    )
    return manifest, artifacts, metadata


def verify_capture(directory):
    directory = Path(directory).resolve()
    report = decode(upgrade.read_file(directory / "capture.json", MAX_RESPONSE))
    external.exact_keys(
        report,
        {
            "format",
            "created_at",
            "source_mode",
            "metadata",
            "artifact_sha256",
            "source_sha256",
        },
        "capture report",
    )
    if report["format"] != FORMAT or report["source_mode"] not in ("rpc", "recording"):
        raise ValueError("unsupported capture report")
    datetime.fromisoformat(report["created_at"])
    spec = decode(upgrade.read_file(directory / "request.json"))
    recording = Recording(
        decode(upgrade.read_file(directory / "rpc.json", MAX_RESPONSE))
    )
    manifest, binaries, metadata = collect(spec, recording)
    expected = {"request.json", "rpc.json", "manifest.json", "candidate.so", *binaries}
    if (
        not isinstance(report["artifact_sha256"], dict)
        or set(report["artifact_sha256"]) != expected
    ):
        raise ValueError("unexpected capture artifact inventory")
    for name in expected:
        content = upgrade.read_file(
            directory / name, MAX_RESPONSE if name == "rpc.json" else upgrade.MAX_FILE
        )
        if hashlib.sha256(content).hexdigest() != report["artifact_sha256"][name]:
            raise ValueError(f"capture checksum mismatch: {name}")
        if name in binaries and content != binaries[name]:
            raise ValueError("captured program differs from RPC bytes")
    validate_elf(upgrade.read_file(directory / "candidate.so"))
    if (
        manifest != upgrade.load_manifest(directory / "manifest.json")
        or metadata != report["metadata"]
    ):
        raise ValueError("capture derivation differs from RPC evidence or request")
    return report


def capture(args):
    output = Path(args.output).absolute()
    if output.exists() or output.is_symlink():
        raise ValueError("output must not exist")
    spec = decode(upgrade.read_file(args.request))
    validate_request(spec)
    candidate = upgrade.read_file(args.candidate)
    validate_elf(candidate)
    if args.rpc_recording:
        rpc = Recording(decode(upgrade.read_file(args.rpc_recording, MAX_RESPONSE)))
        mode = "recording"
    else:
        endpoint = os.environ.get(args.rpc_url_env)
        if not endpoint:
            raise ValueError("RPC URL environment variable is missing")
        rpc, mode = Rpc(endpoint), "rpc"
    manifest, binaries, metadata = collect(spec, rpc)
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".capture-", dir=output.parent))
    try:
        for name, data in binaries.items():
            (stage / name).write_bytes(data)
        (stage / "candidate.so").write_bytes(candidate)
        for name, value in (
            ("request.json", spec),
            ("rpc.json", rpc.trace),
            ("manifest.json", manifest),
        ):
            check.json_write(stage / name, value)
        report = dict(
            format=FORMAT,
            created_at=datetime.now(timezone.utc).isoformat(),
            source_mode=mode,
            metadata=metadata,
            artifact_sha256={p.name: check.digest(p) for p in stage.iterdir()},
            source_sha256={
                p: check.digest(check.ROOT / p) for p in ("capture.py", "upgrade.py")
            },
        )
        check.json_write(stage / "capture.json", report)
        verify_capture(stage)
        if output.exists():
            raise ValueError("output appeared during capture")
        stage.rename(output)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    print(
        f"Captured {len(metadata['account_order'])} accounts at slot {metadata['capture_context']['slot']} ({mode}); {output}"
    )
    return 0
