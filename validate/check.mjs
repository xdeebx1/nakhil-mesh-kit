// Load every exported GLB with the real three.js GLTFLoader (no DOM, no GL).
// Proves the files parse, that node/part structure survives, and prints the
// per-vehicle bounds so the numbers can be checked against the binary.
import { readFileSync, readdirSync } from 'node:fs'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'

const dirs = process.argv.slice(2)
const loader = new GLTFLoader()
let fail = 0

for (const dir of dirs) {
  for (const file of readdirSync(dir).filter((f) => f.endsWith('.glb'))) {
    const buf = readFileSync(`${dir}/${file}`)
    const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength)
    await new Promise((resolve) => {
      loader.parse(ab, '', (gltf) => {
        let meshes = 0, tris = 0, wheels = 0
        const names = []
        gltf.scene.traverse((o) => {
          if (o.isMesh) {
            meshes++
            const g = o.geometry
            tris += (g.index ? g.index.count : g.attributes.position.count) / 3
          }
          if (o.name) names.push(o.name)
        })
        wheels = names.filter((n) => /wheel/.test(n)).length
        gltf.scene.updateMatrixWorld(true)
        const box = new (Object.getPrototypeOf(gltf.scene).constructor === Object ? Object : Object)()
        let lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9]
        gltf.scene.traverse((o) => {
          if (!o.isMesh) return
          o.geometry.computeBoundingBox()
          const b = o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld)
          lo = [Math.min(lo[0], b.min.x), Math.min(lo[1], b.min.y), Math.min(lo[2], b.min.z)]
          hi = [Math.max(hi[0], b.max.x), Math.max(hi[1], b.max.y), Math.max(hi[2], b.max.z)]
        })
        const size = hi.map((v, i) => (v - lo[i]).toFixed(2))
        const f = (v) => v.map((n) => n.toFixed(2)).join(',')
        console.log(
          `${file.padEnd(14)} nodes=${String(names.length).padStart(3)} meshes=${String(meshes).padStart(3)} ` +
          `tris=${String(tris).padStart(6)} wheels=${wheels} size=${size.join('x')} y=${lo[1].toFixed(2)}..${hi[1].toFixed(2)}`,
        )
        resolve()
      }, (e) => { console.log(`${file}: FAILED ${e}`); fail++; resolve() })
    })
  }
}
process.exit(fail ? 1 : 0)
