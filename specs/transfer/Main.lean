import Transfer
open Lean
def main (args : List String) : IO UInt32 := do
  let a := args.toArray
  if a.size != 6 then
    IO.eprintln "usage: transfer-spec SENDER RECEIVER AMOUNT SIGNER AUTHORITY ROLLBACK (flags: 0 or 1)"
    return 2
  let some sender := a[0]!.toNat? | return 2
  let some receiver := a[1]!.toNat? | return 2
  let some amount := a[2]!.toNat? | return 2
  if sender > Transfer.maxU64 || receiver > Transfer.maxU64 || amount > Transfer.maxU64 then return 2
  if (a.extract 3 6).any (fun s => s != "0" && s != "1") then return 2
  let result := Transfer.run ⟨sender, receiver, amount, a[3]! == "1", a[4]! == "1", a[5]! == "1"⟩
  IO.println (Json.compress (Json.mkObj [("code", toJson (result.code * 4294967296)),
    ("sender", toJson result.sender), ("receiver", toJson result.receiver)]))
  return 0
