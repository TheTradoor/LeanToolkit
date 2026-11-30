//! Fresh, signed local transactions for an explicit program registry and fixtures.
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
use std::{collections::HashSet, error::Error, fs};

#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct FixtureAccount {
    id: String,
    address: [u8; 32],
    owner: [u8; 32],
    signer: bool,
    writable: bool,
    lamports: u64,
    executable: bool,
    data: Vec<u8>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Fixture {
    id: String,
    program_id: [u8; 32],
    data: Vec<u8>,
    accounts: Vec<FixtureAccount>,
    program_accounts: Vec<[u8; 32]>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Program {
    address: [u8; 32],
    binary: String,
}
#[derive(Serialize)]
struct ReturnData {
    program_id: [u8; 32],
    data: Vec<u8>,
}
#[derive(Serialize)]
struct Outcome {
    id: String,
    code: Option<u64>,
    accounts: Vec<FixtureAccount>,
    compute_units: u64,
    runtime_error: Option<String>,
    logs: Vec<String>,
    return_data: Option<ReturnData>,
}
#[allow(deprecated)]
fn code(error: &TransactionError) -> Option<u64> {
    let TransactionError::InstructionError(_, error) = error else {
        return None;
    };
    if let InstructionError::Custom(value) = error {
        return Some(if *value == 0 {
            1 << 32
        } else {
            u64::from(*value)
        });
    }
    let value = match error {
        InstructionError::InvalidArgument => 2,
        InstructionError::InvalidInstructionData => 3,
        InstructionError::InvalidAccountData => 4,
        InstructionError::AccountDataTooSmall => 5,
        InstructionError::IncorrectProgramId => 7,
        InstructionError::MissingRequiredSignature => 8,
        InstructionError::NotEnoughAccountKeys => 11,
        InstructionError::ArithmeticOverflow => 24,
        _ => return None,
    };
    Some(value << 32)
}
fn run(fixture: Fixture, programs: &[(Address, Vec<u8>)]) -> Result<Outcome, Box<dyn Error>> {
    if fixture.accounts.len() > 32
        || fixture.program_accounts.len() > 8
        || fixture.data.len() > 1024
    {
        return Err("fixture exceeds supported bounds".into());
    }
    let payer = Keypair::new_from_array([240; 32]);
    let keys: Vec<_> = (1..=3).map(|n| Keypair::new_from_array([n; 32])).collect();
    let program = Address::new_from_array(fixture.program_id);
    let registered: HashSet<_> = programs.iter().map(|(address, _)| *address).collect();
    if !registered.contains(&program) || registered.contains(&payer.pubkey()) {
        return Err("unregistered entrypoint or payer/program collision".into());
    }
    let mut svm = LiteSVM::new();
    for (address, binary) in programs {
        svm.add_program(*address, binary)?;
    }
    svm.airdrop(&payer.pubkey(), 1_000_000_000)
        .map_err(|e| format!("airdrop: {e:?}"))?;
    let mut metas = Vec::new();
    let mut seen = HashSet::new();
    let mut ids = HashSet::new();
    let mut signers: Vec<&Keypair> = vec![&payer];
    for account in &fixture.accounts {
        let address = Address::new_from_array(account.address);
        if !seen.insert(address)
            || !ids.insert(&account.id)
            || registered.contains(&address)
            || address == payer.pubkey()
            || account.executable
            || account.data.len() > 4096
            || !(50_000_000..=1_000_000_000).contains(&account.lamports)
        {
            return Err("invalid account, alias, rent funding, or program/payer collision".into());
        }
        if account.signer {
            signers.push(
                keys.iter()
                    .find(|key| key.pubkey() == address)
                    .ok_or("signer is outside the public test-key catalog")?,
            );
        }
        svm.set_account(
            address,
            Account {
                lamports: account.lamports,
                data: account.data.clone(),
                owner: Address::new_from_array(account.owner),
                executable: false,
                rent_epoch: 0,
            },
        )?;
        metas.push(if account.writable {
            AccountMeta::new(address, account.signer)
        } else {
            AccountMeta::new_readonly(address, account.signer)
        });
    }
    for address in fixture.program_accounts {
        let address = Address::new_from_array(address);
        if !registered.contains(&address) || !seen.insert(address) || address == program {
            return Err("invalid or aliased executable program account".into());
        }
        metas.push(AccountMeta::new_readonly(address, false));
    }
    let instruction = Instruction {
        program_id: program,
        accounts: metas,
        data: fixture.data,
    };
    let transaction = Transaction::new(
        &signers,
        Message::new(&[instruction], Some(&payer.pubkey())),
        svm.latest_blockhash(),
    );
    let (code, error, meta) = match svm.send_transaction(transaction) {
        Ok(meta) => (Some(0), None, meta),
        Err(error) => (
            code(&error.err),
            Some(format!("{:?}", error.err)),
            error.meta,
        ),
    };
    let mut accounts = Vec::new();
    for mut initial in fixture.accounts {
        let after = svm
            .get_account(&Address::new_from_array(initial.address))
            .ok_or("account disappeared")?;
        initial.data = after.data;
        initial.lamports = after.lamports;
        initial.owner = after.owner.to_bytes();
        initial.executable = after.executable;
        accounts.push(initial);
    }
    let return_data = if meta.return_data.data.is_empty() {
        None
    } else {
        Some(ReturnData {
            program_id: meta.return_data.program_id.to_bytes(),
            data: meta.return_data.data,
        })
    };
    Ok(Outcome {
        id: fixture.id,
        code,
        accounts,
        runtime_error: error,
        compute_units: meta.compute_units_consumed,
        logs: meta.logs,
        return_data,
    })
}
fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    if args.len() != 3 {
        return Err("usage: program-runner PROGRAMS.json FIXTURES.jsonl".into());
    }
    let specs: Vec<Program> = serde_json::from_str(&fs::read_to_string(&args[1])?)?;
    if specs.is_empty() || specs.len() > 9 {
        return Err("expected 1..9 programs".into());
    }
    let mut seen = HashSet::new();
    let mut programs = Vec::new();
    for spec in specs {
        let address = Address::new_from_array(spec.address);
        if !seen.insert(address) {
            return Err("duplicate program ID".into());
        }
        let bytes = fs::read(spec.binary)?;
        if bytes.len() > 10 * 1024 * 1024 {
            return Err("program exceeds 10 MiB".into());
        }
        programs.push((address, bytes));
    }
    for line in fs::read_to_string(&args[2])?
        .lines()
        .filter(|line| !line.is_empty())
    {
        println!(
            "{}",
            serde_json::to_string(&run(serde_json::from_str(line)?, &programs)?)?
        );
    }
    Ok(())
}
