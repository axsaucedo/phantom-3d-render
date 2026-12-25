//! e3d draws glTF scenes, on the processor or through Metal. COMMANDS.md is the contract, LOOK.md the look.

pub mod load {
    pub mod check;
    mod check_mesh;
    mod check_node;
    pub mod open;
    mod picture;
    pub mod read;
    mod schema;
}

pub mod scene {
    pub mod animate;
    pub mod commands;
    pub mod file;
    pub mod tree;
    pub mod world;
}

pub mod draw {
    pub mod fill;
    pub mod light;
    pub mod shapes;
    pub mod surface;
    pub mod texture;
    pub mod view;
}

pub mod gpu {
    pub mod draw;
    #[cfg_attr(not(target_os = "macos"), path = "none.rs")]
    mod metal;
    mod pack;
}

pub mod show {
    pub mod compare;
    pub mod files;
    pub mod film;
    pub mod look;
    mod map;
    pub mod pane;
    pub mod report;
    pub mod stage;
    pub mod view;
}

pub mod command;
mod help;
pub mod scripts;

/// True when `make faults` planted this fault. A normal build has none and always says false.
pub fn fault(name: &str) -> bool {
    // Asked for each pixel, so the variable is read once.
    static PLANTED: std::sync::LazyLock<String> = std::sync::LazyLock::new(|| std::env::var("E3D_FAULT").unwrap_or_default());
    cfg!(feature = "faults") && *PLANTED == name
}
