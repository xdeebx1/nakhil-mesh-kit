# Nakhil — meshes recovered from qta-7

Work folder for the binary format of `qta-7/assets/*.bin` and everything that
could be pulled out of it. Source zip: `qta7-mirror-2bb00267-…zip`, unpacked to
`/workspace/qta7-src/` (nothing in it was modified).

## Read this first

**There is no city geometry in the game's files.** `far.bin`, which an earlier
pass called the city LOD, is a set of four triangle lists that pick garment
variants on the character bodies. Buildings, streets and terrain are generated
in code from boxes plus the texture atlases. So the city can be *textured* from
what is here, but not *imported* — see `FORMAT.md` §2a and §4.

The vehicles are real and complete: 14 of them, with their palettes and their
wheels separated.

## What is in the folder

```
FORMAT.md                     the format, both container families
decode/qta7_mesh.py           decoder library (families 1, 2, 3)
decode/glb.py                 small glTF/GLB writer
decode/extract_vehicles.py    fleet.bin -> out/vehicles/*.glb  (run this to rebuild)
renders/render.py             numpy z-buffer renderer, reads the GLBs back
renders/batch_render.py       all 28 renders + the two contact sheets
validate/check.mjs            loads every GLB with the real three.js GLTFLoader
out/vehicles/<name>.glb       14 vehicles, near LOD
out/vehicles.glb              all 14 in one scene, spaced along X
out/vehicles-far/<name>.glb   the same 14 at far LOD
out/vehicles-far.glb          all 14 far LOD in one scene
out/vehicles-stats.json       vertex / triangle / byte counts
out/city-textures/            the 14 atlases the city is built from
renders/sheet-vehicles.png    contact sheet, near LOD
renders/sheet-vehicles-far.png  contact sheet, far LOD
```

## The vehicles

`desert` (Land Cruiser), `hilux` (pickup), `highland`, `trail`, `habba`, `shas`
(Pajero-style SUVs), `dabbab` (van), `hiace` (minibus), `truck` (box truck),
`tanker`, `saloon` (taxi, with roof sign), `cyber` (Cybertruck), `moto`,
`cycle`.

Each GLB is a small tree:

```
<name>
  half  body  door  glass  pane  stop  back  [sign] [bag] [bars] [crank]
  wheel_front_L  wheel_front_R  wheel_rear_L  wheel_rear_R      (pivot at the hub, spin about local X)
  pedal_L  pedal_R                                              (cycle only)
```

`half` is the mirrored body shell, `door` and `pane` are mirrored too — the
file stores one side and the game mirrors it, so the exporter does the same.
Materials are one per palette entry (base colour, roughness, metalness), double
sided, with the palette's own values. `_TILE` and `_UVTILE` are kept as custom
vertex attributes for the livery atlas.

Sizes are real: desert 4.71 x 2.06 x 1.86 m, truck 5.91 x 2.73 x 3.53 m.
Near LOD totals 116 402 verts / 318 549 tris; far LOD 38 357 / 59 397.
All 28 files parse in three.js r188 `GLTFLoader` (`node validate/check.mjs
../out/vehicles ../out/vehicles-far`).

## Rebuilding

```
python3 decode/extract_vehicles.py     # needs the source zip unpacked at /workspace/qta7-src
python3 renders/batch_render.py        # ~40 s, needs numpy + Pillow
cd validate && node check.mjs ../out/vehicles ../out/vehicles-far
```

## Not recovered

Baked lighting, ambient occlusion, the shader-side wear/dust, the tile
rectangle table for `livery.webp`, glass transparency and the brake-light glow.
The far LOD has no wheel template. `hero.bin` (character body) is documented
but not exported — its index streams did not validate.
