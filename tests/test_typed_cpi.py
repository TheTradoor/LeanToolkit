from copy import deepcopy
from pathlib import Path
import unittest

import cpi
from scripts.cpi_fixtures import controls
from scripts.native_cpi_source import translate


class TypedCpiTests(unittest.TestCase):
    def observation(self):
        f = controls()[1]["fixtures"][0]
        m = cpi.expected_observation(deepcopy(f["expected"])) | dict(id=f["id"], model_limitations=[])
        return f, m

    def test_fault_class_and_program_code_are_distinct(self):
        f, m = self.observation()
        self.assertTrue(cpi.compare([f], [m], [m])[0]["passed"])
        for code, error in ((2 << 32, "InstructionError(0, InvalidArgument)"),
                            (None, "InstructionError(0, OtherFault)")):
            bad = m | dict(code=code, runtime_error=error)
            self.assertFalse(cpi.compare([f], [bad], [m])[0]["passed"])
            self.assertFalse(cpi.compare([f], [m], [bad])[0]["passed"])

    def test_failure_partial_writes_and_model_limitations_are_rejected(self):
        f, m = self.observation()
        bad = deepcopy(m)
        bad["accounts"][0]["data"][32] += 1
        self.assertFalse(cpi.compare([f], [bad], [bad])[0]["passed"])
        self.assertFalse(cpi.compare([f], [m | dict(model_limitations=["gap"])], [m])[0]["passed"])

    def test_native_source_tracks_caller_operations_and_rejects_missing_bindings(self):
        source = (Path(__file__).resolve().parents[1] / "examples/cpi/Caller.lean").read_text()
        native = translate(source)
        self.assertIn("CpiNative.invoke buf infos 2 0 0", native)
        self.assertIn("CpiNative.require (op != 3)", native)
        with self.assertRaises(ValueError):
            translate(source.replace("sysInvokeSignedC", "differentCall"))


if __name__ == "__main__":
    unittest.main()
