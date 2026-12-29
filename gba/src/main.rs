//! Tales of Phantasia (GBA) player: the engine of `nds-core` with the player's ROM lifted at build time.
use gba_frontend::{run_headless, run_repl, run_windowed, HeadlessOpts, LanguageHook, Poke, Script, WindowOpts};
use nds_frontend::save::{load_save, save_path_for};
use std::path::PathBuf;

mod lifted {
    include!(concat!(env!("OUT_DIR"), "/lifted/lifted.rs"));
}

/// The European cartridge (game code AN8P at 0x080000AC) keeps the language in EWRAM 0x020032E0: 1 English, 2 Deutsch,
/// 3 Francais, 4 Italiano, 5 Espanol (the start-up menu's cursor), so a language setting writes that byte; Continue loads the
/// saved one over it and the next frame writes it back. The menu is left with A on the third frame (docs/gba.md).
const EU_GAME_CODE: &[u8; 4] = b"AN8P";
const EU_LANGUAGE: LanguageHook = LanguageHook { addr: 0x0200_32E0, codes: &["en", "de", "fr", "it", "es"], confirm: gba::key::A, confirm_frames: (3, 6) };

fn language_hook(rom: &[u8]) -> Option<LanguageHook> {
    (rom.get(0xAC..0xB0) == Some(EU_GAME_CODE)).then_some(EU_LANGUAGE)
}

const USAGE: &str = "usage: top-gba <rom.gba> [--interp] [--headless] [--frames N] [--dump-every K] [--dump-from N] \
[--verify N] [--dump-dir DIR] [--script FILE] [--wav FILE] [--stats] [--no-audio] [--scale N] [--fullscreen] [--window] [--speed X] [--save FILE] \
[--coverage FILE] [--hash-log FILE] [--load-state FILE] [--save-state FRAME:FILE] [--language CODE] [--quality SCALE[,wide]] [--slice-log FILE] [--poke FRAME:ADDR:VAL]... [--repl]\n\
--load-state F restore a save state before frame 1 (headless); --save-state N:F write one after frame N (headless; a state is tied to the ROM, works lifted or --interp)\n\
--language CODE en|de|fr|it|es: the language of the European game, instead of its start-up menu (the window reads the setting game/language)\n\
--quality S[,wide]  headless: dump pictures at S times the size (1..4), `wide` adds columns at each side; affine backgrounds (the world map) are sampled finer and\n\
show the plane beyond the edges, other scenes are repeated pixels (bars at the sides when wide)\n\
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
    let mut language: Option<String> = None;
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
            "--load-state" => h.load_state = Some(val("--load-state")?.into()),
            "--save-state" => {
                let v = val("--save-state")?;
                let (n, f) = v.split_once(':').ok_or("--save-state wants FRAME:FILE")?;
                h.save_state = Some((n.parse().map_err(|_| "bad --save-state frame")?, f.into()));
            }
            "--quality" => {
                let v = val("--quality")?;
                let (n, wide) = match v.split_once(',') {
                    Some((n, "wide")) => (n, true),
                    Some(_) => return Err("--quality wants SCALE or SCALE,wide".into()),
                    None => (v.as_str(), false),
                };
                h.quality = (n.parse().ok().filter(|n| (1..=4).contains(n)).ok_or("--quality scale is 1 to 4")?, wide);
            }
            "--language" => language = Some(val("--language")?),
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
        if headless || h.dump_dir.is_some() || h.load_state.is_some() || h.save_state.is_some() || h.coverage.is_some() || h.hash_log.is_some() || h.slice_log.is_some() || h.verify_every > 0 {
            return Err(format!("--window excludes --headless, --dump-dir, --load-state, --save-state, --coverage, --hash-log, --slice-log and --verify\n{USAGE}"));
        }
    } else if h.dump_dir.is_some() || h.load_state.is_some() || h.save_state.is_some() || h.script.is_some() || h.wav.is_some() || frames_given || h.coverage.is_some() || h.hash_log.is_some() || h.slice_log.is_some() {
        headless = true;
    }
    if h.coverage.is_some() {
        interp = true; // lifted code is not recorded
    }
    let data = std::fs::read(&rom).map_err(|e| format!("{}: {e}", rom.display()))?;
    let hook = language_hook(&data);
    if language.is_some() && hook.is_none() {
        return Err("--language: this ROM has no language setting (only the European game has)".into());
    }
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
        h.language = hook.zip(language.clone());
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
        w.language = hook;
        w.language_override = language;
        w.save_path = save_path;
        run_windowed(gba, w)
    }
}
