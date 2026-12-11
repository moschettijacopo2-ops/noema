"""Contenitore binario NOEMA (.nma) — lettura e scrittura a basso livello.

Layout (tutti gli interi little-endian):

    HEADER (32 byte)
      0  magic        8s   b"NOEMA\\x1a\\r\\n"
      8  ver_major    u16
     10  ver_minor    u16
     12  flags        u32  (riservato, 0)
     16  toc_offset   u64  posizione della tabella dei chunk
     24  toc_length   u32  lunghezza in byte della TOC
     28  toc_crc32    u32  CRC32 della TOC

    CHUNK DATA ...     payload compressi, uno dopo l'altro

    TOC
      u32 count
      per ogni chunk:
        4s   fourcc     tipo del chunk (es. b"SEMA")
        u8   codec      0=raw 1=zlib 2=lzma(xz) 3=bz2
        u8   flags      bit0 = CRITICAL (un lettore che non conosce il tipo deve rifiutare)
        u16  name_len
        u64  offset
        u64  stored_len
        u64  raw_len
        32s  sha256 dei byte NON compressi
        name (utf-8, name_len byte)

    FOOTER (8 byte)   b"AMEON" + 3 byte zero

La TOC in coda consente scrittura in streaming; l'header punta alla TOC e
consente accesso casuale: un lettore può caricare solo i chunk che gli servono
(es. MANI + SEMA per una libreria) senza decomprimere il resto.
"""
from __future__ import annotations

import bz2
import hashlib
import io
import lzma
import os
import struct
import zlib
from dataclasses import dataclass, field
from typing import BinaryIO, Iterable

MAGIC = b"NOEMA\x1a\r\n"
FOOTER = b"AMEON\x00\x00\x00"
VERSION = (1, 0)
HEADER_FMT = "<8sHHIQII"
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 32
ENTRY_FMT = "<4sBBHQQQ32s"
ENTRY_SIZE = struct.calcsize(ENTRY_FMT)

CODEC_RAW, CODEC_ZLIB, CODEC_LZMA, CODEC_BZ2 = 0, 1, 2, 3
CODEC_NAMES = {CODEC_RAW: "raw", CODEC_ZLIB: "zlib", CODEC_LZMA: "lzma", CODEC_BZ2: "bz2"}
FLAG_CRITICAL = 0x01


class NoemaFormatError(Exception):
    """File non valido, corrotto o di versione non supportata."""


def _compress(codec: int, data: bytes) -> bytes:
    if codec == CODEC_RAW:
        return data
    if codec == CODEC_ZLIB:
        return zlib.compress(data, 9)
    if codec == CODEC_LZMA:
        return lzma.compress(data, format=lzma.FORMAT_XZ, preset=9 | lzma.PRESET_EXTREME)
    if codec == CODEC_BZ2:
        return bz2.compress(data, 9)
    raise NoemaFormatError(f"codec sconosciuto: {codec}")


def _decompress(codec: int, data: bytes) -> bytes:
    try:
        if codec == CODEC_RAW:
            return data
        if codec == CODEC_ZLIB:
            return zlib.decompress(data)
        if codec == CODEC_LZMA:
            return lzma.decompress(data)
        if codec == CODEC_BZ2:
            return bz2.decompress(data)
    except Exception as exc:  # noqa: BLE001
        raise NoemaFormatError(f"payload corrotto ({CODEC_NAMES.get(codec)}): {exc}") from exc
    raise NoemaFormatError(f"codec sconosciuto: {codec}")


@dataclass
class ChunkEntry:
    fourcc: str
    name: str
    codec: int
    flags: int
    offset: int
    stored_len: int
    raw_len: int
    sha256: bytes

    @property
    def critical(self) -> bool:
        return bool(self.flags & FLAG_CRITICAL)

    def to_dict(self) -> dict:
        return {
            "type": self.fourcc, "name": self.name, "codec": CODEC_NAMES.get(self.codec, str(self.codec)),
            "critical": self.critical, "stored_bytes": self.stored_len, "raw_bytes": self.raw_len,
            "sha256": self.sha256.hex(),
        }


@dataclass
class _Pending:
    fourcc: str
    name: str
    data: bytes
    codec: int
    flags: int


def best_codec(data: bytes, prefer: int | None = None) -> tuple[int, bytes]:
    """Sceglie il codec che produce il payload più piccolo (o quello imposto)."""
    if prefer is not None:
        return prefer, _compress(prefer, data)
    best = (CODEC_RAW, data)
    if len(data) < 64:
        return best
    for c in (CODEC_LZMA, CODEC_ZLIB, CODEC_BZ2):
        out = _compress(c, data)
        if len(out) < len(best[1]):
            best = (c, out)
    return best


class ContainerWriter:
    """Accumula chunk e li serializza in un file .nma."""

    def __init__(self) -> None:
        self._chunks: list[_Pending] = []

    def add(self, fourcc: str, name: str, data: bytes, *, codec: int | None = None, critical: bool = False) -> None:
        if len(fourcc) != 4 or not fourcc.isascii():
            raise ValueError("fourcc deve essere di 4 caratteri ASCII")
        if any(c.fourcc == fourcc and c.name == name for c in self._chunks):
            raise ValueError(f"chunk duplicato {fourcc}/{name}")
        self._chunks.append(_Pending(fourcc, name, data, -1 if codec is None else codec,
                                     FLAG_CRITICAL if critical else 0))

    def write(self, fp: BinaryIO) -> int:
        fp.write(b"\x00" * HEADER_SIZE)  # placeholder
        entries: list[ChunkEntry] = []
        pos = HEADER_SIZE
        for ch in self._chunks:
            codec, stored = best_codec(ch.data, None if ch.codec < 0 else ch.codec)
            fp.write(stored)
            entries.append(ChunkEntry(ch.fourcc, ch.name, codec, ch.flags, pos, len(stored), len(ch.data),
                                      hashlib.sha256(ch.data).digest()))
            pos += len(stored)
        toc = io.BytesIO()
        toc.write(struct.pack("<I", len(entries)))
        for e in entries:
            nb = e.name.encode("utf-8")
            toc.write(struct.pack(ENTRY_FMT, e.fourcc.encode("ascii"), e.codec, e.flags, len(nb),
                                  e.offset, e.stored_len, e.raw_len, e.sha256))
            toc.write(nb)
        tocb = toc.getvalue()
        fp.write(tocb)
        fp.write(FOOTER)
        total = pos + len(tocb) + len(FOOTER)
        fp.seek(0)
        fp.write(struct.pack(HEADER_FMT, MAGIC, VERSION[0], VERSION[1], 0, pos, len(tocb), zlib.crc32(tocb)))
        fp.seek(total)
        return total

    def save(self, path: str | os.PathLike) -> int:
        tmp = f"{path}.tmp"
        with open(tmp, "wb") as fp:
            n = self.write(fp)
        os.replace(tmp, path)
        return n


class ContainerReader:
    """Accesso casuale ai chunk di un file .nma."""

    KNOWN_TYPES: set[str] = set()  # popolato da noema.format.schema

    def __init__(self, path: str | os.PathLike) -> None:
        self.path = os.fspath(path)
        self.size = os.path.getsize(self.path)
        with open(self.path, "rb") as fp:
            head = fp.read(HEADER_SIZE)
            if len(head) < HEADER_SIZE or head[:8] != MAGIC:
                raise NoemaFormatError("non è un archivio NOEMA (magic number errato)")
            _, vmaj, vmin, _flags, toc_off, toc_len, toc_crc = struct.unpack(HEADER_FMT, head)
            if vmaj > VERSION[0]:
                raise NoemaFormatError(f"versione {vmaj}.{vmin} non supportata (questo lettore: {VERSION[0]}.x)")
            self.version = (vmaj, vmin)
            if toc_off + toc_len + len(FOOTER) > self.size:
                raise NoemaFormatError("file troncato")
            fp.seek(toc_off)
            toc = fp.read(toc_len)
            if zlib.crc32(toc) != toc_crc:
                raise NoemaFormatError("tabella dei chunk corrotta (CRC errato)")
            if fp.read(len(FOOTER)) != FOOTER:
                raise NoemaFormatError("footer mancante: file troncato o corrotto")
        self.entries = self._parse_toc(toc)

    @staticmethod
    def _parse_toc(toc: bytes) -> list[ChunkEntry]:
        (count,) = struct.unpack_from("<I", toc, 0)
        pos, out = 4, []
        for _ in range(count):
            fcc, codec, flags, nlen, off, slen, rlen, sha = struct.unpack_from(ENTRY_FMT, toc, pos)
            pos += ENTRY_SIZE
            name = toc[pos:pos + nlen].decode("utf-8")
            pos += nlen
            out.append(ChunkEntry(fcc.decode("ascii"), name, codec, flags, off, slen, rlen, sha))
        return out

    def find(self, fourcc: str, name: str | None = None) -> list[ChunkEntry]:
        return [e for e in self.entries if e.fourcc == fourcc and (name is None or e.name == name)]

    def has(self, fourcc: str, name: str | None = None) -> bool:
        return bool(self.find(fourcc, name))

    def read_entry(self, e: ChunkEntry, verify: bool = True) -> bytes:
        with open(self.path, "rb") as fp:
            fp.seek(e.offset)
            stored = fp.read(e.stored_len)
        data = _decompress(e.codec, stored)
        if verify and hashlib.sha256(data).digest() != e.sha256:
            raise NoemaFormatError(f"chunk {e.fourcc}/{e.name} corrotto (sha256 non corrisponde)")
        return data

    def read(self, fourcc: str, name: str | None = None) -> bytes | None:
        found = self.find(fourcc, name)
        return self.read_entry(found[0]) if found else None

    def verify(self) -> list[str]:
        """Verifica integrità di tutti i chunk. Ritorna la lista dei problemi (vuota = ok)."""
        problems = []
        for e in self.entries:
            if e.critical and self.KNOWN_TYPES and e.fourcc not in self.KNOWN_TYPES:
                problems.append(f"chunk critico sconosciuto {e.fourcc}: lettore troppo vecchio")
            try:
                self.read_entry(e)
            except NoemaFormatError as exc:
                problems.append(str(exc))
        return problems

    def iter_entries(self) -> Iterable[ChunkEntry]:
        return iter(self.entries)
