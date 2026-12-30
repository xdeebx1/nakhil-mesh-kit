"""Package the 14 extracted vehicles exactly as exported, plus a manifest."""

import json
import os
import struct
import subprocess

SRC = '/workspace/nakhil/mesh/out/vehicles'
OUT = '/downloads'
TAR = os.path.join(OUT, 'qta7-vehicles-14.tar.gz')

ORDER = ['desert', 'hilux', 'highland', 'trail', 'habba', 'shas', 'dabbab',
         'hiace', 'truck', 'tanker', 'saloon', 'cyber', 'moto', 'cycle']


def glb_stats(path):
    d = open(path, 'rb').read()
    ln, kind = struct.unpack_from('<II', d, 12)
    g = json.loads(d[20:20 + ln])
    off = 20 + ln
    ln2, k2 = struct.unpack_from('<II', d, off)
    binc = d[off + 8:off + 8 + ln2]
    tris = 0
    lo = [1e9] * 3
    hi = [-1e9] * 3
    comp = {5126: ('f4', 4), 5125: ('u4', 4), 5123: ('u2', 2), 5121: ('u1', 1)}

    def acc(i, n):
        a = g['accessors'][i]
        bv = g['bufferViews'][a['bufferView']]
        dt, _ = comp[a['componentType']]
        start = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
        return a['count'], n, start, dt

    def node_translation(idx, seen=0):
        for n in g['nodes']:
            pass
        return [0, 0, 0]

    # world offset per node: our trees are two levels deep (root -> part)
    roots = g['scenes'][g['scene']]['nodes']
    for r in roots:
        for child in g['nodes'][r].get('children', []):
            node = g['nodes'][child]
            t = node.get('translation', [0, 0, 0])
            if 'mesh' not in node:
                continue
            for prim in g['meshes'][node['mesh']]['primitives']:
                cnt, n, start, dt = acc(prim['indices'], 1)
                tris += cnt // 3
                acnt, an, astart, adt = acc(prim['attributes']['POSITION'], 3)
                for k in range(acnt):
                    base = astart + k * 12
                    for c in range(3):
                        v = struct.unpack_from('<f', binc, base + 4 * c)[0] + t[c]
                        lo[c] = min(lo[c], v)
                        hi[c] = max(hi[c], v)
    return tris, lo, hi


rows = []
for name in ORDER:
    path = os.path.join(SRC, name + '.glb')
    tris, lo, hi = glb_stats(path)
    length = hi[2] - lo[2]
    rows.append((name + '.glb', tris, length, hi[0] - lo[0], hi[1] - lo[1],
                 os.path.getsize(path)))

lines = []
lines.append('qta-7 vehicles, extracted from fleet.CN9F-dyk.bin (near LOD).')
lines.append('14 files, one per vehicle, exactly as exported. No external textures:')
lines.append('every material is a flat palette colour (baseColorFactor) plus')
lines.append('roughness and metalness, so the GLBs are self contained.')
lines.append('length / width / height are the bounding box in metres, Y up,')
lines.append('length along Z (front +Z, brake lights at -Z).')
lines.append('')
lines.append('%-14s %8s %10s %9s %9s %10s' % ('file', 'tris', 'length_m', 'width_m', 'height_m', 'bytes'))
lines.append('-' * 64)
for f, tris, length, w, h, size in rows:
    lines.append('%-14s %8d %10.2f %9.2f %9.2f %10d' % (f, tris, length, w, h, size))
lines.append('-' * 64)
lines.append('%-14s %8d' % ('total', sum(r[1] for r in rows)))
lines.append('')
lines.append('Each GLB: <name> root with children half (mirrored body shell), body,')
lines.append('door, glass, pane, stop, back, and where present sign / bag / bars /')
lines.append('crank / pedal, plus wheel_front_L, wheel_front_R, wheel_rear_L,')
lines.append('wheel_rear_R as separate nodes pivoted at the hub, spin axis local X.')
lines.append('moto and cycle are single track: one wheel_front, one wheel_rear.')
manifest = os.path.join(OUT, 'qta7-vehicles-14-manifest.txt')
open(manifest, 'w').write('\n'.join(lines) + '\n')
print('\n'.join(lines))

stage = '/tmp/qta7pkg'
subprocess.run(['rm', '-rf', stage], check=True)
os.makedirs(stage)
for n in ORDER:
    subprocess.run(['cp', os.path.join(SRC, n + '.glb'), stage], check=True)
subprocess.run(['cp', manifest, stage], check=True)
subprocess.run(['tar', '-czf', TAR, '-C', stage, '.'], check=True)
print('\n', TAR, os.path.getsize(TAR), 'bytes')
