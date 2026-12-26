"""Unity's data.unity3d (UnityFS), read piece by piece: only the blocks an object is in are unpacked. The whole archive of
Blasphemous is over 6 GB unpacked, more than many PCs can hold."""
import bisect
import collections
import lzma
import struct

import lz4.block
import sfile

HELD = 64  # unpacked blocks kept, 128 KiB each in a player's archive


def unpack(data, size, kind):
    if kind == 0:
        return data
    if kind == 1:
        prop, dic = data[0], struct.unpack_from('<I', data, 1)[0]
        f = {'id': lzma.FILTER_LZMA1, 'dict_size': dic, 'lc': prop % 9, 'lp': prop // 9 % 5, 'pb': prop // 45}
        return lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[f]).decompress(data[5:], size)
    if kind in (2, 3):
        return lz4.block.decompress(data, uncompressed_size=size)
    raise ValueError(f'data.unity3d: compression {kind} is not known')


class Archive:
    def __init__(self, path):
        self.f = open(path, 'rb')

        def text():
            return b''.join(iter(lambda: self.f.read(1), b'\0')).decode()
        if text() != 'UnityFS':
            raise ValueError(f'{path} is not a UnityFS archive')
        version, = struct.unpack('>I', self.f.read(4))
        text(), text()
        _, packed, size, flags = struct.unpack('>QIII', self.f.read(20))
        if version != 6 or flags & 0x200:
            raise ValueError(f'{path}: archive version {version}, flags {flags:#x} are not known')
        start = self.f.tell()
        if flags & 0x80:
            self.f.seek(-packed, 2)
        info = unpack(self.f.read(packed), size, flags & 0x3F)
        at = start if flags & 0x80 else start + packed
        n, = struct.unpack_from('>i', info, 16)
        p, self.starts, self.blocks, to = 20, [], [], 0
        for _ in range(n):
            u, c, k = struct.unpack_from('>IIH', info, p)
            self.starts.append(to)
            self.blocks.append((at, c, u, k & 0x3F))
            p, at, to = p + 10, at + c, to + u
        n, = struct.unpack_from('>i', info, p)
        p, self.files = p + 4, {}
        for _ in range(n):
            offset, size, _ = struct.unpack_from('>qqI', info, p)
            end = info.index(b'\0', p + 20)
            self.files[info[p + 20:end].decode()] = (offset, size)
            p = end + 1
        self.held = collections.OrderedDict()

    def block(self, i):
        if i in self.held:
            self.held.move_to_end(i)
            return self.held[i]
        at, packed, size, kind = self.blocks[i]
        self.f.seek(at)
        data = unpack(self.f.read(packed), size, kind)
        if len(data) != size:
            raise ValueError('data.unity3d is damaged')
        self.held[i] = data
        if len(self.held) > HELD:
            self.held.popitem(last=False)
        return data

    def read(self, at, size):
        out, i = bytearray(), bisect.bisect_right(self.starts, at) - 1
        while len(out) < size:
            skip = at + len(out) - self.starts[i]
            out += self.block(i)[skip:skip + size - len(out)]
            i += 1
        return bytes(out)

    def serialized(self, name):
        """The file's UnityPy SerializedFile without its objects' bytes, which raw() reads; None for other files."""
        at, size = self.files[name]
        if size < 20:
            return None
        meta, whole, version, data = struct.unpack('>IIII', self.read(at, 16))
        if version != 17 or whole != size or not 20 + meta <= data <= size:
            return None
        head = bytearray(self.read(at, data))
        struct.pack_into('>I', head, 4, len(head))  # UnityPy wants the header to tell the size
        sf = sfile.load(bytes(head))
        sf.name = name
        sf.raw = lambda o, most=1 << 62: self.read(at + o.byte_start, min(most, o.byte_size))
        return sf
