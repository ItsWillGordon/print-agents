"""Read a sliced .gcode.3mf strictly. The file is a zip; a zip can be read in more than one way, so this refuses
anything two readers could disagree about, and never unpacks more than its caps allow.

The package format accepted here is deliberately tiny: exactly the three entries below, nothing else."""
from __future__ import annotations

import hashlib
import io
import struct
import xml.etree.ElementTree as ET
import zipfile

PLATE = "Metadata/plate_1.gcode"
MD5 = PLATE + ".md5"
INFO = "Metadata/slice_info.config"
ENTRIES = {PLATE: 64 << 20, MD5: 64, INFO: 1 << 20}      # the only names allowed, and each one's unpacked cap
REQUIRED = (PLATE, MD5)
MAX_FILE = 64 << 20              # the package itself
MAX_LINES = 2_000_000
MAX_LINE = 400                   # bytes in one G-code line
_TEXT_OK = bytes(range(32, 127)) + b"\n"
_ARCHIVE_MAGIC = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08", b"\x1f\x8b", b"7z\xbc\xaf", b"\xfd7zXZ", b"BZh", b"Rar!")


class PackageError(Exception):
    """The package is refused; the message says why in plain words."""


def _layout(data: bytes, zf: zipfile.ZipFile) -> None:
    """Every byte of the file must be accounted for: local entries back to back from offset 0, then the central
    directory, then the end record, and nothing else. No extra fields and no comments (bytes a reader may or may not
    look at), and each entry's local header must say what the directory says."""
    if zf.comment:
        raise PackageError("the package carries a comment")
    pos = 0
    for i in sorted(zf.infolist(), key=lambda i: i.header_offset):
        if i.header_offset != pos:
            raise PackageError("the package has bytes that belong to no entry (a gap, or data in front of it)")
        if pos + 30 > len(data) or data[pos:pos + 4] != b"PK\x03\x04":
            raise PackageError("the package has an entry with a broken header")
        flags, method = struct.unpack_from("<HH", data, pos + 6)
        crc, csize, usize, nlen, xlen = struct.unpack_from("<IIIHH", data, pos + 14)
        if flags & ~0x0806:                              # only the deflate level bits and the UTF-8 name bit
            raise PackageError("the package has an encrypted entry or one without a stated size")
        if xlen or i.extra or i.comment:
            raise PackageError("the package has an entry with an extra field or a comment")
        if method not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise PackageError("the package uses a compression method this check does not read")
        if (method, crc, csize, usize) != (i.compress_type, i.CRC, i.compress_size, i.file_size) or \
                data[pos + 30:pos + 30 + nlen] != i.orig_filename.encode("utf-8", "replace"):
            raise PackageError("the package's two listings of an entry disagree")
        pos += 30 + nlen + csize
    if pos != zf.start_dir:
        raise PackageError("the package has bytes between its entries and its directory")
    end = data.rfind(b"PK\x05\x06")
    if end < 0 or end + 22 != len(data):
        raise PackageError("the package has bytes after its end record (or a comment)")
    cd_size, cd_off = struct.unpack_from("<II", data, end + 12)
    if cd_off != zf.start_dir or cd_off + cd_size != end:
        raise PackageError("the package's directory is not where its end record says")


def _read(zf: zipfile.ZipFile, info: zipfile.ZipInfo, cap: int) -> bytes:
    """An entry's bytes, read through a bounded stream: the size in the header is not trusted."""
    if info.file_size > cap:
        raise PackageError(f"{info.filename} is larger than this check reads ({cap} bytes unpacked)")
    try:
        with zf.open(info) as fh:
            out = fh.read(cap + 1)
    except (zipfile.BadZipFile, OSError, ValueError, EOFError, NotImplementedError, RuntimeError):
        raise PackageError(f"{info.filename} can't be unpacked") from None
    if len(out) > cap:
        raise PackageError(f"{info.filename} unpacks to more than it says")
    if any(m in out[:4096] for m in _ARCHIVE_MAGIC):
        raise PackageError("the package holds another archive")
    return out


def read(data: bytes) -> dict:
    """{'plate': bytes, 'material': str | None} or PackageError."""
    if len(data) > MAX_FILE:
        raise PackageError(f"the package is over {MAX_FILE >> 20} MB")
    if data[:4] != b"PK\x03\x04":
        raise PackageError("not a .gcode.3mf package (it does not start as a zip file)")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError, OSError, struct.error, NotImplementedError):
        raise PackageError("not a readable .gcode.3mf package") from None
    with zf:
        infos = zf.infolist()
        names = [i.filename for i in infos]
        if len(set(names)) != len(names):
            raise PackageError("the package holds two entries with the same name")
        for i in infos:
            if i.filename not in ENTRIES or i.orig_filename != i.filename:
                raise PackageError(f"the package holds an entry this check does not accept ({i.filename[:40]!r}): only "
                                   + ", ".join(ENTRIES))
        for n in REQUIRED:
            if n not in names:
                raise PackageError(f"the package has no {n}")
        try:
            _layout(data, zf)
        except struct.error:
            raise PackageError("the package has a broken header") from None
        body = {i.filename: _read(zf, i, ENTRIES[i.filename]) for i in infos}
    if body[MD5].strip().lower() != hashlib.md5(body[PLATE]).hexdigest().encode():
        raise PackageError("the plate's .md5 does not match its G-code: the bytes changed after slicing")
    return {"plate": body[PLATE], "material": _material(body.get(INFO))}


def _material(xml: bytes | None) -> str | None:
    """The filament type slice_info names, if there is one. No DOCTYPE or entity is ever parsed."""
    if xml is None:
        return None
    if b"<!" in xml:
        raise PackageError("slice_info.config holds a DOCTYPE, an entity or a comment; none is read")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise PackageError("slice_info.config is not readable XML") from None
    types = {str(f.get("type") or "").upper() for f in root.iter("filament")}
    if len(types) > 1:
        raise PackageError("slice_info.config names more than one filament type")
    return types.pop() if types else None


def lines(plate: bytes) -> list:
    """The plate as text lines, or PackageError: printable ASCII and line feeds only (no carriage return, which one
    reader takes as a line break and another does not), bounded line count and line length."""
    if plate.translate(None, _TEXT_OK):
        raise PackageError("the G-code holds a byte that is not plain text (a carriage return, a tab or a control "
                           "character counts)")
    out = plate.split(b"\n")
    if len(out) > MAX_LINES:
        raise PackageError(f"the G-code has more than {MAX_LINES} lines")
    if max(map(len, out)) > MAX_LINE:
        raise PackageError(f"the G-code has a line longer than {MAX_LINE} characters")
    return [ln.decode("ascii") for ln in out]
