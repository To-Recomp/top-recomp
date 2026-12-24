"""tools/gba_cheat.py on synthetic save slots and a stand-in session (no game data)."""
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gba_cheat as gc  # noqa: E402
import gba_session as gs  # noqa: E402


def make_slot(seed=7):
    """A slot as the EEPROM holds it: signature, filler bytes, the roster names, a valid checksum, 8-byte blocks reversed."""
    data = bytearray(gc.SLOT_SIZE)
    data[:16] = gc.SIGNATURE
    x = seed
    for i in range(0x28, 0xF98):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        data[i] = (x >> 16) & 0xFF
    mem = gc.SlotMemory(b"".join(bytes(data[i : i + 8][::-1]) for i in range(0, gc.SLOT_SIZE, 8)))
    for i, name in enumerate(gc.NAMES):
        ch = gc.Char(mem, i)
        mem.write(ch.base + 0xC, name.capitalize().encode().ljust(8, b"\0"))
        ch.level, ch.exp, ch.exp_next, ch.status = 1, 0, 10, 0
        ch.techs = []
        ch.max_hp = ch.hp = 100 + i
        ch.max_tp = ch.tp = 10 + i
    return gc.SlotMemory(mem.raw())


def test_slot_keeps_each_8_byte_block_reversed_and_recomputes_the_checksum():
    mem = make_slot()
    raw = mem.raw()
    assert raw[:8] == b"TALESOFP"[::-1] and raw[8:16] == b"HANTASIA"[::-1]
    assert mem.valid()
    assert struct.unpack_from("<H", mem.data, 0x12)[0] == sum(mem.data[0x20:0xFF8]) & 0xFFFF
    mem.write(gc.IWRAM + 0xA60 + 0x20, b"\x01")  # any saved byte changes the checksum; raw() writes the new one
    assert not mem.valid()
    assert gc.SlotMemory(mem.raw()).valid()


def test_slot_rejects_what_is_not_a_slot_and_addresses_it_does_not_hold():
    with pytest.raises(ValueError, match="signature"):
        gc.SlotMemory(bytes(gc.SLOT_SIZE))
    with pytest.raises(ValueError, match="slot is"):
        gc.SlotMemory(b"")
    mem = make_slot()
    for addr in (gc.IWRAM + 0x0100, gc.IWRAM + 0x19E0, gc.IWRAM + 0x167F + 2):  # below, in a gap, straddling the end of a window
        with pytest.raises(ValueError, match="not in the saved"):
            mem.read(addr, 4)
        with pytest.raises(ValueError, match="not in the saved"):
            mem.write(addr, b"\0\0\0\0")


def test_windows_land_where_the_game_saves_them():
    mem = make_slot()
    mem.write(gc.IWRAM + 0xF94, b"\x11\x22\x33\x44")  # window B: slot 0x378 + (0xF94 - 0xA60)
    assert bytes(mem.data[0x378 + 0xF94 - 0xA60 :][:4]) == b"\x11\x22\x33\x44"
    mem.write(gc.IWRAM + 0x16CC, b"\x55")  # window A: slot 0x28 + (0x16CC - 0x16B8)
    assert mem.data[0x28 + 0x16CC - 0x16B8] == 0x55
    mem.write(gc.IWRAM + 0x19E8, b"\x66")  # the world position: slot 0x350
    assert mem.data[0x350] == 0x66


def test_character_fields_gald_and_world_position_round_trip_through_raw():
    c = gc.Cheats(make_slot())
    cress = c.char("Cress")
    cress.level, cress.exp_next = 12, 1
    cress.max_hp = 500
    cress.hp = 20
    cress.status = gc.KO
    c.gald = 123456
    c.world = (1968, 1032)
    again = gc.Cheats(gc.SlotMemory(c.mem.raw()))
    cress = again.char(0)
    assert (cress.name, cress.level, cress.exp_next, cress.max_hp, cress.hp) == ("Cress", 12, 1, 500, 20)
    assert cress.u(0x16, 2) == 500  # the base value next to the maximum moves with it
    assert "KO" in str(cress)
    assert again.gald == 123456 and again.world == (1968, 1032)
    for a in gc.GALD:  # kept twice, both saved
        assert int.from_bytes(again.mem.read(a, 4), "little") == 123456


def test_heal_revives_everybody_or_one_character_and_leaves_the_rest():
    c = gc.Cheats(make_slot())
    for ch in c.party():
        ch.hp, ch.tp, ch.status = 1, 0, gc.KO
    c.heal("chester")
    assert str(c.char(4)).endswith("hp 104/104 tp 14/14") and "KO" not in str(c.char(4))
    assert c.char(0).hp == 1 and c.char(0).status == gc.KO
    c.heal()
    assert all(ch.hp == ch.max_hp and ch.tp == ch.max_tp and ch.status == 0 for ch in c.party())


def test_items_are_one_nibble_each_even_ids_low_odd_ids_high_and_are_marked_seen():
    c = gc.Cheats(make_slot())
    before = c.mem.read(gc.ITEM_COUNTS, 8)
    c.give_item(119, 9)  # Apple Gel: odd id, high nibble of byte 59
    c.give_item(118, 3)  # its neighbour, the low nibble of the same byte
    assert c.mem.read(gc.ITEM_COUNTS + 59, 1)[0] == 0x93
    assert (c.item(119), c.item(118), c.item(0)) == (9, 3, before[0] & 15)
    assert c.mem.read(gc.ITEM_SEEN + 14, 1)[0] & 0xC0 == 0xC0  # bits 118 and 119
    c.give_item(119, 0)
    assert c.item(119) == 0 and c.item(118) == 3
    for bad in ((402, 1), (-1, 1), (5, 16)):
        with pytest.raises(ValueError):
            c.give_item(*bad)


def test_apply_runs_the_cheat_words_and_names_a_bad_one():
    c = gc.Cheats(make_slot())
    for words in ("gald 77", "item 1 4", "level mint 9", "hp arche 999", "tp klarth 55", "exp suzu 1", "heal", "world toltus"):
        gc.apply(c, words.split())
    assert c.gald == 77 and c.item(1) == 4 and c.char("mint").level == 9
    arche, claus = c.char(2), c.char("claus")
    assert (arche.hp, arche.max_hp, claus.tp, claus.max_tp) == (999, 999, 55, 55)
    assert c.char(5).exp_next == 1 and c.world == gc.PLACES["toltus"][0]
    for words in ("gald", "fly 3", "world nowhere", "hp bob 5"):
        with pytest.raises(ValueError):
            gc.apply(c, words.split())


def test_edit_rewrites_one_slot_with_a_valid_checksum_and_leaves_the_file_otherwise_alone(tmp_path, capsys):
    other = bytes(range(256)) * 16
    src, out = tmp_path / "a.sav", tmp_path / "b.sav"
    src.write_bytes(make_slot().raw() + other)
    gc.main(["edit", str(src), str(out), "gald 5000", "world 10 20"])
    image = out.read_bytes()
    assert len(image) == 0x2000 and image[0x1000:] == other
    mem = gc.SlotMemory(image[:0x1000])
    assert mem.valid() and gc.Cheats(mem).gald == 5000 and gc.Cheats(mem).world == (10, 20)
    assert "gald 5000" in capsys.readouterr().out
    gc.main(["show", str(out)])
    assert "world position 10,20" in capsys.readouterr().out


class FakeSession:
    """Walking for `walk` runs starts a battle; `kill` attack presses win it and the game levels up whoever needs 1 exp."""

    def __init__(self, walk=5, kill=3):
        self.mem, self.walk, self.kill, self.steps, self.taps, self.log = {}, walk, kill, 0, 0, []
        self.set(gc.MODE, 4, gc.MODE_FIELD)

    def set(self, addr, size, v):
        for i, b in enumerate(int(v).to_bytes(size, "little")):
            self.mem[addr + i] = b

    def peek(self, addr, n=16):
        return bytes(self.mem.get(addr + i, 0) for i in range(n))

    def poke(self, addr, v, size=1):
        self.set(addr, size, v)

    def mode(self):
        return int.from_bytes(self.peek(gc.MODE, 4), "little")

    def run(self, frames, keys=None):
        self.log.append(keys)
        if self.mode() == gc.MODE_FIELD:
            self.steps += 1
            if self.steps == self.walk:
                self.set(gc.MODE, 4, gc.MODE_BATTLE)
                self.steps = self.taps = 0

    def tap(self, keys, hold=4, gap=16):
        self.taps += 1
        if self.mode() == gc.MODE_BATTLE and self.taps == self.kill:
            self.set(gc.MODE, 4, gc.MODE_FIELD)
            c = gc.Cheats(gc.SessionMemory(self))
            for ch in c.party():
                if ch.exp_next == 1:
                    ch.level += 1
                    ch.exp_next = 20


def fake_roster():
    s = FakeSession()
    c = gc.Cheats(gc.SessionMemory(s))
    for i, n in enumerate(("Cress", "Mint", "Arche", "Klarth", "Chester")):
        ch = gc.Char(c.mem, i)
        c.mem.write(ch.base + 0xC, n.encode().ljust(8, b"\0"))
        ch.level, ch.exp_next, ch.max_hp, ch.hp, ch.status = 1, 10, 50, 3, gc.KO
    return s, c


def test_grow_walks_to_a_battle_wins_it_and_the_game_awards_each_level():
    s, c = fake_roster()
    assert gc.grow(s, levels=3) == 3
    assert [c.char(i).level for i in (0, 4)] == [4, 4]  # cress and chester, one level per won battle
    assert c.char("mint").level == 1  # not asked for
    assert c.char("cress").hp == 50 and c.char("cress").status == 0  # healed before each round
    assert s.mode() == gc.MODE_FIELD
    assert s.log.count("left") and s.log.count("right")  # it steered


def test_grow_says_so_when_no_battle_ever_comes():
    s, _ = fake_roster()
    s.walk = 10**9
    with pytest.raises(RuntimeError, match="no random battle"):
        gc.grow(s, max_steps=5)


class FakeEncounters(FakeSession):
    """The encounter routine as found in the game: a step countdown, a state word that reaches 2 (swirl) and 3 (build the battle from the
    argument words, store the group where the game keeps it) and then battle mode. Only the arguments written *before* state 3 count."""

    def __init__(self, natural_group=3, enabled=True):
        super().__init__()
        self.natural, self.built, self.enabled, self.swirl = natural_group, None, enabled, 0
        self.set(gc.STEP_COUNTDOWN, 2, 2640)
        self.set(gc.ENCOUNTER_ARGS, 4, natural_group)

    def run(self, frames, keys=None):
        self.log.append(keys)
        u = lambda a, n=4: int.from_bytes(self.peek(a, n), "little")
        if self.mode() != gc.MODE_FIELD:
            return
        walking = keys not in (None, "none")
        if self.enabled and walking and u(gc.STEP_COUNTDOWN, 2):
            self.set(gc.STEP_COUNTDOWN, 2, max(0, u(gc.STEP_COUNTDOWN, 2) - 16))
            if u(gc.STEP_COUNTDOWN, 2) == 0:
                self.set(gc.ENCOUNTER_STATE, 4, 2)
                self.set(gc.ENCOUNTER_ARGS, 4, self.natural)  # chosen from the area's table when the countdown ends
        if u(gc.ENCOUNTER_STATE) == 2:
            self.swirl += 1
            if self.swirl == 5:
                self.built = u(gc.ENCOUNTER_ARGS)
                self.set(gc.IWRAM + 0x1522, 2, self.built)
                self.set(gc.MODE, 4, gc.MODE_BATTLE)


def test_techs_are_an_id_list_in_the_saved_window_and_show_in_the_report():
    mem = make_slot()
    c = gc.Cheats(mem)
    assert c.char("cress").techs == []
    gc.apply(c, "tech cress 1 2 0x27".split())
    assert c.char("cress").techs == [1, 2, 0x27]
    assert mem.data[0x378 + 0x50 + 0xA4 * 0 : 0x378 + 0x50 + 3] == bytes([1, 2, 0x27])  # +0x50 of the first record, in the saved window
    assert "techs Demon Fang,Swallow Dance,Thunder Blitz" in c.report()
    gc.apply(c, "tech cress 5 0".split())
    assert c.char("cress").techs == [5]
    gc.apply(c, "tech cress 0".split())
    assert c.char("cress").techs == [] and c.char("mint").techs == []
    with pytest.raises(ValueError, match="at most 16"):
        gc.apply(c, ["tech", "cress", *map(str, range(1, 18))])


def test_skill_slots_are_four_bytes_at_plus_0x74_of_the_record_in_the_saved_window():
    mem = make_slot()
    c = gc.Cheats(mem)
    gc.apply(c, "skill chester 0x25 0x26".split())
    assert c.char("chester").slots == [0x25, 0x26, 0, 0]
    assert mem.data[0x378 + 0x74 + 0xA4 * 4 : 0x378 + 0x78 + 0xA4 * 4] == bytes([0x25, 0x26, 0, 0])
    gc.apply(c, "skill chester 0".split())
    assert c.char("chester").slots == [0, 0, 0, 0]
    with pytest.raises(ValueError, match="four D-pad slots"):
        gc.apply(c, "skill cress 1 2 3 4 5".split())


def test_equipment_is_seven_item_ids_at_plus_0x3c_and_only_the_given_slots_change():
    mem = make_slot()
    c = gc.Cheats(mem)
    gc.apply(c, "equip cress 0 0 0 0 0 0 0".split())
    gc.apply(c, "equip cress 187 264".split())
    assert c.char("cress").equipment == [187, 264, 0, 0, 0, 0, 0]
    assert mem.data[0x378 + 0x3C : 0x378 + 0x3C + 4] == (187).to_bytes(2, "little") + (264).to_bytes(2, "little")
    with pytest.raises(ValueError, match="seven equipment slots"):
        gc.apply(c, ["equip", "cress", *["1"] * 8])
    with pytest.raises(ValueError, match="item ids 0..401"):
        gc.apply(c, "equip cress 402".split())


def test_stats_sets_the_twelve_battle_stat_words_and_leaves_hp_and_equipment_alone():
    mem = make_slot()
    c = gc.Cheats(mem)
    gc.apply(c, "equip cress 187 264".split())
    gc.apply(c, "hp cress 500".split())
    gc.apply(c, "stats cress 777".split())
    ch = c.char("cress")
    assert [ch.u(off, 2) for off in gc.STAT_WORDS] == [777] * 12
    assert (ch.max_hp, ch.equipment[:2]) == (500, [187, 264])
    assert c.char("chester").u(0x20, 2) != 777 or c.char("chester").u(0x3A, 2) != 777


def test_start_battle_forces_the_countdown_and_replaces_the_group_before_the_battle_is_built():
    s = FakeEncounters()
    assert gc.start_battle(s, 40) == 40
    assert s.built == 40 and s.mode() == gc.MODE_BATTLE
    s = FakeEncounters(natural_group=3)
    assert gc.start_battle(s) == 3 and s.built == 3  # no group asked for: the game's own pick


def test_start_battle_says_so_when_the_area_has_no_encounters():
    with pytest.raises(RuntimeError, match="no encounter started"):
        gc.start_battle(FakeEncounters(enabled=False), 5, max_steps=10)


def test_battle_directive_of_a_session_file_starts_it_against_the_group(monkeypatch):
    s = FakeEncounters()
    gs.directive(s, "battle 100")
    assert s.built == 100


def test_cheat_directive_of_a_session_file_applies_to_the_running_game(tmp_path):
    player = tmp_path / "player.py"
    player.write_text(
        "import sys\nmem = {}\nfor line in sys.stdin:\n    t = line.split()\n    if t[0] == 'poke':\n        mem[int(t[1], 16)] = int(t[2], 16)\n"
        "    elif t[0] == 'peek':\n        a, n = int(t[1], 16), int(t[2])\n        print(''.join('%02x' % mem.get(a + i, 0) for i in range(n)))\n"
        "    elif t[0] == 'quit':\n        print('ok', flush=True)\n        break\n    print('ok', flush=True)\n"
    )
    s = gs.Session([sys.executable, player], "rom.gba")
    try:
        gs.directive(s, "cheat gald 300")
        assert gc.Cheats(gc.SessionMemory(s)).gald == 300
    finally:
        s.close()


def test_hurt_lowers_current_hp_and_tp_only_and_zero_hp_is_a_knock_out():
    c = gc.Cheats(make_slot())
    ch = c.char("cress")
    ch.max_hp, ch.max_tp = 300, 100
    gc.apply(c, "hurt cress 40 5".split())
    assert (ch.hp, ch.max_hp, ch.tp, ch.max_tp, ch.status) == (40, 300, 5, 100, 0)
    gc.apply(c, "hurt cress 0".split())  # TP stays
    assert (ch.hp, ch.tp, ch.status & gc.KO) == (0, 5, gc.KO)
    gc.apply(c, "hurt cress 9".split())  # alive again
    assert (ch.hp, ch.status & gc.KO) == (9, 0)
    for words in ("hurt cress 301", "hurt cress 5 101", "hurt cress", "hurt cress 1 2 3"):
        with pytest.raises(ValueError):
            gc.apply(c, words.split())
    gc.apply(c, "heal cress".split())
    assert (ch.hp, ch.tp) == (300, 100)


def test_inventory_lists_the_nonzero_stacks_by_item_id():
    c = gc.Cheats(make_slot())
    for i in range(gc.ITEM_IDS):
        c.give_item(i, 0)
    c.give_item(119, 9)
    c.give_item(118, 3)
    c.give_item(401, 15)
    c.give_item(0, 1)
    assert c.inventory() == {0: 1, 118: 3, 119: 9, 401: 15}


def test_field_position_and_map_are_read_from_the_game():
    s = FakeSession()
    s.set(gc.FIELD_POS, 2, 624)
    s.set(gc.FIELD_POS + 2, 2, 832)
    s.mem.update({gc.FIELD_MAP + i: i for i in range(16)})
    assert gc.field_pos(s) == (624, 832)
    assert gc.field_map(s) == bytes(range(16))


def test_party_is_four_character_ids_after_the_roster_and_validated():
    mem = make_slot()
    c = gc.Cheats(mem)
    gc.apply(c, "party claus cress".split())
    assert mem.read(gc.IWRAM + 0xF80, 8) == bytes([4, 0, 1, 0, 0, 0, 0, 0])  # Klarth is record 3, id 4; Cress id 1; the rest empty
    assert c.party_ids == [3, 0]
    assert "party claus cress" in c.report()
    gc.apply(c, "party 0 1 2 3".split())
    assert c.party_ids == [0, 1, 2, 3]
    for bad in (["party", "cress", "cress"], ["party", "cress", "mint", "arche", "claus", "chester"]):
        with pytest.raises(ValueError, match="one to four"):
            gc.apply(c, bad)
    assert c.party_ids == [0, 1, 2, 3]  # a refused cheat changes nothing


def test_boot_taps_continue_after_the_title_and_the_slot_one_entry_below():
    assert gc.boot_events()[0] == (300, "A")
    assert (9150, "DOWN") not in gc.boot_events(1) and (9150, "DOWN") in gc.boot_events(2)  # Data 2 is one entry below Data 1
    assert gc.boot_events(1)[-4:] == [(9100, "A"), (9200, "A"), (9300, "UP"), (9320, "A")]  # Continue, the slot, Yes (the question starts on No)


def test_language_is_a_live_ewram_byte_and_is_refused_in_a_save_file():
    class Ram:  # what a session's work RAM does for the one byte
        def __init__(self):
            self.mem = {gc.LANGUAGE: 1}

        def read(self, addr, n):
            return bytes([self.mem[addr]])

        def write(self, addr, data):
            self.mem[addr] = data[0]

    c = gc.Cheats(Ram())
    assert c.language == 0
    gc.apply(c, "language francais".split())
    assert c.mem.mem[gc.LANGUAGE] == 3 and c.language == 2  # the game counts 1 = English
    gc.apply(c, "language 4".split())
    assert c.mem.mem[gc.LANGUAGE] == 5
    with pytest.raises(ValueError, match="language 0..4"):
        gc.apply(c, "language 5".split())
    with pytest.raises(ValueError, match="not in the saved"):
        gc.Cheats(make_slot()).language = 1  # a save file does not hold it


def test_story_is_the_saved_u32_the_castle_scripts_compare_with_0x402():
    mem = make_slot()
    c = gc.Cheats(mem)
    c.story = "euclid-gate"
    assert c.story == 0x402
    # window C: slot 0x378 + (0x151C - 0xA60), little endian: the script variable 0x4c is the 32-bit word, not a halfword
    assert bytes(mem.data[0x378 + 0x151C - 0xA60 :][:4]) == b"\x02\x04\x00\x00"
    c.story = "0x500"
    assert c.story == 0x500 and "story 0x500" in c.report()
    gc.apply(c, ["story", "EUCLID-GATE"])
    assert c.story == 0x402
    gc.apply(c, ["story", "1025"])
    assert c.story == 1025
    for bad in ("nowhere", "-1", str(1 << 32)):
        with pytest.raises(ValueError):
            c.story = bad
    assert c.story == 1025, "a refused value changes nothing"


def test_story_edit_of_a_save_file_and_the_stories_listing(tmp_path, capsys):
    src, out = tmp_path / "a.sav", tmp_path / "b.sav"
    src.write_bytes(make_slot().raw() * 2)
    gc.main(["edit", str(src), str(out), "story euclid-gate"])
    mem = gc.SlotMemory(out.read_bytes()[:0x1000])
    assert mem.valid() and gc.Cheats(mem).story == 0x402
    capsys.readouterr()
    gc.main(["stories"])
    listing = capsys.readouterr().out
    assert "euclid-gate" in listing and "0x402" in listing
