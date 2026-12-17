// Level settings and city layout. AI difficulty tuning will plug in here later
// (the bandit can pick these numbers instead of the fixed table).

export const LEVELS = [
  // built from the Blender street kit (public/kit, made by tempo/env/blender/Scripts/export_web.py)
  { name: 'Shophouse Lane', kit: true, shards: 4, cars: 0, flyers: 6, people: 10, rain: 1500 },
  { name: 'Market Row',     blocks: 3, shards: 4, cars: 10, flyers: 10, people: 28, rain: 1200 },
  { name: 'Hotel Strip',    blocks: 4, shards: 6, cars: 18, flyers: 18, people: 44, rain: 1800 },
  { name: 'Tower District', blocks: 5, shards: 8, cars: 26, flyers: 28, people: 60, rain: 2400 },
]

export const BLOCK = 52      // block side, metres
export const ROAD = 12       // narrow roads give the canyon-street feel
export const LOT = BLOCK / 2 // four lots per block

// Seeded random so each level has the same layout every time.
export function rng(seed) {
  let s = seed >>> 0
  return () => {
    s = (s + 0x6d2b79f5) >>> 0
    let t = s
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

export function cityExtent(n) {
  return n * BLOCK + (n + 1) * ROAD
}

export function blockCenters(n) {
  const ext = cityExtent(n)
  const out = []
  for (let i = 0; i < n; i++)
    for (let j = 0; j < n; j++)
      out.push({
        x: -ext / 2 + ROAD + BLOCK / 2 + i * (BLOCK + ROAD),
        z: -ext / 2 + ROAD + BLOCK / 2 + j * (BLOCK + ROAD),
      })
  return out
}

// Road centre lines (x = const or z = const) for traffic.
export function roadLines(n) {
  const ext = cityExtent(n)
  const lines = []
  for (let k = 0; k <= n; k++) lines.push(-ext / 2 + ROAD / 2 + k * (BLOCK + ROAD))
  return lines
}

// Pick a building for every lot. Every building type shows up before any repeats.
export function planLots(n, meta, rand) {
  const types = Object.keys(meta).filter(k => !['vehicle', 'prop', 'pickup', 'goal', 'person'].includes(meta[k].kind)
    && meta[k].w <= LOT && meta[k].d <= LOT)
  let bag = []
  const lots = []
  for (const c of blockCenters(n)) {
    for (const qx of [-1, 1]) for (const qz of [-1, 1]) {
      if (!bag.length) bag = [...types].sort(() => rand() - 0.5)
      const name = bag.pop()
      const m = meta[name]
      const faceX = rand() < 0.5
      const dir = faceX ? { x: qx, z: 0 } : { x: 0, z: qz }
      const rotY = faceX ? (qx > 0 ? Math.PI / 2 : -Math.PI / 2) : (qz > 0 ? 0 : Math.PI)
      const ex = faceX ? m.d : m.w          // world footprint after rotation
      const ez = faceX ? m.w : m.d
      const cx = c.x + qx * LOT / 2, cz = c.z + qz * LOT / 2
      // push the building toward its street so shops sit on the pavement edge
      const half = LOT / 2 - 1.5
      const x = cx + dir.x * Math.max(0, half - ex / 2)
      const z = cz + dir.z * Math.max(0, half - ez / 2)
      lots.push({ name, x, z, rotY, ex, ez, h: m.h })
    }
  }
  return lots
}
