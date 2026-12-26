"""Unity SerializedFile: what the converter needs to read (through UnityPy) and to write (format 22, Unity 2022+).

Written fresh from the format as Unity's players read it. The writer emits a player-style file: no embedded type
trees, every engine class with its OldTypeHash (layouts.type_hash), so Radical reads it through its schema for the
target version, exactly as it reads an editor-built player.
"""

import mmap
import struct
import tempfile
from dataclasses import dataclass, field

import UnityPy

FORMAT = 22
MONOBEHAVIOUR = 114


@dataclass
class Type:
    class_id: int
    script_type_index: int = -1
    script_id: bytes = bytes(16)
    old_type_hash: bytes = bytes(16)
    stripped: bool = False

    def key(self):
        return (self.class_id, self.script_type_index, self.script_id, self.old_type_hash, self.stripped)


@dataclass
class Object:
    path_id: int
    type_index: int
    data: bytes


class Spool:
    """Keeps large pieces of a file on disk until it is written: one of the game's files is 2.6 GB."""
    LARGE = 1 << 16

    def __init__(self, folder):
        self.f = tempfile.TemporaryFile(dir=folder)
        self.size = 0

    def keep(self, data):
        """data itself if small, else a stand-in with its length."""
        if len(data) < self.LARGE:
            return bytes(data)
        self.f.seek(self.size)
        self.f.write(data)
        self.size += len(data)
        return Kept(self.f, self.size - len(data), len(data))

    def close(self):
        self.f.close()


class Kept:
    def __init__(self, f, at, size):
        self.f, self.at, self.size = f, at, size

    def __len__(self):
        return self.size

    def read(self):
        self.f.seek(self.at)
        return self.f.read(self.size)


@dataclass
class External:
    path: str
    guid: bytes = bytes(16)
    type: int = 0


@dataclass
class File:
    unity_version: str
    platform: int
    types: list = field(default_factory=list)
    objects: list = field(default_factory=list)
    scripts: list = field(default_factory=list)  # (file index, path id)
    externals: list = field(default_factory=list)
    user_information: str = ''

    def type_index(self, t: Type) -> int:
        """Index of t in the type table, adding it if new."""
        k = t.key()
        for i, x in enumerate(self.types):
            if x.key() == k:
                return i
        self.types.append(t)
        return len(self.types) - 1


def count(path):
    """How many objects UnityPy finds in a data file. The file is mapped, not read into memory."""
    with open(path, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
        size = struct.unpack_from('>Q', m, 24)[0]
        if size != len(m):
            raise ValueError(f'{path}: {len(m)} bytes, its header says {size}')
        head = bytearray(m[:struct.unpack_from('>Q', m, 32)[0]])  # all but the objects' own bytes
    struct.pack_into('>Q', head, 24, len(head))  # UnityPy wants the header to tell the size
    return len(load(bytes(head)).objects)


def load(path):
    """The UnityPy SerializedFile of a data file (its path or its bytes)."""
    env = UnityPy.load(path if isinstance(path, bytes) else str(path))
    for f in env.files.values():
        if hasattr(f, 'objects'):
            return f
    raise ValueError('not a serialized file' if isinstance(path, bytes) else f'{path}: not a serialized file')


def _cstr(s: str) -> bytes:
    return s.encode('utf-8') + b'\0'


def _align(buf: bytearray, n: int):
    buf += bytes((-len(buf)) % n)


def write(f: File, path):
    """Writes f as a little-endian format-22 SerializedFile, one object at a time."""
    meta = bytearray()
    meta += _cstr(f.unity_version)
    meta += struct.pack('<i', f.platform)
    meta += b'\0'  # no embedded type trees
    meta += struct.pack('<i', len(f.types))
    for t in f.types:
        meta += struct.pack('<iBh', t.class_id, 1 if t.stripped else 0, t.script_type_index)
        if t.class_id == MONOBEHAVIOUR:
            meta += t.script_id
        meta += t.old_type_hash

    objects = sorted(f.objects, key=lambda o: o.path_id)
    size = 0
    table = bytearray()
    for o in objects:
        size += -size % 8
        _align(table, 4)
        table += struct.pack('<qQIi', o.path_id, size, len(o.data), o.type_index)
        size += len(o.data)
    meta += struct.pack('<i', len(objects))
    _align(meta, 4)
    meta += table

    meta += struct.pack('<i', len(f.scripts))
    for file_index, path_id in f.scripts:
        meta += struct.pack('<i', file_index)
        _align(meta, 4)
        meta += struct.pack('<q', path_id)

    meta += struct.pack('<i', len(f.externals))
    for e in f.externals:
        meta += _cstr('') + e.guid + struct.pack('<i', e.type) + _cstr(e.path)

    meta += struct.pack('<i', 0)  # ref types (SerializeReference): none in a 5.3 game
    meta += _cstr(f.user_information)

    header_size = 16 + 4 + 28
    data_offset = header_size + len(meta)
    data_offset += (-data_offset) % 16
    file_size = data_offset + size
    out = bytearray()
    out += struct.pack('>IIII', 0, 0, FORMAT, 0)
    out += b'\0\0\0\0'  # little-endian, reserved
    out += struct.pack('>IQQQ', len(meta), file_size, data_offset, 0)
    out += meta
    _align(out, 16)
    assert len(out) == data_offset
    with open(path, 'wb') as w:
        w.write(out)
        at = 0
        for o in objects:
            w.write(bytes(-at % 8))
            at += -at % 8 + len(o.data)
            w.write(o.data.read() if isinstance(o.data, Kept) else o.data)
