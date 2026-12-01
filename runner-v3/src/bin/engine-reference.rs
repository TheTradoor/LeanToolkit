//! Test-only sBPF interpreter reference. The Lean engine never invokes this binary.
use serde::Deserialize;
use serde_json::json;
use solana_sbpf::{
    ebpf,
    elf::Executable,
    error::{EbpfError, ProgramResult},
    memory_region::{AccessType, MemoryMapping, MemoryRegion},
    program::{BuiltinProgram, FunctionRegistry, SBPFVersion},
    verifier::RequisiteVerifier,
    vm::{CallFrame, Config, ContextObject, EbpfVm, ExecutionMode},
};
use std::{fs, ptr::NonNull, sync::Arc};

struct Context {
    remaining: u64,
    mapping: MemoryMapping,
}
impl ContextObject for Context {
    fn consume(&mut self, amount: u64) {
        self.remaining = self.remaining.saturating_sub(amount);
    }
    fn get_remaining(&self) -> u64 {
        self.remaining
    }
    fn active_mapping_ptr(&mut self) -> NonNull<MemoryMapping> {
        NonNull::from_mut(&mut self.mapping)
    }
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    format: String,
    memory: Vec<u8>,
    writable: bool,
    fuel: u64,
    trace_limit: u64,
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().collect();
    if args.len() != 3 {
        return Err("usage: engine-reference PROGRAM.bin INPUT.json".into());
    }
    let code = fs::read(&args[1])?;
    let input: Input = serde_json::from_slice(&fs::read(&args[2])?)?;
    if input.format != "lean-engine/input-v1"
        || input.memory.len() > 65536
        || input.fuel == 0
        || input.fuel > 100000
        || input.trace_limit > 256
    {
        return Err("invalid input".into());
    }
    let mut memory = input.memory.clone();
    let config = Config {
        enable_register_tracing: true,
        ..Config::default()
    };
    let version = SBPFVersion::V3;
    let loader = Arc::new(BuiltinProgram::<Context>::new_loader(config));
    let executable = Executable::<Context>::from_text_bytes(
        &code,
        loader.clone(),
        version,
        FunctionRegistry::default(),
    )?;
    executable.verify::<RequisiteVerifier>()?;
    let region = if input.writable {
        MemoryRegion::new(&raw mut memory[..], ebpf::MM_INPUT_START)
    } else {
        MemoryRegion::new(&raw const memory[..], ebpf::MM_INPUT_START)
    };
    // The byte buffer remains live and is not accessed until the VM/context are dropped.
    let mapping = unsafe { MemoryMapping::new(vec![region], executable.get_config(), version)? };
    let mut context = Context {
        remaining: input.fuel,
        mapping,
    };
    let mut vm = EbpfVm::new(loader, version, &mut context, 4096);
    vm.registers[1] = ebpf::MM_INPUT_START;
    let mut frames = vec![CallFrame::default(); executable.get_config().max_call_depth];
    let (steps, result) =
        vm.execute_program(&executable, &mut ExecutionMode::Interpreted, &mut frames);
    // The interpreter does not copy its final registers back to vm.registers.
    // A normal return's last trace entry is the pre-exit state; exit changes no GPR.
    let registers = vm
        .register_trace
        .last()
        .map(|r| r[..11].to_vec())
        .unwrap_or_default();
    let (code, fault, raw_error) = match result {
        ProgramResult::Ok(code) => (Some(code), None, None),
        ProgramResult::Err(error) => {
            let label = match &error {
                EbpfError::ExceededMaxInstructions => "instruction_budget_exhausted",
                EbpfError::ExecutionOverrun => "invalid_program_counter",
                EbpfError::AccessViolation(AccessType::Load, ..)
                | EbpfError::StackAccessViolation(AccessType::Load, ..) => "read_access_violation",
                EbpfError::AccessViolation(AccessType::Store, ..)
                | EbpfError::StackAccessViolation(AccessType::Store, ..) => {
                    "write_access_violation"
                }
                _ => return Err(format!("unmapped reference fault: {error:?}").into()),
            };
            (None, Some(label), Some(format!("{error:?}")))
        }
    };
    drop(vm);
    drop(context);
    println!(
        "{}",
        json!({"return_code":code, "fault":fault, "raw_error":raw_error,
        "steps":steps, "registers":registers, "staged_memory":memory,
        "memory":if code == Some(0) { &memory } else { &input.memory }})
    );
    Ok(())
}
