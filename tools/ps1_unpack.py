#!/usr/bin/env python3
"""Unpack the code that Tales of Phantasia (PlayStation) keeps compressed on the disc, for ps1-gen.

The executable `SLPS_017.70` only holds part of the game's code. The rest is in `DAT/DATA.BIN`, a concatenation of entries that
`DAT/HEAD.BIN` lists (1364 little-endian words, each `sector << 11 | tail`: an entry starts at the sector, the low 11 bits are not an
address). An entry holding code is one block: a 9-byte header (type byte, compressed size, uncompressed size, both little endian
32-bit) and a stream the game's own routine (`0x80023490` in the executable) expands; type 0 is stored, types 1 and 3 are the LZSS
of the same routine family (4096-byte ring, see `lzss`). A few entries are code that is not packed at all.

This tool reads the player's disc, expands the entries named by `packed_overlay` lines of a ps1-gen config and writes a config
for ps1-gen in which those lines became `overlay_file` lines:

    ps1_unpack.py DISC.cue CONFIG.cfg OUT-DIR

    packed_files HEAD DATA                  the two files on the disc (default DAT/HEAD.BIN DAT/DATA.BIN)
    packed_overlay NAME INDEX 0xADDRESS     entry INDEX of HEAD, loaded by the game at ADDRESS

OUT-DIR receives `NAME.bin` per overlay and `ps1-gen.cfg`; everything else of CONFIG is copied. Nothing is written next to the
disc, nothing derived from the game is meant to be committed.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dump_identify import Iso9660  # noqa: E402

RING = 0x1000


def lzss(src: bytes, kind: int) -> bytes:
    """Expand an LZSS stream.

    The ring starts as the pattern the game builds (`[i, 0]` * 4 for i in 0..255 over the first 2048 bytes, `[i, 255]` * 3 + `[i]` for
    i in 0..255 over the next 1792, zeros after) and writing starts at 0x1000 - 0x12 (kind 1) or 0x1000 - 0x11 (kind 3). Each flag byte
    holds eight items, low bit first: 1 = literal byte; 0 = two bytes `lo`, `hi`: ring position `lo | (hi & 0xf0) << 4`, length
    (`hi & 15`) + 3. In kind 3 a length nibble of 15 is a run instead: position below 256 -> the next byte repeated position + 19 times;
    otherwise the byte `position & 0xff` repeated (position >> 8) + 3 times.
    """
    ring = bytearray(RING)
    for i in range(256):
        ring[i * 8 : i * 8 + 8] = bytes((i, 0)) * 4
        ring[0x800 + i * 7 : 0x800 + i * 7 + 7] = bytes((i, 255, i, 255, i, 255, i))
    w = RING - (0x11 if kind == 3 else 0x12)
    out = bytearray()
    p, n, flags = 0, len(src), 0
    while p < n:
        flags >>= 1
        if not flags & 0x100:
            flags = src[p] | 0xFF00
            p += 1
            if p >= n:
                break
        if flags & 1:
            b = src[p]
            p += 1
            ring[w] = b
            w = (w + 1) & (RING - 1)
            out.append(b)
            continue
        lo, hi = src[p], src[p + 1]
        p += 2
        pos = lo | (hi & 0xF0) << 4
        if kind == 3 and hi & 15 == 15:
            if pos < 0x100:
                value, count = src[p], pos + 19
                p += 1
            else:
                value, count = pos & 0xFF, (pos >> 8) + 3
            for _ in range(count):
                ring[w] = value
                w = (w + 1) & (RING - 1)
            out += bytes((value,)) * count
        else:
            for k in range((hi & 15) + 3):
                b = ring[(pos + k) & (RING - 1)]
                ring[w] = b
                w = (w + 1) & (RING - 1)
                out.append(b)
    return bytes(out)


def unpack(entry: bytes) -> bytes:
    """The content of an entry: expanded when it starts with a valid packed header, else the entry itself (code stored as is)."""
    if len(entry) >= 9 and entry[0] in (0, 1, 3):
        size, expanded = struct.unpack_from("<II", entry, 1)
        if 0 < expanded <= 0x800000 and 9 + size <= len(entry) and size > 0:
            body = entry[9 : 9 + size]
            data = body[:expanded] if entry[0] == 0 else lzss(body, entry[0])
            if len(data) == expanded:
                return data
    return entry


def entry_bytes(head: bytes, data: Iso9660, data_lba: int, index: int) -> bytes:
    """Entry INDEX of DATA: from its sector up to the sector the next entry starts at."""
    count = len(head) // 4
    if not 0 <= index < count - 1:
        raise ValueError(f"entry {index} is not in HEAD ({count - 1} entries)")
    first, last = (struct.unpack_from("<I", head, 4 * i)[0] >> 11 for i in (index, index + 1))
    return b"".join(data.read_sector(data_lba + s) for s in range(first, last))


def disc_image(path: Path) -> Path:
    if path.suffix.lower() != ".cue":
        return path
    for line in path.read_text(errors="replace").splitlines():
        words = line.split('"')
        if line.strip().upper().startswith("FILE") and len(words) >= 3:
            return path.parent / words[1]
    raise ValueError(f"no FILE line in {path}")


def run(disc: Path, config: Path, out: Path) -> list[str]:
    iso = Iso9660(disc_image(disc))
    names = ["DAT/HEAD.BIN", "DAT/DATA.BIN"]
    lines, wanted = [], []
    for raw in config.read_text().splitlines():
        words = raw.split("#")[0].split()
        if words[:1] == ["packed_files"]:
            names = words[1:3]
        elif words[:1] == ["packed_overlay"]:
            if len(words) != 4:
                raise ValueError(f"bad packed_overlay line: {raw}")
            wanted.append((words[1], int(words[2]), words[3]))
        else:
            lines.append(raw)
    out.mkdir(parents=True, exist_ok=True)
    if wanted:
        head = iso.read_file(names[0])
        loc = iso.find(names[1])
        if head is None or loc is None:
            raise ValueError(f"the disc has no {names[0]} / {names[1]}")
        for name, index, address in wanted:
            body = unpack(entry_bytes(head, iso, loc[0], index))
            (out / f"{name}.bin").write_bytes(body)
            lines.append(f"overlay_file {name} {(out / f'{name}.bin').resolve()} {address}")
    (out / "ps1-gen.cfg").write_text("\n".join(lines) + "\n")
    return [name for name, _, _ in wanted]


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    done = run(Path(argv[1]), Path(argv[2]), Path(argv[3]))
    print(f"unpacked {len(done)} overlays into {argv[3]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
