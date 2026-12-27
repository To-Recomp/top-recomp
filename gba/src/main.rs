//! Tales of Phantasia (GBA) player: the engine of `nds-core` with the player's ROM lifted at build time.
use gba_frontend::{run_headless, run_repl, run_windowed, HeadlessOpts, Poke, Script, WindowOpts};
use nds_frontend::save::{load_save, save_path_for};
use std::path::PathBuf;

mod lifted {
    include!(concat!(env!("OUT_DIR"), "/lifted/lifted.rs"));
}

const USAGE: &str = "usage: top-gba <rom.gba> [--interp] [--headless] [--frames N] [--dump-every K] [--dump-from N] \
[--verify N] [--dump-dir DIR] [--script FILE] [--wav FILE] [--stats] [--no-audio] [--scale N] [--fullscreen] [--window] [--speed X] [--save FILE] \
[--coverage FILE] [--hash-log FILE] [--slice-log FILE] [--poke FRAME:ADDR:VAL]... [--repl]\n\
--repl: commands on stdin (see gba-frontend/src/repl.rs), replies on stdout.\n\
Headless and scripted runs touch a save only when --save names one; windowed play keeps <rom>.sav.\n\
--window opens the window even with --script/--frames/--wav/--poke: the script replaces keyboard and pad, --frames closes the window,\n\
--wav records what is sent to the sound device. Window: F11 or Alt+Enter toggles fullscreen, Tab held = 4x speed; --speed X sets the speed (1 = real time, 0 = unlimited, no sound).";

fn main() {
    if let Err(e) = real_main() {
        eprintln!("{e}");
        std::process::exit(1);
    }
}

fn real_main() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let mut rom: Option<PathBuf> = None;
    let (mut headless, mut interp, mut frames_given, mut window) = (false, false, false, false);
    let mut repl = false;
    let mut h = HeadlessOpts { frames: 600, ..Default::default() };
    let mut w = WindowOpts::default();
    let mut save: Option<PathBuf> = None;
    while let Some(a) = args.next() {
        let mut val = |n: &str| args.next().ok_or(format!("{n} needs a value\n{USAGE}"));
        match a.as_str() {
            "--headless" => headless = true,
            "--repl" => repl = true,
            "--window" => window = true,
            "--fullscreen" => w.fullscreen = true,
            "--speed" => w.speed = val("--speed")?.parse().ok().filter(|s: &f64| *s >= 0.0 && s.is_finite()).ok_or("bad --speed")?,
            "--interp" => interp = true,
            "--verify" => h.verify_every = val("--verify")?.parse().map_err(|_| "bad --verify")?,
            "--frames" => {
                h.frames = val("--frames")?.parse().map_err(|_| "bad --frames")?;
                frames_given = true;
            }
            "--dump-every" => h.dump_every = Some(val("--dump-every")?.parse().map_err(|_| "bad --dump-every")?),
            "--dump-from" => h.dump_from = val("--dump-from")?.parse().map_err(|_| "bad --dump-from")?,
            "--dump-dir" => h.dump_dir = Some(val("--dump-dir")?.into()),
            "--script" => h.script = Some(val("--script")?.into()),
            "--wav" => h.wav = Some(val("--wav")?.into()),
            "--stats" => {
                h.stats = true;
                w.stats = true;
            }
            "--no-audio" => w.no_audio = true,
            "--scale" => w.scale = Some(val("--scale")?.parse().map_err(|_| "bad --scale")?),
            "--coverage" => h.coverage = Some(val("--coverage")?.into()),
            "--hash-log" => h.hash_log = Some(val("--hash-log")?.into()),
            "--slice-log" => h.slice_log = Some(val("--slice-log")?.into()),
            "--poke" => h.pokes.push(Poke::parse(&val("--poke")?)?),
            "--save" => save = Some(val("--save")?.into()),
            "-h" | "--help" => {
                println!("{USAGE}");
                return Ok(());
            }
            s if s.starts_with("--") => return Err(format!("unknown option {s}\n{USAGE}")),
            _ => rom = Some(a.into()),
        }
    }
    let rom = rom.ok_or(USAGE)?;
    if window {
        if headless || h.dump_dir.is_some() || h.coverage.is_some() || h.hash_log.is_some() || h.slice_log.is_some() || h.verify_every > 0 {
            return Err(format!("--window excludes --headless, --dump-dir, --coverage, --hash-log, --slice-log and --verify\n{USAGE}"));
        }
    } else if h.dump_dir.is_some() || h.script.is_some() || h.wav.is_some() || frames_given || h.coverage.is_some() || h.hash_log.is_some() || h.slice_log.is_some() {
        headless = true;
    }
    if h.coverage.is_some() {
        interp = true; // lifted code is not recorded
    }
    let data = std::fs::read(&rom).map_err(|e| format!("{}: {e}", rom.display()))?;
    // Headless and scripted runs are tests: they touch a save only when `--save` names one.
    let test_run = headless || repl || (window && (h.script.is_some() || !h.pokes.is_empty()));
    let save_path = match (save, test_run) {
        (Some(p), _) => Some(p),
        (None, false) => Some(save_path_for(&rom)),
        (None, true) => None,
    };
    if repl {
        let make = |save| {
            let mut g = gba::Gba::new(data.clone(), save);
            if !interp {
                g.set_code_provider(Box::new(lifted::Lifted::default()));
            }
            g
        };
        return run_repl(&make, save_path.as_deref().and_then(load_save));
    }
    let mut gba = gba::Gba::new(data, save_path.as_deref().and_then(load_save));
    if !interp {
        gba.set_code_provider(Box::new(lifted::Lifted::default()));
    }
    if headless {
        h.save_path = save_path;
        run_headless(gba, h)?;
        Ok(())
    } else {
        if window {
            if let Some(p) = &h.script {
                w.script = Some(Script::parse(&std::fs::read_to_string(p).map_err(|e| format!("{}: {e}", p.display()))?)?);
            }
            w.max_frames = frames_given.then_some(h.frames);
            w.pokes = std::mem::take(&mut h.pokes);
            w.wav = h.wav.take();
        }
        w.title = "Tales of Phantasia".into();
        w.save_path = save_path;
        run_windowed(gba, w)
    }
}
