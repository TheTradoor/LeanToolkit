import LeanCompiler
open Lean LeanCompiler

private def unwrap (x : Except String α) : IO α :=
  match x with | .ok a => pure a | .error e => throw (IO.userError e)

private def ensure (condition : Bool) (message : String) : IO Unit :=
  unless condition do throw (IO.userError message)

private def check (name : String) (p : Stmt n) (input := ByteArray.empty)
    (writable := true) (expected : Option Engine.Outcome := none) : IO Unit := do
  let source ← unwrap (Source.interpret p input writable)
  let compiled ← unwrap (compile p)
  let raw ← unwrap (Engine.execute compiled.bytecode input writable 100000 0)
  let elf ← unwrap (Engine.Elf.execute compiled.elf input writable 100000 0)
  for result in [raw, elf] do
    ensure (result.outcome == source.outcome) s!"{name}: outcome {repr result.outcome} != {repr source.outcome}"
    ensure (result.state.memory == source.staged) s!"{name}: staged memory"
    ensure (Engine.commit input result == source.committed) s!"{name}: commit"
  if let some outcome := expected then
    ensure (source.outcome == outcome) s!"{name}: independent expected outcome"
  ensure (raw.state.steps == elf.state.steps) s!"{name}: raw/ELF steps"
  ensure (compiled.stackBytes ≤ 4096) s!"{name}: frame bound"

private def rejected (p : Stmt n) : IO Unit :=
  match compile p with
  | .error _ => pure ()
  | .ok _ => throw (IO.userError "unsupported program accepted")

private def nested (depth : Nat) : Expr 0 :=
  match depth with
  | 0 => .const 1
  | n+1 => .binary .add (.const 1) (nested n)

private def tree (depth : Nat) (leaf : Stmt 0) : Stmt 0 :=
  match depth with | 0 => leaf | n+1 => .seq (tree n leaf) (tree n leaf)

def main : IO Unit := do
  let values : List UInt64 := [0,1,2,31,32,63,64,65,2147483647,2147483648,
    4294967295,4294967296,9223372036854775807,9223372036854775808,
    18446744071562067967,18446744071562067968,18446744073709551614,18446744073709551615]
  let ops : List Binary := [.add,.sub,.mul,.div,.mod,.bitOr,.bitAnd,.bitXor,.shl,.shr,.sar]
  let comparisons : List Comparison := [.eq,.ne,.lt,.le,.gt,.ge,.slt,.sle,.sgt,.sge,.bits]
  let mut count := 0
  for a in values do
    check "literal" (.ret (.const a) : Stmt 0) (expected := some (.returned a))
    count := count+1
    for b in values do
      for op in ops do
        check s!"{repr op}/{a}/{b}" (.ret (.binary op (.const a) (.const b)) : Stmt 0)
        count := count+1
      for op in comparisons do
        check s!"branch {repr op}/{a}/{b}"
          (.ite ⟨op,.const a,.const b⟩ (.ret (.const 17)) (.ret (.const 29)) : Stmt 0)
        count := count+1
  let mut seed : UInt64 := 0x16a4b7
  for _ in [:100] do
    seed := seed * 6364136223846793005 + 1442695040888963407
    let a := seed
    seed := seed * 6364136223846793005 + 1442695040888963407
    for op in ops do
      check "generated nested expression" (.ret (.binary op
        (.binary .bitXor (.const a) (.const seed))
        (.binary .add (.const seed) (.const 7))) : Stmt 0)
      count := count+1
  let bytes := ByteArray.mk (Array.range 65536 |>.map fun n => (n % 251).toUInt8)
  for size in [0,7,8,9,16,64,65536] do
    let input := bytes.extract 0 size
    for offset in [0,1,7,8,(size-8).toUInt64,size.toUInt64,65528,65529,
        18446744056529682432,18446744065119617024,18446744073709551615] do
      check "load bounds" (.ret (.load64 (.const offset)) : Stmt 0) input
      count := count+1
      for writable in [true,false] do
        check "store bounds" (.store64 (.const offset) (.const 9223372036854775809) : Stmt 0) input writable
        count := count+1
  for loops in [0,1,2,16] do
    let p : Stmt 2 := block [
      .repeat loops (.repeat loops (.assign 0 (.binary .add (.var 0) (.const 1)))),
      .assign 1 (.binary .mul (.var 0) (.const 3)), .ret (.var 1)]
    check "nested loops and zero locals" p (expected := some (.returned (loops*loops*3).toUInt64))
    check "early return" (.repeat loops (.ret (.const 19)) : Stmt 0)
      (expected := some (.returned (if loops == 0 then 0 else 19)))
    count := count+2
  check "deep spills" (.ret (nested 60)) (expected := some (.returned 61))
  check "maximum local index" (.ret (.var 63) : Stmt 64) (expected := some (.returned 0))
  check "invalid offset value faults first"
    (.store64 (.const 18446744073709551615) (.binary .div (.const 3) (.const 0)) : Stmt 0)
    (expected := some (.fault .divideByZero))
  let input := bytes.extract 0 16
  let firstWrite : Stmt 0 := .store64 (.const 0) (.const 99)
  for ending in [Stmt.ret (.const 1), .ret (.binary .div (.const 1) (.const 0)),
      .ret (.load64 (.const 15)), .store64 (.const 15) (.const 1)] do
    check "late rollback" (.seq firstWrite ending) input
    count := count+1
  -- Source-node and target-instruction budgets have different units.
  let p := Stmt.seq firstWrite (.repeat 16 (.repeat 16 .skip))
  let compiled ← unwrap (compile p)
  let execution ← unwrap (Engine.execute compiled.bytecode input true 24 0)
  ensure (execution.outcome == .fault .budget && Engine.commit input execution == input &&
    execution.state.memory != input) "target fuel rollback after a staged write"
  let source ← unwrap (Source.interpret p input true 8)
  ensure (source.outcome == .fault .budget && source.committed == input && source.staged != input)
    "source budget rollback after a staged write"
  rejected (.skip : Stmt 65)
  rejected (.repeat 17 .skip : Stmt 0)
  rejected (.ite ⟨.eq,.const 0,.const 0⟩ .skip (.repeat 17 .skip) : Stmt 0)
  rejected (.ret (nested 65))
  rejected (tree 11 .skip)
  rejected (tree 9 (.ret (.binary .add (.const 9223372036854775808) (.const 4294967296))))
  IO.println (Json.mkObj [("format",toJson "lean-compiler/tests-v1"),
    ("differential_cases",toJson (count+3)), ("target_paths_per_case",toJson (2 : Nat)),
    ("budget_rollback_controls",toJson (2 : Nat)), ("rejection_controls",toJson (6 : Nat)),
    ("status",toJson "pass"), ("equivalence_proof",toJson false)]).compress
