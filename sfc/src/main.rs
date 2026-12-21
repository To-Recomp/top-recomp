//! Tales of Phantasia (SFC) player: the engine of `snes-core` with the player's ROM lifted at build time.
mod lifted {
    include!(concat!(env!("OUT_DIR"), "/lifted/lifted.rs"));
}

fn main() {
    if let Err(e) = snes_frontend::cli::run("top-sfc", Some(&lifted::Lifted)) {
        eprintln!("{e}");
        std::process::exit(1);
    }
}
