use litesvm::LiteSVM;
fn main() {
    // LiteSVM::new() calls into_basic(), which selects this pinned feature set.
    let features = LiteSVM::mainnet_feature_set().runtime_features();
    println!(
        "{}",
        serde_json::json!({
            "virtual_address_space_adjustments": features.virtual_address_space_adjustments,
            "account_data_direct_mapping": features.account_data_direct_mapping,
            "deplete_cu_meter_on_vm_failure": features.deplete_cu_meter_on_vm_failure
        })
    );
}
