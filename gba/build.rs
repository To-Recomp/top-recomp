//! Lifts the player's GBA ROM into Rust at build time (`nds-lift`'s GBA target). The generated code is derived from
//! the game: it goes to `OUT_DIR` and is never committed.
//!
//! ROM: `TOP_GBA_ROM`, else `gba_rom = "<path>"` in `config/local.toml`. Without a ROM the build still succeeds with
//! an empty provider (everything runs on the interpreter). `TOP_GBA_MAX_BLOCKS` caps the number of lifted blocks.
//!
//! Which blocks: only those whose entry address a scripted interpreter run executed (`TOP_GBA_COVER`, else
//! `config/gba-eu.cover`: runs of instruction addresses, no game bytes; see docs/gba.md). Lifting every discovered
//! block (`TOP_GBA_COVER=all`) needs about 30 GB of RAM in rustc. A missing cover file lifts nothing.
use std::path::{Path, PathBuf};

fn rom_path() -> Option<PathBuf> {
    println!("cargo:rerun-if-env-changed=TOP_GBA_ROM");
    println!("cargo:rerun-if-env-changed=TOP_GBA_MAX_BLOCKS");
    println!("cargo:rerun-if-env-changed=TOP_GBA_COVER");
    if let Ok(p) = std::env::var("TOP_GBA_ROM") {
        return Some(p.into());
    }
    let cfg = Path::new(env!("CARGO_MANIFEST_DIR")).join("../config/local.toml");
    println!("cargo:rerun-if-changed={}", cfg.display());
    let text = std::fs::read_to_string(cfg).ok()?;
    text.lines().find_map(|l| {
        let (k, v) = l.split_once('=')?;
        (k.trim() == "gba_rom").then(|| PathBuf::from(v.trim().trim_matches('"')))
    })
}

fn main() {
    let out = PathBuf::from(std::env::var("OUT_DIR").unwrap()).join("lifted");
    let _ = std::fs::remove_dir_all(&out);
    std::fs::create_dir_all(&out).unwrap();
    let mut opts = nds_lift::gen::Options::default();
    opts.max_blocks = std::env::var("TOP_GBA_MAX_BLOCKS").ok().and_then(|v| v.parse().ok());
    let cover = std::env::var("TOP_GBA_COVER").unwrap_or_else(|_| Path::new(env!("CARGO_MANIFEST_DIR")).join("../config/gba-eu.cover").display().to_string());
    if cover != "all" {
        println!("cargo:rerun-if-changed={cover}");
        let text = std::fs::read_to_string(&cover).unwrap_or_default();
        opts.only = Some(nds_lift::gen::parse_coverage(&text).expect("bad cover file"));
        opts.ram_windows = nds_lift::gen::parse_ram_windows(&text).expect("bad cover file");
    }
    match rom_path().and_then(|p| {
        println!("cargo:rerun-if-changed={}", p.display());
        std::fs::read(&p).ok()
    }) {
        Some(rom) => {
            let r = nds_lift::gen::generate_gba(&rom, &out, &opts).expect("lift failed");
            println!("cargo:warning=lifted {} blocks", r.blocks);
        }
        None => {
            std::fs::write(
                out.join("lifted.rs"),
                "#[derive(Default)]\npub struct Lifted;\nimpl gba::CodeProvider for Lifted {\n    fn find(&self, _pc: u32, _h: u64) -> Option<gba::BlockFn> { None }\n}\n",
            )
            .unwrap();
            println!("cargo:warning=no GBA ROM configured: interpreter only");
        }
    }
}
