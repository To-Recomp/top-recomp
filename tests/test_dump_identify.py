import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dump_identify as di  # noqa: E402


def snes_image(map_mode=0x35, chk_ok=True):
    data = bytearray(0x10000)
    h = bytearray(32)
    h[:21] = b"TEST GAME".ljust(21)
    h[21], h[23], h[24] = map_mode, 0x0D, 3
    csum = 0x1234
    struct.pack_into("<HH", h, 28, (csum ^ 0xFFFF) if chk_ok else 0, csum)
    data[0xFFC0:0xFFE0] = h
    return bytes(data)


def test_snes_exhirom_from_map_mode_not_from_scan_offset():
    info = di.snes_header(snes_image())
    assert info["layout"] == "ExHiROM" and info["checksum_ok"] and info["title"] == "TEST GAME"
    assert info["rom_size_declared"] == 8 * 1024 * 1024 and info["sram_size_declared"] == 8192


def test_snes_bad_checksum_flagged():
    assert not di.snes_header(snes_image(chk_ok=False))["checksum_ok"]


def test_gba_header_checksum():
    rom = bytearray(0x100)
    rom[0xA0:0xAC] = b"PHANTASIA".ljust(12, b"\0")
    rom[0xAC:0xB0], rom[0xB0:0xB2], rom[0xB2] = b"AN8P", b"01", 0x96
    rom[0xBD] = (-sum(rom[0xA0:0xBD]) - 0x19) & 0xFF
    info = di.gba_header(bytes(rom))
    assert info["serial"] == "AN8P" and info["header_checksum_ok"] and info["fixed_96h"]
    rom[0xA0] ^= 1
    assert not di.gba_header(bytes(rom))["header_checksum_ok"]


def build_iso(path: Path, files: dict[str, bytes], raw: bool):
    """Tiny ISO 9660: flat root plus one level of directories, 2048-byte data in 2048 or 2352 sectors."""
    sectors = {}
    next_lba = 20

    def rec(name, lba, size, isdir):
        n = name.encode() + (b"" if isdir else b";1")
        r = bytearray(33 + len(n))
        r[0] = len(r) + (len(r) & 1)
        r[2:6] = struct.pack("<I", lba)
        r[10:14] = struct.pack("<I", size)
        r[25] = 2 if isdir else 0
        r[32] = len(n)
        r[33:33 + len(n)] = n
        return bytes(r).ljust(r[0], b"\0")

    tree: dict = {}
    for p, content in files.items():
        parts = p.split("/")
        node = tree
        for d in parts[:-1]:
            node = node.setdefault(d, {})
        node[parts[-1]] = content

    def emit(node):
        nonlocal next_lba
        entries = []
        for name, v in node.items():
            if isinstance(v, dict):
                entries.append((name, emit(v), 2048, True))
            else:
                lba = next_lba
                next_lba += (len(v) + 2047) // 2048 or 1
                sectors[lba] = v
                entries.append((name, lba, len(v), False))
        body = b"".join(rec(*e) for e in entries)
        lba = next_lba
        next_lba += 1
        sectors[lba] = body
        return lba

    root_lba = emit(tree)
    pvd = bytearray(2048)
    pvd[0:6] = b"\x01CD001"
    pvd[40:72] = b"TESTVOLUME".ljust(32)
    pvd[156:190] = rec("", root_lba, 2048, True)[:34]
    sectors[16] = bytes(pvd)
    chunks = {}
    for lba, data in sectors.items():
        for i in range(max(1, (len(data) + 2047) // 2048)):
            chunks[lba + i] = data[i * 2048:(i + 1) * 2048].ljust(2048, b"\0")
    out = bytearray()
    for lba in range(next_lba):
        chunk = chunks.get(lba, bytes(2048))
        out += (b"\0" * 24 + chunk + b"\0" * 280) if raw else chunk
    path.write_bytes(bytes(out))


def sfo(entries: dict[str, str]) -> bytes:
    keys = b"".join(k.encode() + b"\0" for k in entries)
    koffs, off = [], 0
    for k in entries:
        koffs.append(off)
        off += len(k) + 1
    vals = b"".join(v.encode() + b"\0" for v in entries.values())
    index, voff = b"", 0
    for (k, v), ko in zip(entries.items(), koffs):
        index += struct.pack("<HHIII", ko, 0x204, len(v) + 1, len(v) + 1, voff)
        voff += len(v) + 1
    keys_off = 20 + len(index)
    data_off = keys_off + len(keys)
    return b"\0PSF" + struct.pack("<IIII", 0x101, keys_off, data_off, len(entries)) + index + keys + vals


def test_psp_iso_reports_encrypted_eboot_and_plain_boot(tmp_path):
    iso = tmp_path / "g.iso"
    build_iso(iso, {
        "PSP_GAME/PARAM.SFO": sfo({"DISC_ID": "ULJS00079", "TITLE": "T"}),
        "PSP_GAME/SYSDIR/EBOOT.BIN": b"~PSP" + b"\0" * 100,
        "PSP_GAME/SYSDIR/BOOT.BIN": b"\x7fELF" + b"\0" * 100,
    }, raw=False)
    info = di.disc_header(iso)
    assert info["platform"] == "psp" and info["disc_id"] == "ULJS00079"
    assert "encrypted" in info["eboot.bin"] and info["boot.bin"] == "plain ELF"


def test_ps1_raw_mode2_image_finds_boot_exe(tmp_path):
    iso = tmp_path / "g.bin"
    build_iso(iso, {
        "SYSTEM.CNF": b"BOOT = cdrom:\\SLPS_017.70;1\r\nTCB = 4\r\n",
        "SLPS_017.70": b"PS-X EXE" + b"\0" * 100,
    }, raw=True)
    info = di.disc_header(iso)
    assert info["platform"] == "ps1" and info["sector_size"] == 2352
    assert info["boot"] == "SLPS_017.70" and info["boot_kind"] == "PS-X EXE"


def test_match_by_sha1():
    rel = [{"id": "x", "dump": [{"name": "n", "kind": "retail", "sha1": "aa"}]}]
    assert di.match({"sha1": "aa"}, rel) == {"release": "x", "dump": "n", "kind": "retail"}
    assert di.match({"sha1": "bb"}, rel) is None


def test_identify_can_skip_the_whole_file_hash(tmp_path):
    rom = tmp_path / "t.gba"
    rom.write_bytes(bytes(0x100))
    assert "sha1" in di.identify(rom) and "sha1" not in di.identify(rom, with_hash=False)
