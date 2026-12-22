#!/usr/bin/env python3
"""Identify a game dump from the player's library and match it against dumps.toml.

Game-agnostic: reads facts from the file itself (SNES/GBA header, ISO 9660 volume of a PS1 or PSP disc image,
executable kind) and from the `dumps.toml` given on the command line. Never writes anything, never decrypts.

    dump_identify.py dumps.toml <file-or-folder> [...]

A `.cue` is followed to its `.bin`. Exit status is 1 when a dump is not listed in `dumps.toml`.
"""
from __future__ import annotations

import hashlib
import struct
import sys
import tomllib
from pathlib import Path

SNES_EXT, GBA_EXT, DISC_EXT = {".sfc", ".smc"}, {".gba"}, {".bin", ".iso", ".img"}


def sha1_of(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def snes_header(data: bytes) -> dict:
    """Pick the header whose checksum and complement agree (LoROM 0x7fc0, HiROM 0xffc0, ExHiROM 0x40ffc0)."""
    best = None
    for off, kind in ((0x7FC0, "LoROM"), (0xFFC0, "HiROM"), (0x40FFC0, "ExHiROM")):
        if off + 32 > len(data):
            continue
        h = data[off : off + 32]
        comp, csum = struct.unpack_from("<HH", h, 28)
        score = (comp ^ csum) == 0xFFFF
        title = h[:21].decode("ascii", "replace").rstrip()
        if best is None or (score and not best[0]):
            best = (score, off, kind, h, title)
    if best is None:
        return {"platform": "snes", "error": "too small for a header"}
    score, off, _scan_kind, h, title = best
    kind = {0: "LoROM", 1: "HiROM", 2: "LoROM (S-DD1)", 5: "ExHiROM"}.get(h[21] & 0x0F, "unknown")
    return {
        "platform": "snes",
        "title": title,
        "map_mode": f"0x{h[21]:02x}",
        "layout": kind,
        "chipset": f"0x{h[22]:02x}",
        "rom_size_declared": 1024 << h[23],
        "sram_size_declared": (1024 << h[24]) if h[24] else 0,
        "country": h[25],
        "header_offset": hex(off),
        "checksum_ok": score,
    }


def gba_header(data: bytes) -> dict:
    if len(data) < 0xC0:
        return {"platform": "gba", "error": "too small for a header"}
    chk = (-sum(data[0xA0:0xBD]) - 0x19) & 0xFF
    return {
        "platform": "gba",
        "title": data[0xA0:0xAC].decode("ascii", "replace").rstrip("\0"),
        "serial": data[0xAC:0xB0].decode("ascii", "replace"),
        "maker": data[0xB0:0xB2].decode("ascii", "replace"),
        "version": data[0xBC],
        "header_checksum_ok": chk == data[0xBD],
        "fixed_96h": data[0xB2] == 0x96,
    }


class Iso9660:
    """Read-only ISO 9660 over a 2048-byte-sector image or a raw 2352-byte Mode 2 Form 1 image."""

    def __init__(self, path: Path):
        self.f = path.open("rb")
        self.sector, self.skip = self._probe()
        pvd = self.read_sector(16)
        if pvd[1:6] != b"CD001":
            raise ValueError("no ISO 9660 volume")
        self.volume = pvd[40:72].decode("ascii", "replace").strip()
        self.root = self._record(pvd[156:190])

    def _probe(self):
        for sector, skip in ((2048, 0), (2352, 24), (2352, 16)):
            self.f.seek(16 * sector + skip + 1)
            if self.f.read(5) == b"CD001":
                return sector, skip
        raise ValueError("not an ISO 9660 image")

    def read_sector(self, n: int) -> bytes:
        self.f.seek(n * self.sector + self.skip)
        return self.f.read(2048)

    @staticmethod
    def _record(r: bytes):
        return struct.unpack_from("<I", r, 2)[0], struct.unpack_from("<I", r, 10)[0], bool(r[25] & 2)

    def _entries(self, lba: int, size: int):
        data = b"".join(self.read_sector(lba + i) for i in range((size + 2047) // 2048))[:size]
        pos = 0
        while pos < len(data):
            n = data[pos]
            if n == 0:
                pos = (pos // 2048 + 1) * 2048
                continue
            rec = data[pos : pos + n]
            name = rec[33 : 33 + rec[32]].decode("ascii", "replace").split(";")[0]
            yield name, *self._record(rec)
            pos += n

    def find(self, path: str):
        lba, size, _ = self.root
        parts = [p for p in path.upper().replace("\\", "/").split("/") if p]
        for i, part in enumerate(parts):
            for name, elba, esize, isdir in self._entries(lba, size):
                if name.upper() == part:
                    lba, size = elba, esize
                    break
            else:
                return None
        return lba, size

    def read_file(self, path: str, limit: int | None = None) -> bytes | None:
        loc = self.find(path)
        if loc is None:
            return None
        lba, size = loc
        size = min(size, limit) if limit else size
        return b"".join(self.read_sector(lba + i) for i in range((size + 2047) // 2048))[:size]


def exe_kind(head: bytes | None) -> str:
    if head is None:
        return "missing"
    if head[:4] == b"\x7fELF":
        return "plain ELF"
    if head[:4] == b"~PSP":
        return "encrypted (~PSP): the player must supply the decrypted executable"
    if head[:4] == b"\0PBP":
        return "PBP container"
    if head[:8] == b"PS-X EXE":
        return "PS-X EXE"
    if head and not any(head[:16]):
        return "zero-filled placeholder"
    return f"unknown ({head[:4].hex()})"


def disc_header(path: Path) -> dict:
    iso = Iso9660(path)
    info = {"volume": iso.volume, "sector_size": iso.sector}
    cnf = iso.read_file("SYSTEM.CNF", 2048)
    if cnf is not None:
        info["platform"] = "ps1"
        text = cnf.decode("ascii", "replace")
        for line in text.splitlines():
            if line.upper().startswith("BOOT"):
                exe = line.split("=", 1)[1].strip().split(":")[-1].lstrip("\\/").split(";")[0]
                info["boot"] = exe
                info["boot_kind"] = exe_kind(iso.read_file(exe, 8))
    elif iso.find("PSP_GAME"):
        info["platform"] = "psp"
        sfo = iso.read_file("PSP_GAME/PARAM.SFO", 4096)
        if sfo and sfo[:4] == b"\0PSF":
            keys_off, data_off, n = struct.unpack_from("<III", sfo, 8)
            for i in range(n):
                koff, fmt, ln, _mx, doff = struct.unpack_from("<HHIII", sfo, 20 + 16 * i)
                key = sfo[keys_off + koff : sfo.index(b"\0", keys_off + koff)].decode()
                raw = sfo[data_off + doff : data_off + doff + ln]
                if key in ("DISC_ID", "TITLE", "DISC_VERSION", "APP_VER"):
                    info[key.lower()] = raw.rstrip(b"\0").decode("utf-8", "replace")
        for exe in ("EBOOT.BIN", "BOOT.BIN"):
            info[exe.lower()] = exe_kind(iso.read_file(f"PSP_GAME/SYSDIR/{exe}", 8))
    else:
        info["platform"] = "iso"
    return info


def identify(path: Path, with_hash: bool = True) -> dict:
    """Header facts of one file; `with_hash=False` skips the whole-file SHA-1 (a disc image is up to 1 GiB)."""
    ext = path.suffix.lower()
    if ext == ".cue":
        bins = [p for p in path.parent.glob("*") if p.suffix.lower() == ".bin"]
        want = [b for b in bins if b.stem == path.stem] or bins
        return identify(want[0], with_hash) if want else {"error": "no .bin next to the .cue"}
    info: dict = {"file": str(path), "size": path.stat().st_size}
    if ext in SNES_EXT:
        data = path.read_bytes()
        if len(data) % 1024 == 512:
            info["copier_header"] = True
            data = data[512:]
        info.update(snes_header(data))
    elif ext in GBA_EXT:
        info.update(gba_header(path.read_bytes()))
    elif ext in DISC_EXT:
        info.update(disc_header(path))
    else:
        info["error"] = f"unsupported extension {ext or '(none)'}"
        return info
    if with_hash:
        info["sha1"] = sha1_of(path)
    return info


def match(info: dict, releases: list[dict]) -> dict | None:
    for rel in releases:
        for dump in rel.get("dump", []):
            if dump.get("sha1") == info.get("sha1"):
                return {"release": rel["id"], "dump": dump["name"], "kind": dump["kind"]}
    return None


def walk(args: list[str]):
    for a in args:
        p = Path(a)
        if p.is_dir():
            for q in sorted(p.rglob("*")):
                if q.is_file() and q.suffix.lower() in SNES_EXT | GBA_EXT | DISC_EXT | {".cue"}:
                    if q.suffix.lower() == ".bin" and q.with_suffix(".cue").exists():
                        continue  # reported through its .cue
                    yield q
        else:
            yield p


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[1], "rb") as f:
        releases = tomllib.load(f).get("release", [])
    unknown = 0
    for path in walk(argv[2:]):
        info = identify(path)
        m = match(info, releases)
        unknown += m is None
        print(f"{path}")
        for k, v in info.items():
            if k != "file":
                print(f"  {k}: {v}")
        print(f"  match: {m if m else 'NOT LISTED in dumps.toml'}")
    return 1 if unknown else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
