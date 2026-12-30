"""
qta7_mesh.py - decoder for the mesh containers in qta-7 (مقص ٧).

Two container families live in the game's assets/ folder. Both were worked out
from the bytes; the minified bundle was only consulted to name the fields
(it is the same information, written by the packer).

Family 1  - self describing, "JSON header + aligned chunks"
    uint32  jsonLen
    bytes   json[jsonLen]          (UTF-8 JSON)
    chunk   ...                    each chunk starts at a 4-byte boundary,
                                   pad = (-len & 3)
    A chunk is a zig-zag + delta coded integer stream. For element sizes > 1
    byte the code is a 16 bit value stored as two byte planes (all low bytes,
    then all high bytes) so gzip sees smooth data.
    Files: hero.bin, arms.bin, moves.bin

Family 2  - raw, no in-file schema. Three different layouts share the label:
    far.bin     u16 length-prefixed u16 index lists  (garment triangle lists)
    motion.bin  int16 records: [frames][frames*30+1][frames * 83 int16]
    folds.bin   int8 height/cloth field, 3584 bytes (see read_folds)

Family 3  - "fleet", the vehicles
    uint32 jsonLen, uint32 planeA, uint32 planeB, uint32 attrLen
    bytes  json[jsonLen]
    uint8  planeA[]        low  byte of the 16-bit code stream
    uint8  planeB[]        high byte of the 16-bit code stream
    uint8  attr[attrLen]   byte attributes (normals, tile, palette, seam)
    Files: fleet.bin (near LOD), fleet-far.bin (far LOD)

All geometry is Y-up, right handed, metres - the same convention as glTF, so
no axis conversion is needed on export.
"""

import json
import struct

import numpy as np


# ---------------------------------------------------------------- primitives

def zigzag(u16):
    """Decode the game's 16-bit zig-zag code to a signed integer."""
    u = np.asarray(u16, dtype=np.int32)
    return np.where(u & 1, -((u + 1) >> 1), u >> 1)


def _chunk(data, off, n):
    """Read n bytes at off, then skip padding to the next 4-byte boundary."""
    out = data[off:off + n]
    if len(out) != n:
        raise ValueError('truncated chunk at %d (%d of %d bytes)' % (off, len(out), n))
    return out, off + n + (-n & 3)


def _decode_ints(data, off, count, stride, width):
    """Family-1 integer stream: zig-zag + delta, split into `stride` planes."""
    out = np.zeros(count, dtype=np.int64)
    if width == 1:
        raw, off = _chunk(data, off, count)
        code = np.frombuffer(raw, dtype=np.uint8).astype(np.int32)
        vals = zigzag(code)
        for s in range(stride):
            out[s::stride] = np.cumsum(vals[s::stride])
        return out, off
    nbytes = count * 2
    raw, off = _chunk(data, off, nbytes)
    b = np.frombuffer(raw, dtype=np.uint8)
    code = b[:count].astype(np.uint16) | (b[count:count * 2].astype(np.uint16) << 8)
    vals = zigzag(code)
    for s in range(stride):
        out[s::stride] = np.cumsum(vals[s::stride])
    return out, off


# ----------------------------------------------------------------- family 1

def read_family1(path):
    """Return (header, reader) where reader gives coded ints and raw views.

    Chunks start on a 4-byte boundary; pad = (-len & 3) after each chunk.
    """
    data = open(path, 'rb').read()
    json_len = struct.unpack_from('<I', data, 0)[0]
    header = json.loads(data[4:4 + json_len].decode('utf-8'))
    state = {'off': 4 + json_len}

    def skip(n):
        state['off'] += n + (-n & 3)

    def raw(n):
        out = data[state['off']:state['off'] + n]
        if len(out) != n:
            raise ValueError('truncated chunk at %d' % state['off'])
        skip(n)
        return out

    def view(dtype, count):
        """Raw typed-array chunk (arms.bin, moves.bin)."""
        arr = np.frombuffer(data, dtype=dtype, count=count, offset=state['off'])
        skip(count * np.dtype(dtype).itemsize)
        return arr

    def coded(count, stride, width):
        """Zig-zag + delta chunk, 16-bit codes split into two byte planes."""
        out = np.zeros(count, dtype=np.int64)
        if width == 1:
            code = np.frombuffer(raw(count), dtype=np.uint8).astype(np.int32)
        else:
            b = np.frombuffer(raw(count * 2), dtype=np.uint8)
            code = b[:count].astype(np.uint16) | (b[count:count * 2].astype(np.uint16) << 8)
        vals = zigzag(code)
        for s in range(stride):
            out[s::stride] = np.cumsum(vals[s::stride])
        return out

    def bytes_left():
        return len(data) - state['off']

    return header, {'raw': raw, 'view': view, 'coded': coded, 'left': bytes_left}


def frontier(code):
    """Index stream used for the first list of every mesh: i = f - code."""
    f = 0
    out = np.empty(len(code), dtype=np.uint32)
    for k, c in enumerate(np.asarray(code, dtype=np.int64)):
        out[k] = f - c
        if c == 0:
            f += 1
    return out


def decode_arms(path):
    """arms.bin: jambiya, pistol, light. Raw typed arrays, /64000, zero slack.

    header: {part: {corners, indices, first}}
    payload per part: positions int16 xyz | uv uint16 xy | indices uint16
                      | normals int8 x 4
    """
    h, r = read_family1(path)
    parts = {}
    for name, p in h.items():
        n = p['corners']
        pos = r['view']('<i2', 3 * n).reshape(n, 3) / 64000.0
        uv = r['view']('<u2', 2 * n).reshape(n, 2)
        idx = r['view']('<u2', p['indices'])
        nrm = r['view']('i1', 4 * n).reshape(n, 4)[:, :3] / 127.0
        parts[name] = {'pos': pos, 'uv': uv, 'idx': idx, 'normal': nrm}
    if r['left']() != 0:
        raise ValueError('arms.bin: %d bytes left over' % r['left']())
    return h, parts


def decode_moves(path):
    """moves.bin: {clips:[{name,frames,duration,offset,speed}...]} + int16 payload."""
    h, r = read_family1(path)
    data = r['view']('<i2', r['left']() // 2)
    return h, data


def decode_hero(path):
    """hero.bin: the character body. Header verified, payload only partly.

    header: {joints:{n,parents,rest}, corners, lists, ring, hem, wet}
    `lists` is three LOD entries of four counts; the first number of each entry
    is that LOD's index count (58 038 + 26 079 + 14 625 = 98 742).
    Positions and uv are zig-zag + delta coded; at /16000 the figure comes out
    3.8 m tall, at /32000 it is 1.9 m, so the scale used at runtime is not
    settled. The index streams were not validated, so hero.bin is not exported.
    """
    h, r = read_family1(path)
    n = h['corners']
    pos = r['coded'](3 * n, 3, 2).reshape(n, 3) / 16000.0
    uv = r['coded'](2 * n, 2, 2).reshape(n, 2)
    return {'header': h, 'pos': pos, 'uv': uv, 'lods': [l[0] for l in h['lists']],
            'bytes_left': r['left']()}


# ----------------------------------------------------------------- family 3

def read_fleet(path):
    """Return (header, u16 stream, attr bytes)."""
    data = open(path, 'rb').read()
    json_len, n_lo, n_hi, n_attr = struct.unpack_from('<4I', data, 0)
    if n_lo != n_hi:
        raise ValueError('fleet planes differ in length')
    header = json.loads(data[16:16 + json_len].decode('utf-8'))
    off = 16 + json_len
    if off + n_lo * 2 + n_attr != len(data):
        raise ValueError('fleet sizes do not add up to the file length')
    lo = np.frombuffer(data, dtype=np.uint8, count=n_lo, offset=off)
    hi = np.frombuffer(data, dtype=np.uint8, count=n_lo, offset=off + n_lo)
    attr = np.frombuffer(data, dtype=np.uint8, count=n_attr, offset=off + 2 * n_lo)
    u16 = lo.astype(np.uint16) | (hi.astype(np.uint16) << 8)
    return header, u16, attr


def decode_car(header, u16, attr, name, cu=0, ca=0):
    """Decode one vehicle. Groups keep the JSON order, which is the buffer order.

    cu/ca are the shared stream cursors; the buffers are laid out car by car,
    group by group, so they must be carried from one car to the next.
    """
    car = header['cars'][name]
    groups = {}
    for gname, spec in car['groups'].items():
        verts, indices = spec[0], spec[1]
        seam_flag = spec[2] if len(spec) > 2 else 0

        pos = np.empty((verts, 3), dtype=np.float32)
        for c in range(3):
            pos[:, c] = np.cumsum(zigzag(u16[cu:cu + verts])) / 1000.0
            cu += verts

        code = u16[cu:cu + indices]
        cu += indices
        frontier = np.concatenate(([0], np.cumsum(code == 0)[:-1])).astype(np.int64)
        tri = (frontier - code.astype(np.int64)).astype(np.uint32)

        nrm = np.empty((verts, 3), dtype=np.float32)
        for c in range(3):
            nrm[:, c] = attr[ca:ca + verts].view(np.int8) / 127.0
            ca += verts

        uv = np.empty((verts, 2), dtype=np.float32)
        for c in range(2):
            uv[:, c] = np.cumsum(zigzag(u16[cu:cu + verts]))
            cu += verts

        tile = attr[ca:ca + verts].copy()
        ca += verts
        pal = attr[ca:ca + verts].copy()
        ca += verts
        seam = None
        if seam_flag:
            seam = attr[ca:ca + verts].copy()
            ca += verts

        groups[gname] = {'pos': pos, 'normal': nrm, 'uv': uv, 'tile': tile,
                         'pal': pal, 'seam': seam, 'idx': tri,
                         'seam_flag': seam_flag}
    return {'pal': car['pal'], 'spec': car['spec'], 'groups': groups}, cu, ca


def decode_all_cars(path, strict=True):
    header, u16, attr = read_fleet(path)
    cu = ca = 0
    cars = {}
    for name in header['cars']:
        car, cu, ca = decode_car(header, u16, attr, name, cu, ca)
        cars[name] = car
    if strict and cu != len(u16):
        raise ValueError('u16 stream: used %d of %d' % (cu, len(u16)))
    if strict and ca != len(attr):
        raise ValueError('attr stream: used %d of %d' % (ca, len(attr)))
    return header, cars


# ------------------------------------------------------- family 2 (raw files)

def read_far_lists(path):
    """far.bin: repeated [u16 count][count u16 indices].

    This is NOT city geometry: it is the list of triangle indices that make up
    each garment variant of the character body (see FORMAT.md).
    """
    data = open(path, 'rb').read()
    u = np.frombuffer(data, dtype='<u2')
    out, i = [], 0
    while i < len(u):
        n = int(u[i])
        out.append(u[i + 1:i + 1 + n].copy())
        i += 1 + n
    if i != len(u):
        raise ValueError('far.bin does not end on a list boundary')
    return out


def read_motion(path):
    """motion.bin: 21 crowd clips of int16 records."""
    r = np.frombuffer(open(path, 'rb').read(), dtype='<i2')
    clips, i = [], 0
    while i < len(r):
        frames = int(r[i])
        dur = (int(r[i + 1]) - 1) / 30.0
        data = r[i + 2:i + 2 + frames * 83].reshape(frames, 83)
        clips.append({'frames': frames, 'duration': dur, 'data': data})
        i += 2 + frames * 83
    if i != len(r):
        raise ValueError('motion.bin does not end on a record boundary')
    return clips


def read_folds(path):
    """folds.bin: a 56 x 64 int8 field (3584 bytes) driving cloth folds."""
    a = np.frombuffer(open(path, 'rb').read(), dtype=np.int8)
    return a.reshape(-1, 64)


if __name__ == '__main__':
    import sys
    for p in sys.argv[1:]:
        print(p)
