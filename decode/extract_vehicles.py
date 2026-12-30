"""Extract every vehicle from fleet.bin / fleet-far.bin into glTF binary.

Structure of each car:
    <name>
      shell      the mirrored body half ("half" group, both sides)
      body       extra bodywork that already spans both sides
      door       one side only in the file -> mirrored here
      pane, glass, stop, back, sign, bag, bars, crank, pedal
      wheel_front_L/R, wheel_rear_L/R   (pivot at the hub, +X is the car's left)

Wheels are a single template in the file, centred on the hub; the axle
positions come from the car's own `spec` (front/rear [x, z] and R), so each
wheel is placed at (+-x, R, z) and can spin about its local X axis.
Where a car has a second wheel template (`wheel2`, 0.42 m wide against 0.22 m)
the wide one is the rear dual and the narrow one the front tyre.
"""

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glb
import qta7_mesh as q

ASSETS = '/workspace/qta7-src/qta7-mirror/qta-7/assets'
OUT = '/workspace/nakhil/mesh/out'


def srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def one_sided(pos):
    """True when a group only covers one side of the car and needs mirroring.

    The body half starts exactly on x = 0, so the test is whether the group
    stays on one side of the centre line rather than strictly inside it.
    """
    return pos[:, 0].min() > -0.02 or pos[:, 0].max() < 0.02


def split_by_palette(group):
    """Split a group's triangles by the palette index of their first vertex."""
    idx = group['idx'].reshape(-1, 3)
    pal = group['pal']
    first = pal[idx[:, 0]]
    out = {}
    for p in np.unique(first):
        tris = idx[first == p]
        used = np.unique(tris)
        remap = np.zeros(int(used.max()) + 1, dtype=np.uint32)
        remap[used] = np.arange(len(used), dtype=np.uint32)
        out[int(p)] = (used, remap[tris].reshape(-1))
    return out


def group_primitives(car, gname, g, mirror_extra=False):
    """Return list of primitive dicts for one group, with palette materials."""
    parts = [split_by_palette(g)]
    if mirror_extra:
        m = {'pos': g['pos'] * np.array([-1, 1, 1], dtype=np.float32),
             'normal': g['normal'] * np.array([-1, 1, 1], dtype=np.float32),
             'uv': g['uv'], 'tile': g['tile'], 'pal': g['pal'], 'seam': g['seam'],
             'idx': g['idx'].reshape(-1, 3)[:, [0, 2, 1]].reshape(-1).astype(np.uint32)}
        parts.append(split_by_palette(m))
    prims = []
    for part in parts:
        for p, (verts, tris) in sorted(part.items()):
            sub = {'pos': g['pos'], 'normal': g['normal'], 'uv': g['uv'],
                   'tile': g['tile'], 'pal': g['pal']}
            if mirror_extra:
                pass
            prims.append((p, verts, tris))
    return prims


def build_part(writer, car, gname, g, origin, mirror_extra, mat_cache, carname,
               variants=None):
    """Emit a mesh with one primitive per palette entry."""
    if variants is None:
        variants = [1, -1] if mirror_extra else [1]
    prims = []
    for sx in variants:
        pos = g['pos'] * np.array([sx, 1, 1], dtype=np.float32) - origin
        nrm = g['normal'] * np.array([sx, 1, 1], dtype=np.float32)
        tris = g['idx'].reshape(-1, 3)
        if sx < 0:
            tris = tris[:, [0, 2, 1]]
        first = g['pal'][tris[:, 0]]
        for p in np.unique(first):
            sel = tris[first == p]
            used = np.unique(sel)
            remap = np.zeros(int(used.max()) + 1, dtype=np.uint32)
            remap[used] = np.arange(len(used), dtype=np.uint32)
            attrs = {'POSITION': (pos[used], 'VEC3'),
                     'NORMAL': (nrm[used], 'VEC3'),
                     '_TILE': (g['tile'][used].astype(np.uint8), 'SCALAR'),
                     '_UVTILE': (g['uv'][used].astype(np.uint16), 'VEC2')}
            if g['seam'] is not None:
                attrs['_SEAM'] = (g['seam'][used].astype(np.uint8), 'SCALAR')
            prims.append({'attributes': attrs,
                          'indices': remap[sel].reshape(-1),
                          'material': material_for(writer, car, int(p), mat_cache, carname)})
    return writer.mesh(carname + '.' + gname, prims)


def material_for(writer, car, p, cache, carname):
    key = (carname, p)
    if key in cache:
        return cache[key]
    entry = car['pal'][p]
    r, g, b, rough, metal = entry[0], entry[1], entry[2], entry[3], entry[4]
    tag = entry[5] if len(entry) > 5 else ''
    rgb = srgb_to_linear([r, g, b])
    name = '%s.pal%02d%s' % (carname, p, ('.' + tag) if tag else '')
    mi = writer.material(name, rgb, rough, metal)
    cache[key] = mi
    return mi


def wheel_placements(car):
    """(name, x, y, z, group) for every wheel, from the car's own spec.

    The far LOD has no separate wheel template, so it gets none.
    """
    if 'wheel' not in car['groups']:
        return []
    spec = car['spec']
    R = float(spec['R'])
    fx, fz = float(spec['front'][0]), float(spec['front'][1])
    rx, rz = float(spec['rear'][0]), float(spec['rear'][1])
    out = []
    rear_group = 'wheel2' if 'wheel2' in car['groups'] else 'wheel'
    if fx <= 0.01:                      # single-track: one wheel per axle
        return [('wheel_front', 0.0, R, fz, 'wheel'),
                ('wheel_rear', 0.0, R, rz, rear_group)]
    for side, sx in (('L', 1.0), ('R', -1.0)):
        out.append(('wheel_front_' + side, sx * fx, R, fz, 'wheel'))
        out.append(('wheel_rear_' + side, sx * rx, R, rz, rear_group))
    return out


def part_pivot(car, gname):
    """Groups authored around their own pivot instead of in car space.

    The two-wheelers carry spec.stem = [x, y, z]; the steering assembly
    ("bars") is modelled around that point, so it has to be moved there.
    The crank has no stored pivot: it is put on the frame's lowest point, one
    crank radius up, which is where a bottom bracket sits.
    """
    spec = car['spec']
    if gname == 'bars' and 'stem' in spec:
        return np.array(spec['stem'], dtype=np.float32)
    if gname in ('crank', 'pedal') and 'stem' in spec:
        body = car['groups'].get('body')
        if body is None:
            return np.zeros(3, dtype=np.float32)
        low = float(body['pos'][:, 1].min())
        r = float(car['groups']['crank']['pos'][:, 1].max())
        return np.array([0.0, low + r, 0.0], dtype=np.float32)
    return np.zeros(3, dtype=np.float32)


def export_car(writer, name, car, offset=(0, 0, 0), lod=False):
    mat_cache = {}
    children = []
    for gname, g in car['groups'].items():
        if gname in ('wheel', 'wheel2'):
            continue
        mirror = one_sided(g['pos'])
        pivot = part_pivot(car, gname)
        mesh = build_part(writer, car, gname, g, np.zeros(3, dtype=np.float32),
                          mirror, mat_cache, name)
        shift = pivot + np.array(offset, dtype=np.float32)
        if gname == 'pedal':
            # one pedal template, two pedals: opposite ends of the crank arm
            r = float(car['groups']['crank']['pos'][:, 1].max())
            for k in (-1, 1):
                pos = shift + np.array([0.11 * k, r * k, 0.0], dtype=np.float32)
                children.append(writer.node('%s.pedal_%s' % (name, 'R' if k < 0 else 'L'),
                                            mesh=mesh, translation=pos,
                                            extras={'group': gname, 'pivot': 'crank end'}))
            continue
        children.append(writer.node('%s.%s' % (name, gname), mesh=mesh,
                                    translation=shift if shift.any() else None,
                                    extras={'group': gname, 'mirrored': bool(mirror)}))
    for wname, x, y, z, gname in wheel_placements(car):
        g = car['groups'][gname]
        hub = np.zeros(3, dtype=np.float32)
        mesh = build_part(writer, car, wname, g, hub, False, mat_cache, name,
                          variants=[1] if x >= 0 else [-1])
        children.append(writer.node('%s.%s' % (name, wname), mesh=mesh,
                                    translation=(offset[0] + x, offset[1] + y, offset[2] + z),
                                    extras={'group': gname, 'pivot': 'hub', 'spin_axis': 'X'}))
    root = writer.node(name, children=children,
                       translation=offset if any(offset) else None,
                       extras={'lod': 'far' if lod else 'near',
                               'spec': car['spec']})
    return root


def main():
    os.makedirs(os.path.join(OUT, 'vehicles'), exist_ok=True)
    os.makedirs(os.path.join(OUT, 'vehicles-far'), exist_ok=True)
    stats = {}
    for src, sub, lod in (('fleet.CN9F-dyk.bin', 'vehicles', False),
                          ('fleet-far.BaS590Vy.bin', 'vehicles-far', True)):
        header, cars = q.decode_all_cars(os.path.join(ASSETS, src))
        combined = glb.GLB()
        combined_nodes = []
        for i, (name, car) in enumerate(cars.items()):
            w = glb.GLB()
            root = export_car(w, name, car, lod=lod)
            w.add_to_scene(root)
            path = os.path.join(OUT, sub, name + '.glb')
            size = w.write(path)
            tris = sum(len(g['idx']) // 3 for g in car['groups'].values())
            verts = sum(len(g['pos']) for g in car['groups'].values())
            stats.setdefault(sub, {})[name] = {'verts': verts, 'tris': tris,
                                               'bytes': size, 'groups': list(car['groups'])}
            print('%-8s %-6s V=%6d T=%6d %8d bytes  %s' % (sub, name, verts, tris, size, path))
            # combined scene, cars side by side along X
            offset = (i * 3.4 - (len(cars) - 1) * 1.7, 0, 0)
            combined_nodes.append(export_car(combined, name, car, offset=offset, lod=lod))
        combined.add_to_scene(*combined_nodes)
        cpath = os.path.join(OUT, ('vehicles-far.glb' if lod else 'vehicles.glb'))
        print('combined', cpath, combined.write(cpath), 'bytes')
    with open(os.path.join(OUT, 'vehicles-stats.json'), 'w') as f:
        json.dump(stats, f, indent=1)


if __name__ == '__main__':
    main()
