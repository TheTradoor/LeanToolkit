"""Reject ambiguous state, broken program linkage, and rehashed forged capture artifacts."""

from argparse import Namespace
import base64
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import accounts
import capture
import check
import upgrade
from scripts.check_capture import fixture_trace, fixture_server, rpc_account


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.binary = b"\x7fELF\x02\x01" + bytes(42) + bytes([3, 0, 0, 0]) + bytes(12)
        account = dict(
            id="state",
            address=accounts.KEYS[0],
            owner=[10] * 32,
            signer=True,
            writable=True,
            lamports=2_000_000,
            executable=False,
            data=[1, 2],
        )
        after = deepcopy(account)
        after["data"] = [2, 2]
        self.manifest = dict(
            format=upgrade.FORMAT,
            program_id=[10] * 32,
            dependencies=[],
            fixtures=[
                dict(
                    id="capture/test",
                    accounts=[account],
                    data=[0],
                    program_accounts=[],
                    expected=dict(
                        code=0, runtime_error=None, accounts=[after], return_data=None
                    ),
                )
            ],
        )
        self.spec, self.trace = fixture_trace(self.manifest, [self.binary])

    def collect(self, spec=None, trace=None):
        return capture.collect(
            spec or self.spec, capture.Recording(trace or self.trace)
        )

    def test_base58_roundtrip_including_leading_zeroes(self):
        for key in ([0] * 32, [0, 0] + [1] * 30, [255] * 32, *accounts.KEYS):
            self.assertEqual(capture.address(capture.base58(key)), key)
        for bad in ("0" * 32, "1" * 31, "1" * 33, "z" * 44, [], True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                capture.address(bad)

    def test_single_final_batch_drives_all_state(self):
        manifest, binaries, metadata = self.collect()
        self.assertEqual(manifest, self.manifest)
        self.assertEqual(binaries["baseline.so"], self.binary)
        self.assertEqual(metadata["capture_context"]["slot"], 101)
        self.assertEqual(metadata["programs"][0]["last_deploy_slot"], 50)
        self.assertIsNone(metadata["programs"][0]["upgrade_authority"])

    def test_fixed_dependency_is_captured_in_same_batch(self):
        m = deepcopy(self.manifest)
        m["dependencies"] = [dict(address=[11] * 32, binary="dependency-0.so")]
        m["fixtures"][0]["program_accounts"] = [[11] * 32]
        spec, trace = fixture_trace(m, [self.binary, self.binary])
        got, binaries, metadata = self.collect(spec, trace)
        self.assertEqual(got, m)
        self.assertEqual(len(metadata["account_order"]), 5)
        self.assertEqual(binaries["dependency-0.so"], self.binary)

    def test_legacy_loader_binary_is_captured_without_programdata(self):
        spec, trace = fixture_trace(self.manifest, [self.binary], legacy=True)
        got, binaries, metadata = self.collect(spec, trace)
        self.assertEqual(got, self.manifest)
        self.assertIsNone(metadata["programs"][0]["programdata"])

    def test_programdata_authority_some_uses_fixed_45_byte_offset(self):
        trace = deepcopy(self.trace)
        raw = (
            (3).to_bytes(4, "little")
            + (50).to_bytes(8, "little")
            + b"\1"
            + bytes([7] * 32)
            + self.binary
        )
        trace[2]["response"]["result"]["value"][-1] = rpc_account(raw, capture.LOADER)
        _, binaries, metadata = self.collect(trace=trace)
        self.assertEqual(binaries["baseline.so"], self.binary)
        self.assertEqual(
            metadata["programs"][0]["upgrade_authority"], capture.base58([7] * 32)
        )

    def test_missing_truncated_wrong_encoding_or_invalid_amount_rejected(self):
        for bad in (
            None,
            {"space": 9},
            {"data": ["!", "base64"]},
            {"data": ["", "base58"]},
            {"lamports": True},
            {"lamports": 0},
            {"executable": True},
            {"owner": "not-a-key"},
        ):
            trace = deepcopy(self.trace)
            values = trace[2]["response"]["result"]["value"]
            values[0] = None if bad is None else values[0] | bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.collect(trace=trace)

    def test_partial_batch_and_older_context_rejected(self):
        for mutation in ("count", "slot", "id", "jsonrpc"):
            trace = deepcopy(self.trace)
            response = trace[2]["response"]
            if mutation == "count":
                response["result"]["value"].pop()
            if mutation == "slot":
                response["result"]["context"]["slot"] = 99
            if mutation == "id":
                response["id"] = True
            if mutation == "jsonrpc":
                response["jsonrpc"] = "1.0"
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.collect(trace=trace)

    def test_changed_program_linkage_is_rejected(self):
        trace = deepcopy(self.trace)
        trace[2]["response"]["result"]["value"][1] = rpc_account(
            (2).to_bytes(4, "little") + bytes([201] * 32), capture.LOADER, True
        )
        with self.assertRaisesRegex(ValueError, "linkage"):
            self.collect(trace=trace)

    def test_bad_programdata_owner_tag_option_and_future_deployment_rejected(self):
        for mutation in ("owner", "tag", "option", "future", "elf", "executable"):
            trace = deepcopy(self.trace)
            pd = trace[2]["response"]["result"]["value"][-1]
            raw = bytearray(base64.b64decode(pd["data"][0]))
            if mutation == "owner":
                pd["owner"] = capture.base58([0] * 32)
            if mutation == "tag":
                raw[0] = 1
            if mutation == "option":
                raw[12] = 2
            if mutation == "future":
                raw[4:12] = (102).to_bytes(8, "little")
            if mutation == "elf":
                raw[45] = 0
            if mutation == "executable":
                pd["executable"] = True
            pd["data"][0] = base64.b64encode(raw).decode()
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.collect(trace=trace)

    def test_wrong_cluster_alias_and_unavailable_signer_rejected(self):
        for mutation in (
            "genesis",
            "alias",
            "signer",
            "dependency",
            "expectation",
            "resize",
        ):
            spec = deepcopy(self.spec)
            if mutation == "genesis":
                spec["expected_genesis_hash"] = capture.base58([101] * 32)
            if mutation == "alias":
                spec["fixture"]["accounts"] *= 2
            if mutation == "signer":
                spec["fixture"]["accounts"][0]["address"] = capture.base58([4] * 32)
            if mutation == "dependency":
                spec["dependencies"] = [spec["program_id"]]
            if mutation == "expectation":
                spec["fixture"]["expected"]["accounts"] = []
            if mutation == "resize":
                spec["fixture"]["expected"]["accounts"][0]["data"] = [1]
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.collect(spec)

    def test_unsupported_loader_and_programdata_alias_rejected(self):
        for mutation in ("loader", "alias"):
            trace = deepcopy(self.trace)
            program = trace[1]["response"]["result"]["value"][0]
            if mutation == "loader":
                program["owner"] = capture.base58([0] * 32)
            else:
                program["data"][0] = base64.b64encode(
                    (2).to_bytes(4, "little") + bytes(accounts.KEYS[0])
                ).decode()
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.collect(trace=trace)

    def test_unsafe_rpc_url_or_redirect_rejected(self):
        for url in (
            "http://example.com",
            "file:///tmp/a",
            "https://user:secret@example.com",
            "https://example.com/#secret",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                capture.Rpc(url)
        with self.assertRaises(ValueError):
            capture.NoRedirect().redirect_request(
                None, None, 302, "", {}, "https://elsewhere.example"
            )

    def save(self, path):
        check.json_write(path / "request.json", self.spec)
        check.json_write(path / "rpc.json", self.trace)
        (path / "candidate.so").write_bytes(self.binary)
        args = Namespace(
            request=path / "request.json",
            candidate=path / "candidate.so",
            output=path / "bundle",
            rpc_recording=path / "rpc.json",
            rpc_url_env="LEANTOOLKIT_RPC_URL",
        )
        capture.capture(args)
        return args

    def test_recording_import_verifies_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            args = self.save(Path(temp))
            self.assertEqual(
                capture.verify_capture(args.output)["source_mode"], "recording"
            )
            with self.assertRaises(ValueError):
                capture.capture(args)

    def test_manifest_and_binary_tampering_rejected_even_after_rehash(self):
        for name in ("manifest.json", "baseline.so"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                args = self.save(Path(temp))
                out = args.output
                if name == "baseline.so":
                    (out / name).write_bytes(self.binary + b"changed")
                else:
                    manifest = upgrade.load_manifest(out / name)
                    manifest["fixtures"][0]["expected"]["accounts"][0]["data"][0] = 9
                    check.json_write(out / name, manifest)
                report = json.loads((out / "capture.json").read_text())
                report["artifact_sha256"][name] = check.digest(out / name)
                check.json_write(out / "capture.json", report)
                with self.assertRaises(ValueError):
                    capture.verify_capture(out)

    def test_live_http_transport_omits_endpoint_and_secrets(self):
        with fixture_server(self.trace) as (url, requests):
            rpc = capture.Rpc(url + "?token=must-not-be-saved")
            manifest, _, _ = capture.collect(self.spec, rpc)
            self.assertEqual(manifest, self.manifest)
            self.assertEqual(len(requests), 3)
            self.assertNotIn("must-not-be-saved", json.dumps(rpc.trace))

    def test_failed_capture_leaves_no_output(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            self.trace[2]["response"]["result"]["value"][0] = None
            with self.assertRaises(ValueError):
                self.save(path)
            self.assertFalse((path / "bundle").exists())


if __name__ == "__main__":
    unittest.main()
