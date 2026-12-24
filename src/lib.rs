//! e3d draws glTF scenes on the processor. COMMANDS.md is the contract, LOOK.md the look.

pub mod load {
    pub mod check;
    mod check_mesh;
    mod check_node;
    pub mod open;
    mod picture;
    mod schema;
}

pub mod show {
    pub mod look;
}

/// True when `make faults` planted this fault. A normal build has none and always says false.
pub fn fault(name: &str) -> bool {
    cfg!(feature = "faults") && std::env::var("E3D_FAULT").is_ok_and(|f| f == name)
}
