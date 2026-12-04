namespace LeanCompiler

/-- Word operations wrap at 64 bits. Division is unsigned; shifts mask to six bits. -/
inductive Binary where
  | add | sub | mul | div | mod | bitOr | bitAnd | bitXor | shl | shr | sar
  deriving Repr, BEq

/-- Locals are statically indexed. Addresses are byte offsets into the input buffer. -/
inductive Expr (locals : Nat) where
  | const (value : UInt64)
  | var (index : Fin locals)
  | binary (op : Binary) (left right : Expr locals)
  | load64 (offset : Expr locals)
  deriving Repr

inductive Comparison where
  | eq | ne | lt | le | gt | ge | slt | sle | sgt | sge | bits
  deriving Repr, BEq

structure Condition (locals : Nat) where
  op : Comparison
  left : Expr locals
  right : Expr locals
  deriving Repr

/-- Count is a compile-time bound, at most 16. A return exits the whole program. -/
inductive Stmt (locals : Nat) where
  | skip
  | assign (index : Fin locals) (value : Expr locals)
  | store64 (offset value : Expr locals)
  | seq (first second : Stmt locals)
  | ite (condition : Condition locals) (yes no : Stmt locals)
  | repeat (count : Nat) (body : Stmt locals)
  | ret (code : Expr locals)
  deriving Repr

def block (statements : List (Stmt n)) : Stmt n :=
  statements.foldr Stmt.seq Stmt.skip

end LeanCompiler
