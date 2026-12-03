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
    let elf_mode = args.get(1).is_some_and(|s| s == "--elf");
    let start = if elf_mode { 2 } else { 1 };
    if args.len() != start + 2 {
        return Err("usage: engine-reference [--elf] PROGRAM INPUT.json".into());
    }
    let code = fs::read(&args[start])?;
    let input: Input = serde_json::from_slice(&fs::read(&args[start + 1])?)?;
    if input.format != "lean-engine/input-v1"
        || input.memory.len() > 65536
        || input.fuel == 0
        || input.fuel > 100000
        || input.trace_limit > 256
    {
        return Err("invalid input".into());
    }
    let mut memory = input.memory.clone();
    let mut stack = vec![0u8; 4096 * 64];
    let config = Config {
        enable_register_tracing: true,
        stack_frame_size: 4096,
        max_call_depth: 64,
        ..Config::default()
    };
    let version = SBPFVersion::V3;
    let loader = Arc::new(BuiltinProgram::<Context>::new_loader(config));
    let executable = if elf_mode {
        Executable::<Context>::load(&code, loader.clone())?
    } else {
        Executable::<Context>::from_text_bytes(
            &code,
            loader.clone(),
            version,
            FunctionRegistry::default(),
        )?
    };
    if executable.get_sbpf_version() != version {
        return Err("expected sBPF V3".into());
    }
    let (text_address, text) = executable.get_text_bytes();
    let loaded = json!({"entry_pc": executable.get_entrypoint_instruction_offset(),
        "text_address": text_address, "text_bytes": text.len()});
    executable.verify::<RequisiteVerifier>()?;
    let region = if input.writable {
        MemoryRegion::new(&raw mut memory[..], ebpf::MM_INPUT_START)
    } else {
        MemoryRegion::new(&raw const memory[..], ebpf::MM_INPUT_START)
    };
    let stack_region = MemoryRegion::new(&raw mut stack[..], ebpf::MM_STACK_START);
    // Both buffers remain live and are not accessed until the VM/context are dropped.
    // V3 has contiguous fixed frames, with no V0-style address gaps.
    let mut regions = vec![stack_region, region];
    if elf_mode && !executable.get_ro_section().is_empty() {
        regions.push(executable.get_ro_region());
    }
    let mapping = unsafe { MemoryMapping::new(regions, executable.get_config(), version)? };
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
    let call_depth = vm.call_depth;
    let trace: Vec<_> = vm
        .register_trace
        .iter()
        .take(input.trace_limit as usize)
        .map(|r| json!({"pc":r[11], "registers": &r[..11]}))
        .collect();
    let (code, fault, raw_error) = match result {
        ProgramResult::Ok(code) => (Some(code), None, None),
        ProgramResult::Err(error) => {
            let label = match &error {
                EbpfError::DivideByZero => "division_by_zero",
                EbpfError::ExceededMaxInstructions => "instruction_budget_exhausted",
                EbpfError::ExecutionOverrun => "invalid_program_counter",
                EbpfError::CallDepthExceeded => "call_depth_exceeded",
                EbpfError::CallOutsideTextSegment => "call_outside_text_segment",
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
    let stack_words: Vec<_> = stack
        .chunks_exact(8)
        .enumerate()
        .filter_map(|(index, bytes)| {
            let value = u64::from_le_bytes(bytes.try_into().unwrap());
            (value != 0).then(|| json!({"offset":index * 8, "value":value}))
        })
        .collect();
    println!(
        "{}",
        json!({"return_code":code, "fault":fault, "raw_error":raw_error, "loaded":loaded,
        "steps":steps, "registers":registers, "staged_memory":memory,
        "call_depth":call_depth, "stack_words":stack_words, "trace":trace,
        "memory":if code == Some(0) { &memory } else { &input.memory }})
    );
    Ok(())
}
