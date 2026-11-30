use litesvm::LiteSVM;
use serde::{Deserialize, Serialize};
use solana_account::Account;
use solana_address::Address;
use solana_instruction::{account_meta::AccountMeta, Instruction};
use solana_instruction_error::InstructionError;
use solana_keypair::Keypair;
use solana_message::Message;
use solana_signer::Signer;
use solana_transaction::Transaction;
use solana_transaction_error::TransactionError;
use std::{error::Error, fs, path::Path};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Fixture {
    id: String,
    kind: String,
    data: Vec<u8>,
    state: Vec<u8>,
    writable: bool,
}

#[derive(Serialize)]
struct Outcome {
    id: String,
    code: Option<u64>,
    data: Vec<u8>,
    lamports: u64,
    compute_units: u64,
    runtime_error: Option<String>,
    owner_unchanged: bool,
    executable_unchanged: bool,
}

fn error_code(error: &TransactionError) -> Option<u64> {
    let TransactionError::InstructionError(_, error) = error else {
        return None;
    };
    let builtin = match error {
        InstructionError::InvalidArgument => 2,
        InstructionError::InvalidInstructionData => 3,
        InstructionError::InvalidAccountData => 4,
        InstructionError::AccountDataTooSmall => 5,
        InstructionError::ArithmeticOverflow => 24,
        _ => return None,
    };
    Some(builtin << 32)
}

fn run(fixture: Fixture, programs: &Path) -> Result<Outcome, Box<dyn Error>> {
    if fixture.data.len() > 136 || fixture.state.len() > 64 {
        return Err("fixture exceeds supported bounds".into());
    }
    let filename = match fixture.kind.as_str() {
        "memcmp" => "memcmp.so",
        "arithmetic" => "arithmetic.so",
        _ => return Err("unsupported fixture kind".into()),
    };
    let program = Address::new_from_array([9; 32]);
    let state = Address::new_from_array([8; 32]);
    let payer = Keypair::new();
    // Each fixture starts in an independent VM, with transaction checks enabled.
    let mut svm = LiteSVM::new();
    svm.add_program(program, &fs::read(programs.join(filename))?)?;
    svm.airdrop(&payer.pubkey(), 1_000_000_000)
        .map_err(|e| format!("airdrop: {e:?}"))?;
    svm.set_account(
        state,
        Account {
            lamports: 2_000_000,
            data: fixture.state,
            owner: program,
            ..Default::default()
        },
    )?;
    let account_meta = if fixture.writable {
        AccountMeta::new(state, false)
    } else {
        AccountMeta::new_readonly(state, false)
    };
    let instruction = Instruction {
        program_id: program,
        accounts: vec![account_meta],
        data: fixture.data,
    };
    let message = Message::new(&[instruction], Some(&payer.pubkey()));
    let transaction = Transaction::new(&[&payer], message, svm.latest_blockhash());
    let (code, compute_units, runtime_error) = match svm.send_transaction(transaction) {
        Ok(meta) => (Some(0), meta.compute_units_consumed, None),
        Err(error) => (
            error_code(&error.err),
            error.meta.compute_units_consumed,
            Some(format!("{:?}", error.err)),
        ),
    };
    let after = svm.get_account(&state).ok_or("state account disappeared")?;
    Ok(Outcome {
        id: fixture.id,
        code,
        data: after.data,
        lamports: after.lamports,
        compute_units,
        runtime_error,
        owner_unchanged: after.owner == program,
        executable_unchanged: !after.executable,
    })
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    if args.len() != 3 {
        return Err("usage: lean-svm-check-runner PROGRAM_DIRECTORY FIXTURES.jsonl".into());
    }
    for line in fs::read_to_string(&args[2])?
        .lines()
        .filter(|line| !line.is_empty())
    {
        let fixture: Fixture = serde_json::from_str(line)?;
        let outcome = run(fixture, Path::new(&args[1]))?;
        println!("{}", serde_json::to_string(&outcome)?);
    }
    Ok(())
}
