//! Lifts the player's SFC ROM into Rust at build time (`snes-lift`). The generated code is derived from the
//! game: it goes to `OUT_DIR` and is never committed.
//!
//! ROM: `TOP_SFC_ROM`, else `sfc_rom = "<path>"` in `config/local.toml`. Seeds (addresses and modes only, no game
//! bytes): `TOP_SFC_SEEDS`, else `config/sfc-jp.seeds`. Without a ROM the build still succeeds with an empty
//! provider (everything runs on the interpreter). `TOP_SFC_MAX_BLOCKS` caps the number of lifted blocks.
use std::path::{Path, PathBuf};

fn rom_path() -> Option<PathBuf> {
    println!("cargo:rerun-if-env-changed=TOP_SFC_ROM");
    println!("cargo:rerun-if-env-changed=TOP_SFC_MAX_BLOCKS");
    println!("cargo:rerun-if-env-changed=TOP_SFC_SEEDS");
    if let Ok(p) = std::env::var("TOP_SFC_ROM") {
        return Some(p.into());
    }
    let cfg = Path::new(env!("CARGO_MANIFEST_DIR")).join("../config/local.toml");
    println!("cargo:rerun-if-changed={}", cfg.display());
    let text = std::fs::read_to_string(cfg).ok()?;
    text.lines().find_map(|l| {
        let (k, v) = l.split_once('=')?;
        (k.trim() == "sfc_rom").then(|| PathBuf::from(v.trim().trim_matches('"')))
    })
}

fn main() {
    let out = PathBuf::from(std::env::var("OUT_DIR").unwrap()).join("lifted");
    let _ = std::fs::remove_dir_all(&out);
    std::fs::create_dir_all(&out).unwrap();
    let mut opts = snes_lift::Options::default();
    opts.max_blocks = std::env::var("TOP_SFC_MAX_BLOCKS").ok().and_then(|v| v.parse().ok());
    let seeds_path = std::env::var("TOP_SFC_SEEDS")
        .map(PathBuf::from)
        .unwrap_or_else(|_| Path::new(env!("CARGO_MANIFEST_DIR")).join("../config/sfc-jp.seeds"));
    println!("cargo:rerun-if-changed={}", seeds_path.display());
    match rom_path().and_then(|p| {
        println!("cargo:rerun-if-changed={}", p.display());
        std::fs::read(&p).ok()
    }) {
        Some(rom) => {
            let seeds = std::fs::read_to_string(&seeds_path).unwrap_or_default();
            let seeds = snes_lift::seeds::parse_seeds(&seeds).expect("bad seeds file");
            let r = snes_lift::generate(&rom, &seeds, &out, &opts).expect("lift failed");
            println!("cargo:warning=lifted {} blocks, {} instructions", r.blocks, r.insns);
        }
        None => {
            std::fs::write(out.join("lifted.rs"), snes_lift::gen::EMPTY_PROVIDER).unwrap();
            println!("cargo:warning=no SFC ROM configured: interpreter only");
        }
    }
}
