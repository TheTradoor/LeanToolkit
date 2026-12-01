"""Derive the typed native caller from the exact on-chain caller source.

Only the monad and operation bindings change. No separate copy of its checks,
ordering, branches or arithmetic is maintained. This translation is tested,
not a proved compiler transformation.
"""
import re

BINDINGS = {
    "SolanaM.require": "require", "Input.parse3": "parse3",
    "loadU8": "loadU8", "loadU64": "loadU64", "pubkeyEq": "pubkeyEq",
    "AccountView.isWritable": "isWritable", "AccountView.isSigner": "isSigner",
    "AccountView.isExecutable": "isExecutable", "AccountView.dataLen": "dataLen",
    "AccountView.readDataU64": "readDataU64", "AccountView.writeDataU64": "writeDataU64",
    "checkedAdd64": "checkedAdd64", "stackAlloc": "stackAlloc",
    "CPI.writeMeta": "writeMeta", "CPI.writeAccountInfo": "writeAccountInfo",
    "CPI.writeInstruction": "writeInstruction", "sysInvokeSignedC": "invoke",
}


def translate(source):
    if source.count("namespace Caller") != 1 or source.count("end Caller") != 1:
        raise ValueError("unexpected CPI caller namespace")
    if source.count(": SolanaM Unit") != 1:
        raise ValueError("unexpected CPI caller monad")
    result = source.replace("import LeanSVM", "import CpiNative", 1)
    result = result.replace("namespace Caller", "namespace NativeCaller").replace("end Caller", "end NativeCaller")
    result = result.replace(": SolanaM Unit", ": CpiNative.M Unit")
    for old, new in BINDINGS.items():
        pattern = r"(?<![\w.])" + re.escape(old) + r"(?![\w.])"
        result, count = re.subn(pattern, "CpiNative." + new, result)
        if count == 0:
            raise ValueError(f"CPI caller binding missing: {old}")
    return result
