"""2017.4 Shader -> 6000.3: the game's own DXBC is kept, bindings move from the parsed form into parameter entries.

Entry encodings follow mrb-radical's shaderlab.py (MIT, LICENSE.mrb-radical).
"""
import struct

import lz4.block

SOURCE_BLOB, TARGET_BLOB, CODE_HEADER = 201708220, 202012090, 38
VERTEX, PIXEL = (15, 16), (17, 18)
CHANNELS_IN = {0: 0, 1: 1, 2: 3, 3: 4, 4: 5, 5: 6, 6: 7, 7: 2}
LUMINANCE = (0.22, 0.707, 0.071, 0.0)


def _str(s):
    b = s.encode()
    return struct.pack('<i', len(b)) + b + bytes(-len(b) % 4)


def entries(v):
    i = v['platforms'].index(4)
    off, n = v['offsets'][i], v['compressedLengths'][i]
    raw = lz4.block.decompress(bytes(v['compressedBlob'])[off:off + n], uncompressed_size=v['decompressedLengths'][i])
    return [raw[o:o + ln] for o, ln in (struct.unpack_from('<ii', raw, 4 + 8 * k)
                                        for k in range(struct.unpack_from('<i', raw)[0]))]


def program(entry, sub):
    """(6000.3 program entry, keywords)"""
    ver, typ, alu, tex, flow, temp, nk = struct.unpack_from('<7i', entry)
    if ver != SOURCE_BLOB or typ != sub['m_GpuProgramType']:
        raise ValueError(f'program entry version {ver} type {typ}')
    p, kws = 28, []
    for _ in range(nk):
        n = struct.unpack_from('<i', entry, p)[0]
        kws.append(entry[p + 4:p + 4 + n].decode()); p += 4 + n + (-n % 4)
    size = struct.unpack_from('<i', entry, p)[0]
    code = entry[p + 4:p + 4 + size]
    d = code.find(b'DXBC')
    if d < 0 or len(code) != size:
        raise ValueError('no DXBC in the program entry')
    if struct.unpack_from('<I', code, d + 24)[0] != size - d:
        raise ValueError('DXBC size does not match the entry')
    new = (bytes([2]) + code[1:4] + bytes(CODE_HEADER - 4)) + code[d:]
    chans = [(CHANNELS_IN[c['source']], {0: 0, 1: 3, 2: 1}.get(c['target'], c['target'] + 1))
             for c in sub['m_Channels']['m_Channels']]
    mask = 0
    for s, _ in chans:
        mask |= 1 << s
    out = struct.pack('<6i', TARGET_BLOB, typ, alu, tex, flow, temp) + struct.pack('<i', nk)
    out += b''.join(map(_str, kws)) + struct.pack('<i', len(new)) + new + bytes(-len(new) % 4)
    return out + struct.pack('<ii', mask, len(chans)) + b''.join(struct.pack('<ii', *c) for c in chans), kws


def params(sub, names):
    def members(vec, mat):
        rows = [(x['m_Index'], _str(names[x['m_NameIndex']]) + struct.pack(
                    '<6i', x['m_Type'], x['m_Dim'], 1, 0, x['m_ArraySize'], x['m_Index'])) for x in vec]
        rows += [(x['m_Index'], _str(names[x['m_NameIndex']]) + struct.pack(
                    '<6i', x['m_Type'], x['m_RowCount'], x['m_RowCount'], 1, x['m_ArraySize'], x['m_Index'])) for x in mat]
        return struct.pack('<i', len(rows)) + b''.join(b for _, b in sorted(rows, key=lambda r: r[0]))

    if sub['m_VectorParams'] or sub['m_MatrixParams'] or sub['m_BufferParams'] or sub['m_UAVParams']:
        raise ValueError('loose, buffer or UAV parameters')
    out = struct.pack('<ii', TARGET_BLOB, len(sub['m_ConstantBuffers']))
    for cb in sub['m_ConstantBuffers']:
        out += _str(names[cb['m_NameIndex']]) + struct.pack('<i', cb['m_Size'])
        out += members(cb['m_VectorParams'], cb['m_MatrixParams']) + struct.pack('<i', len(cb['m_StructParams']))
        for s in cb['m_StructParams']:
            out += _str(names[s['m_NameIndex']]) + struct.pack('<3i', s['m_Index'], s['m_ArraySize'], s['m_StructSize'])
            out += members(s['m_VectorMembers'], s['m_MatrixMembers'])
    binds = [_str(names[t['m_NameIndex']]) + struct.pack('<4i', 0, t['m_Index'], t['m_SamplerIndex'],
                                                         t['m_Dim'] << 1 | bool(t['m_MultiSampled']))
             for t in sub['m_TextureParams']]
    binds += [_str(names[b['m_NameIndex']]) + struct.pack('<3i', 1, b['m_Index'], 0) for b in sub['m_ConstantBufferBindings']]
    binds += [_str('') + struct.pack('<3i', 4, s['bindPoint'], s['sampler']) for s in sub['m_Samplers']]
    return out + struct.pack('<i', len(binds)) + b''.join(binds)


def convert(ctx, v):
    pf, src = v['m_ParsedForm'], entries(v)
    kwnames, blob, index, luminance = [], [], {}, False

    def add(e):
        if e not in index:
            index[e] = len(blob); blob.append(e)
        return index[e]

    for sub in pf['m_SubShaders']:
        for ps in sub['m_Passes']:
            names = {i: n for n, i in ps['m_NameIndices']}
            luminance |= 'unity_ColorSpaceLuminance' in names.values()
            ps['m_State']['conservative'] = {'val': 0.0, 'name': '<noninit>'}
            for stage, kinds in (('progVertex', VERTEX), ('progFragment', PIXEL), ('progGeometry', ()),
                                 ('progHull', ()), ('progDomain', ())):
                tiers, ptiers = [[], [], [], []], [[], [], [], []]
                for sp in ps[stage]['m_SubPrograms']:
                    # Unity's built-in resources hold every graphics API's programs: only Direct3D 11's are kept.
                    if len(v['platforms']) > 1 and sp['m_GpuProgramType'] not in VERTEX + PIXEL: continue
                    if sp['m_GpuProgramType'] not in kinds:
                        raise ValueError(f"{stage}: program type {sp['m_GpuProgramType']}")
                    entry, kws = program(src[sp['m_BlobIndex']], sp)
                    if sorted(kws) != sorted(names[k] for k in sp['m_KeywordIndices']):
                        raise ValueError(f'{stage}: keywords differ between blob and parsed form')
                    for k in kws:
                        if k not in kwnames: kwnames.append(k)
                    t = 3  # 2017.4 stores one program per keyword set here; Radical keeps the first it meets
                    tiers[t].append({'m_BlobIndex': add(entry), 'm_KeywordIndices': [kwnames.index(k) for k in kws],
                                     'm_ShaderRequirements': sp['m_ShaderRequirements'],
                                     'm_GpuProgramType': sp['m_GpuProgramType']})
                    ptiers[t].append(add(params(sp, names)))
                ps[stage] = {'m_SubPrograms': [], 'm_PlayerSubPrograms': tiers, 'm_ParameterBlobIndices': ptiers,
                             'm_SerializedKeywordStateMask': [], 'm_CommonParameters': {}}
    if luminance:  # set by 2017.4's engine, not by 6000.3's
        p = {'m_Name': 'unity_ColorSpaceLuminance', 'm_Description': 'unity_ColorSpaceLuminance', 'm_Attributes': [],
             'm_Type': 1, 'm_Flags': 1, 'm_DefTexture': {'m_DefaultName': '', 'm_TexDim': 1}}
        p.update({f'm_DefValue[{i}]': x for i, x in enumerate(LUMINANCE)})
        pf['m_PropInfo']['m_Props'].append(p)
    pf['m_KeywordNames'], pf['m_KeywordFlags'] = kwnames, [0] * len(kwnames)
    raw, off = bytearray(struct.pack('<i', len(blob))), 4 + 12 * len(blob)
    for e in blob:
        raw += struct.pack('<iii', off, len(e), 0); off += len(e)
    raw += b''.join(blob)
    z = lz4.block.compress(bytes(raw), mode='high_compression', store_size=False) if blob else b''
    has = bool(blob)
    v.update(platforms=[4] * has, offsets=[[0]] * has, compressedLengths=[[len(z)]] * has,
             decompressedLengths=[[len(raw)]] * has, compressedBlob=z, stageCounts=[2] * has, m_NonModifiableTextures=[])
