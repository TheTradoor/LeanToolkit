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
    data: Vec<u8>,
    accounts: Vec<FixtureAccount>,
}
#[derive(Serialize)]
struct Outcome {
    id: String,
    code: Option<u64>,
    accounts: Vec<FixtureAccount>,
    compute_units: u64,
    runtime_error: Option<String>,
}
// Preserve the actual builtin return-code variant; MissingAccount is a distinct runtime fault.
#[allow(deprecated)]
fn code(error: &TransactionError) -> Option<u64> {
    let TransactionError::InstructionError(_, error) = error else {
        return None;
    };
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
fn run(fixture: Fixture, binary: &[u8]) -> Result<Outcome, Box<dyn Error>> {
    if fixture.accounts.len() > 3 || fixture.data.len() > 136 {
        return Err("fixture exceeds account contract bounds".into());
    }
    // Public deterministic test keys, used only inside this fresh local VM.
    let keys: Vec<_> = (1..=3).map(|n| Keypair::new_from_array([n; 32])).collect();
    let payer = Keypair::new_from_array([240; 32]);
    let program = Address::new_from_array([9; 32]);
    let mut seen = HashSet::new();
    let mut ids = HashSet::new();
    let mut features = agave_feature_set::FeatureSet::all_enabled();
    if std::env::args().nth(3).as_deref() == Some("no-deplete") {
        features.deactivate(&agave_feature_set::deplete_cu_meter_on_vm_failure::id());
    }
    let mut svm = LiteSVM::new().with_feature_set(features).with_builtins();
    svm.add_program(program, binary)?;
    svm.airdrop(&payer.pubkey(), 1_000_000_000)
        .map_err(|e| format!("airdrop: {e:?}"))?;
    let mut metas = Vec::new();
    let mut signers: Vec<&Keypair> = vec![&payer];
    for account in &fixture.accounts {
        let address = Address::new_from_array(account.address);
        let key = keys
            .iter()
            .find(|key| key.pubkey() == address)
            .ok_or("unknown fixture address")?;
        if !seen.insert(address)
            || !ids.insert(&account.id)
            || account.data.len() > 64
            || account.executable
            || !(2_000_000..=1_000_000_000).contains(&account.lamports)
        {
            return Err("invalid or aliased account".into());
        }
        svm.set_account(
            address,
            Account {
                lamports: account.lamports,
                data: account.data.clone(),
                owner: Address::new_from_array(account.owner),
                executable: account.executable,
                rent_epoch: 0,
            },
        )?;
        metas.push(if account.writable {
            AccountMeta::new(address, account.signer)
        } else {
            AccountMeta::new_readonly(address, account.signer)
        });
        if account.signer {
            signers.push(key);
        }
    }
    let instruction = Instruction {
        program_id: program,
        accounts: metas,
        data: fixture.data,
    };
    let message = Message::new(&[instruction], Some(&payer.pubkey()));
    let transaction = Transaction::new(&signers, message, svm.latest_blockhash());
    let (code, compute_units, runtime_error) = match svm.send_transaction(transaction) {
        Ok(meta) => (Some(0), meta.compute_units_consumed, None),
        Err(error) => (
            code(&error.err),
            error.meta.compute_units_consumed,
            Some(format!("{:?}", error.err)),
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
    Ok(Outcome {
        id: fixture.id,
        code,
        accounts,
        compute_units,
        runtime_error,
    })
}
fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    if args.len() != 4 {
        return Err("usage: cu-mode-probe PROGRAM.so FIXTURES.jsonl default|no-deplete".into());
    }
    let binary = fs::read(&args[1])?;
    for line in fs::read_to_string(&args[2])?
        .lines()
        .filter(|line| !line.is_empty())
    {
        println!(
            "{}",
            serde_json::to_string(&run(serde_json::from_str(line)?, &binary)?)?
        );
    }
    Ok(())
}
