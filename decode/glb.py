"""Minimal glTF 2.0 / GLB writer (binary only, no external images)."""

import json
import struct

import numpy as np

FLOAT = 5126
UINT32 = 5125
UINT16 = 5123
UINT8 = 5121
ARRAY_BUFFER = 34962
ELEMENT_ARRAY_BUFFER = 34963

COMPONENT = {FLOAT: ('f', 4), UINT32: ('I', 4), UINT16: ('H', 2), UINT8: ('B', 1)}
NCOMP = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}


class GLB:
    def __init__(self):
        self.bin = bytearray()
        self.buffer_views = []
        self.accessors = []
        self.meshes = []
        self.materials = []
        self.nodes = []
        self.scenes = [{'nodes': []}]
        self.asset = {'version': '2.0', 'generator': 'qta7_mesh decoder (nakhil/mesh)'}

    # ---------------------------------------------------------------- buffer
    def _view(self, data, target=None):
        while len(self.bin) % 4:
            self.bin.append(0)
        off = len(self.bin)
        self.bin.extend(data)
        view = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data)}
        if target:
            view['target'] = target
        self.buffer_views.append(view)
        return len(self.buffer_views) - 1

    def accessor(self, array, kind, component=None, target=None, minmax=False, normalized=False):
        array = np.ascontiguousarray(array)
        if component is None:
            component = {np.dtype('float32'): FLOAT, np.dtype('uint32'): UINT32,
                         np.dtype('uint16'): UINT16, np.dtype('uint8'): UINT8}[array.dtype]
        n = NCOMP[kind]
        if array.ndim == 1:
            array = array.reshape(-1, n) if n > 1 else array
        acc = {'bufferView': self._view(array.tobytes(), target),
               'componentType': component,
               'count': int(array.shape[0]),
               'type': kind}
        if normalized:
            acc['normalized'] = True
        if minmax:
            acc['min'] = [float(x) for x in array.reshape(-1, n).min(0)]
            acc['max'] = [float(x) for x in array.reshape(-1, n).max(0)]
        self.accessors.append(acc)
        return len(self.accessors) - 1

    # -------------------------------------------------------------- material
    def material(self, name, rgb, roughness, metallic, double_sided=True):
        m = {'name': name,
             'pbrMetallicRoughness': {
                 'baseColorFactor': [float(rgb[0]), float(rgb[1]), float(rgb[2]), 1.0],
                 'metallicFactor': float(metallic),
                 'roughnessFactor': float(roughness)},
             'doubleSided': bool(double_sided)}
        self.materials.append(m)
        return len(self.materials) - 1

    # ------------------------------------------------------------------ mesh
    def mesh(self, name, primitives):
        """primitives: list of dict(attributes={name: (array, kind)}, indices=array, material=int)"""
        prims = []
        for p in primitives:
            attrs = {}
            for key, (arr, kind, *rest) in p['attributes'].items():
                norm = bool(rest and rest[0])
                attrs[key] = self.accessor(arr, kind, target=ARRAY_BUFFER,
                                           minmax=(key == 'POSITION'), normalized=norm)
            prim = {'attributes': attrs, 'mode': 4}
            if p.get('indices') is not None:
                prim['indices'] = self.accessor(np.asarray(p['indices'], dtype=np.uint32),
                                                'SCALAR', target=ELEMENT_ARRAY_BUFFER)
            if p.get('material') is not None:
                prim['material'] = p['material']
            prims.append(prim)
        self.meshes.append({'name': name, 'primitives': prims})
        return len(self.meshes) - 1

    # ------------------------------------------------------------------ node
    def node(self, name, mesh=None, translation=None, children=None, extras=None):
        n = {'name': name}
        if mesh is not None:
            n['mesh'] = mesh
        if translation is not None:
            n['translation'] = [float(v) for v in translation]
        if children:
            n['children'] = children
        if extras:
            n['extras'] = extras
        self.nodes.append(n)
        return len(self.nodes) - 1

    def add_to_scene(self, *ids):
        self.scenes[0]['nodes'].extend(ids)

    # ------------------------------------------------------------------- glb
    def write(self, path):
        gltf = {'asset': self.asset,
                'scene': 0,
                'scenes': self.scenes,
                'nodes': self.nodes,
                'meshes': self.meshes,
                'materials': self.materials,
                'accessors': self.accessors,
                'bufferViews': self.buffer_views,
                'buffers': [{'byteLength': len(self.bin)}]}
        js = json.dumps(gltf, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
        js += b' ' * (-len(js) % 4)
        bin_chunk = bytes(self.bin) + b'\x00' * (-len(self.bin) % 4)
        total = 12 + 8 + len(js) + 8 + len(bin_chunk)
        with open(path, 'wb') as f:
            f.write(struct.pack('<III', 0x46546C67, 2, total))
            f.write(struct.pack('<II', len(js), 0x4E4F534A))
            f.write(js)
            f.write(struct.pack('<II', len(bin_chunk), 0x004E4942))
            f.write(bin_chunk)
        return total
