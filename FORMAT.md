# qta-7 mesh containers — format notes

Source: `qta-7/assets/*.bin` in `qta7-mirror-2bb00267-…zip`.
Everything below was read out of the bytes. The minified bundle
(`assets/main.*.js`) was used only to name fields and to confirm the read
order; no geometry, no numbers, no asset data was taken from it except the two
pivots called out at the end. The `.bin.gz` twins are the same bytes after
gunzip, so all work was done on the `.bin`.

All geometry is **Y up, right handed, metres**, the same convention as glTF.
Nothing needs an axis conversion.

---

## 1. Container family 1 — self describing, chunked

Files: `hero.bin` (character body), `arms.bin` (props: jambiya, pistol, lamp),
`moves.bin` (animation clips).

```
uint32  jsonLen
bytes   json[jsonLen]                 UTF-8, describes the payload
chunk   …                             repeated, each starts on a 4-byte
                                      boundary, pad = (-len & 3)
```

A chunk is an integer stream, **zig-zag then delta**:

```
value  = u & 1 ? -((u + 1) >> 1) : u >> 1     (per element)
out[i] = out[i-1] + value[i]                  (per plane)
```

For 16-bit elements the codes are stored as **two byte planes**: all `count`
low bytes, then all `count` high bytes, so gzip sees smooth data. Element 0 of
each plane restarts the accumulator. `stride` is the number of interleaved
planes (`3` for xyz), so planes are decoded independently.

Inside family 1 there are two payload styles: **raw typed arrays** and
**coded** streams. Both use the same 4-byte aligned chunking.

`arms.bin` — raw, fully decoded and checked (zero bytes left over):

```
header {part: {corners, indices, first}}      jambiya 739, pistol 1669, light 335
payload per part:  positions int16 xyz /64000
                   uv        uint16 xy
                   indices   uint16
                   normals   int8 x 4
```
Jambiya comes out 0.12 x 0.35 x 0.02 m, a real dagger, index max = corners-1.

`moves.bin` — raw: header `{clips:[{n, f, d, o, s, v, c}…]}` (15 clips, name,
frames, duration, offset, speed, …), then one plain `int16` array.

`hero.bin` — **UNVERIFIED. Do not treat this section as tested.** Header
6 164 bytes: `joints {n:65, parents, rest}`, `corners 12 851`, `lists` = three
LOD entries of four counts (`58038+26079+14625 = 98 742` indices), `ring`,
`hem`, `wet`. Only two things about the payload are measured: it is coded
(zig-zag + delta, not raw arrays), and the chunk lengths add up exactly. The
rest is inference. At /16000 the figure is 3.8 m tall, at /32000 it is 1.9 m,
so the runtime scale is unsettled, and the index streams did not validate at
all (the frontier decode runs negative). `hero.bin` is therefore documented
from the header only and **not exported**. Nothing in this folder depends on
it.

## 2. Container family 2 — raw, no schema

Three unrelated layouts share this label; each is its own thing.

### 2a. `far.bin` (15 350 B) — **not city geometry**

```
repeat until end:  uint16 n, then n uint16 indices
```

Exactly four lists, no padding: 1 917 / 1 920 / 1 917 / 1 917 indices
(639 / 640 / 639 / 639 triangles). Sum + headers = 7 675 uint16 = the file.

These are the **garment triangle lists for the character bodies**: four lists,
one per body mesh in `people.DkU1JaKh.glb` (Elder 1 765 verts, Futah 1 848,
Shawl 1 945, Officer 2 551). Each list's highest index sits just under its
body's vertex count (1 754 < 1 765, 1 839 < 1 848, 1 944 < 1 945,
2 506 < 2 551), and the game swaps a body mesh's index buffer for one of these
lists to show that garment variant. `far.bin` holds no city and no buildings.

### 2b. `motion.bin` (188 328 B) — crowd motion cache

```
repeat: int16 frames, int16 (frames*30+1), then frames * 83 int16
```
21 clips. Per frame, `data[i]/4096` gives the clip's x0/z0 offset.

### 2c. `folds.bin` (3 584 B) — cloth field

3 584 signed bytes = a 56 x 64 field of fold heights, sampled by the garment
shader. Not geometry.

## 3. Container family 3 — `fleet.bin`, `fleet-far.bin` (the vehicles)

```
uint32 jsonLen
uint32 planeLen        low  bytes of the 16-bit code stream
uint32 planeLen        high bytes (same length)
uint32 attrLen         byte attributes
bytes  json[jsonLen]   { tiles: {name: id}, cars: {name: {pal, spec, groups}} }
uint8  low[planeLen]
uint8  high[planeLen]
uint8  attr[attrLen]
```

`planeLen * 2 + attrLen + jsonLen + 16 == file length` for both files. Verified.

Cars and groups are decoded in JSON order; the streams run car by car, group by
group, and the cursors are shared across the whole file.

Per group `[vertexCount, indexCount, seamFlag]`:

```
positions  3 x vertexCount u16 codes, zig-zag + delta, /1000  (metres, mm)
indices    indexCount u16 codes, frontier scheme (below)
normals    3 x vertexCount int8, /127
uv         2 x vertexCount u16 codes, zig-zag + delta, raw 0..4095
tile       vertexCount u8   index into json.tiles
palette    vertexCount u8   index into the car's pal[]
seam       vertexCount u8   only when seamFlag is set
```

Frontier index code (both families use it for their first list):

```
f = 0
for each code c:
    i = f - c          # index
    if c == 0: f += 1  # c == 0 allocates the next new vertex
```

Palette entry `[r, g, b, roughness, metallic, tag]`, sRGB floats; `tag` is
`""`, `"paint"`, `"stripe"`, `"wing"` or `"paint2"` and only matters for the
per-vehicle paint tint the game applies at runtime.

`spec` per car: `R` wheel radius, `front`/`rear` axle `[x, z]`, `lo`/`hi`
bounds, plus `screen`, `skin`, `top` (body shaping) and `stem` `[x, y, z]` for
the two-wheelers.

Sizes: `fleet.bin` 116 402 verts / 318 549 indices, 14 vehicles;
`fleet-far.bin` 38 357 verts / 59 397 indices, same 14 vehicles at low detail.

### Groups, and how they are used

| group | meaning | note |
| --- | --- | --- |
| `half` | body shell, one side only | mirrored on x = 0 by the game |
| `body` | bodywork that already spans both sides | |
| `door` | one door, one side | mirrored; moves on a hinge |
| `pane`, `glass`, `stop`, `back` | window pane, glazing, brake light, rear light | |
| `sign` | taxi roof sign | `saloon` only |
| `wheel` | one wheel, centred on the hub, axis = X | template, not four wheels |
| `wheel2` | rear tyre, 0.42 m wide against 0.22 m | `truck`, `tanker` only |
| `bars` | steering assembly incl. fork and headlight | two-wheelers, pivot = `spec.stem` |
| `crank`, `pedal` | chainring and pedal | `cycle` only |
| `bag` | pannier bag | `moto` only |
| `farhalf`, `far` | the far LOD's two groups | `fleet-far.bin` |

Wheels are one template placed at `(±front_x, R, front_z)` and
`(±rear_x, R, rear_z)`, mirrored on the −x side, spinning about local X. The
far LOD has no wheel template: its wheels are baked into `farhalf`/`far`.

## 4. What is *not* in these files

* **The city.** There is no building, street or terrain mesh in any binary.
  The city is generated in code: houses, kiosks and umbrellas are placed along
  a street from a table plus a seeded PRNG, then built from boxes and the
  texture atlases. Only the atlases survive (see `out/city-textures/`).
* **Baked lighting / ambient occlusion.** None stored. Every surface is lit at
  runtime from vertex normals, a sky term and the wear map.
* **The per-vertex wear/dust.** Computed in the shader from height, the livery
  atlas and the tile name, not stored.
* **The tile atlas rectangles.** The mapping from a `tile` id to a rectangle in
  `livery.webp` lives in code, not in the file. Per-vertex tile ids and
  in-tile UVs are preserved in the GLBs as `_TILE` / `_UVTILE` so the atlas can
  be applied later.
* **Glass transparency and the brake-light glow** are shader flags, not
  material values in the file.
* **`hero.bin`, the character body.** The container is understood and its
  header is measured, but its index streams were never decoded successfully,
  so it is the one part of this document that is not backed by a working
  decoder. See the warning in §1.
