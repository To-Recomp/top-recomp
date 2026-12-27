"""packaging/recomplauncher.json: what the launcher and the in-game menu both read. The rules are those of the launcher's manifest parser
(launcher/src-tauri/src/settings/manifest.rs) and of the overlay's (To-Recomp/overlay, docs/MANIFEST.md), and the contract the players share
(docs/settings.md): one config, `main`, the file `{data}/settings.toml`, with the keys the PlayStation and PSP players and the Rust players read."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
M = json.loads((ROOT / "packaging" / "recomplauncher.json").read_text(encoding="utf-8"))
SETTINGS = {s["id"]: s for s in M["settings"]}
ACTIONS = ["up", "down", "left", "right", "south", "east", "west", "north", "l1", "r1", "l2", "r2", "start", "select"]
TABS = ("Display", "Graphics", "Audio", "Controls", "Saves", "Game")


def test_one_config_the_settings_toml_of_the_data_folder_and_nothing_on_the_command_line():
    assert M["config"] == [{"id": "main", "format": "toml", "file": "{data}/settings.toml"}]
    assert all(s.get("in", "main") == "main" for s in M["settings"])  # the old `args` settings (scale, fullscreen, sound) are gone
    assert not [s for s in M["settings"] if s["id"] in ("sound",)]


def test_every_setting_is_one_control_the_launcher_accepts():
    ids = [s["id"] for s in M["settings"]]
    assert len(ids) == len(set(ids))
    for s in M["settings"]:
        assert s["label"] and s.get("tab", "Game") in TABS, s["id"]
        assert sum(k in s for k in ("choices", "slider", "bindings", "text")) == 1, s["id"]
        if "choices" in s:
            assert s["choices"] and all(c["set"] for c in s["choices"]), s["id"]
            assert s.get("control") in (None, "segmented", "dropdown") or (s["control"] == "toggle" and len(s["choices"]) == 2), s["id"]
        if "slider" in s:
            sl = s["slider"]
            assert sl["min"] < sl["max"] and sl["step"] > 0 and sl["key"] and re.fullmatch(r"%g|%d|%\.\d+f", sl.get("format", "%g")), s["id"]
        if "bindings" in s:
            assert s["bindings"]["actions"] and s["bindings"].get("max", 2) >= 1, s["id"]
        if "dynamic" in s:
            assert "text" in s and s["text"]["key"] == s["dynamic"]["key"], s["id"]  # the launcher needs a control it knows next to `dynamic`


def keys_of(s):
    if "choices" in s:
        return {k for c in s["choices"] for k in c["set"]}
    return {(s.get("slider") or s.get("text"))["key"]}


def test_the_keys_are_the_ones_the_players_read_with_the_defaults_they_assume():
    expected = {
        "fullscreen": ("video/fullscreen", "false"), "scale": ("video/scale", "3"), "filter": ("video/filter", '"nearest"'), "stats": ("video/stats", '"off"'),
        "volume": ("audio/volume", "1.0"), "device": ("audio/device", '""'), "overlay_language": ("overlay/language", '"en"'),
    }
    for sid, (key, default) in expected.items():
        s = SETTINGS[sid]
        assert keys_of(s) == {key}, sid
        assert s["defaults"][key] == default, sid
    assert SETTINGS["scale"]["slider"] | {} == {"key": "video/scale", "min": 1, "max": 6, "step": 1, "format": "%d"}
    assert [c["set"]["video/filter"] for c in SETTINGS["filter"]["choices"]] == ['"nearest"', '"linear"']
    assert [c["set"]["video/stats"] for c in SETTINGS["stats"]["choices"]] == ['"off"', '"fps"', '"detailed"']
    assert SETTINGS["device"]["dynamic"]["list"] == "audio.devices"


def test_the_controls_are_positional_and_have_the_defaults_of_the_players():
    kb, pad = SETTINGS["keyboard"], SETTINGS["gamepad"]
    for s, table in ((kb, "keys"), (pad, "pad")):
        actions = s["bindings"]["actions"]
        assert [a["key"] for a in actions] == [f"{table}/{a}" for a in ACTIONS]
        assert s["bindings"]["separator"] == "|" and s["bindings"]["max"] == 2
        assert set(s["defaults"]) == {a["key"] for a in actions}
        assert all(len(v.split("|")) <= 2 for v in s["defaults"].values())
    assert all(a.get("pad") for a in pad["bindings"]["actions"]) and not any(a.get("pad") for a in kb["bindings"]["actions"])
    # keyboard and pad rows are matched by label: they must read the same
    assert [a["label"] for a in kb["bindings"]["actions"]] == [a["label"] for a in pad["bindings"]["actions"]]
    assert (kb["icon"], pad["icon"]) == ("keyboard", "gamepad") and kb["group"] == pad["group"]
    d = {k.split("/")[1]: v for k, v in kb["defaults"].items()}
    assert d == {"up": "Up", "down": "Down", "left": "Left", "right": "Right", "south": "Z", "east": "X", "west": "A", "north": "S", "l1": "Q", "r1": "W", "l2": "E",
                 "r2": "R", "start": "Return", "select": "Right Shift|Backspace"}
    d = {k.split("/")[1]: v for k, v in pad["defaults"].items()}
    assert d == {"up": "D-pad Up|Left Stick Up", "down": "D-pad Down|Left Stick Down", "left": "D-pad Left|Left Stick Left", "right": "D-pad Right|Left Stick Right",
                 "south": "A", "east": "B", "west": "X", "north": "Y", "l1": "LB", "r1": "RB", "l2": "LT", "r2": "RT", "start": "Start", "select": "Back"}


def test_everything_is_in_french_too_and_the_labels_say_which_console_button_a_position_is():
    for s in M["settings"]:
        fr = s.get("l10n", {}).get("fr")
        assert fr and fr.get("label"), s["id"]
        if "choices" in fr:
            assert len(fr["choices"]) == len(s["choices"]), s["id"]
        if "bindings" in s:
            assert len(fr["actions"]) == len(s["bindings"]["actions"]), s["id"]
    labels = [a["label"] for a in SETTINGS["keyboard"]["bindings"]["actions"]]
    assert "Cross" in labels[4] and "Circle" in labels[5] and "Square" in labels[6] and "Triangle" in labels[7]
    assert "SFC" in labels[8] and "PlayStation" in labels[10]


def test_the_manifest_still_installs_and_starts_the_game():
    assert M["prepare"]["done"] == ["{data}/prepared.json"] and M["saves"] == ["{data}/saves"]
    assert "{input:game}" in M["start"]["args"] and "{data}" in M["start"]["args"]
