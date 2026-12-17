// Neon City: first-person level runner. Models come from Blender (public/models/*.glb).
import * as THREE from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { PointerLockControls } from 'three/addons/controls/PointerLockControls.js'
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js'
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js'
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js'
import { LEVELS, BLOCK, ROAD, rng, cityExtent, blockCenters, roadLines, planLots } from './levels.js'
import { drawMinimap } from './minimap.js'
import { loadKit, buildKitStatic } from './kit.js'

const $ = id => document.getElementById(id)
const EYE = 1.7, RADIUS = 0.45, WALK = 5.5, RUN = 10, REACH = 4.5

// ---------------------------------------------------------------- renderer
const canvas = $('view')
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true })
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.25))
renderer.setSize(innerWidth, innerHeight)
renderer.toneMapping = THREE.ACESFilmicToneMapping
renderer.toneMappingExposure = 1.0

const camera = new THREE.PerspectiveCamera(72, innerWidth / innerHeight, 0.1, 900)
const controls = new PointerLockControls(camera, document.body)

let scene, composer, bloom
const loader = new GLTFLoader()
const models = {}
let meta = {}

// ---------------------------------------------------------------- state
const keys = {}
const state = {
  level: 0, collected: 0, total: 0, time: 0, running: false, done: false,
  colliders: [], shards: [], gate: null, gateOpen: false, people: [], cars: [], flyers: [],
  interact: [], lots: [], ext: 0, rain: null, stats: [],
}

addEventListener('keydown', e => { keys[e.code] = true })
addEventListener('keyup', e => { keys[e.code] = false })
addEventListener('resize', () => {
  camera.aspect = innerWidth / innerHeight
  camera.updateProjectionMatrix()
  renderer.setSize(innerWidth, innerHeight)
  composer?.setSize(innerWidth, innerHeight)
})

// ---------------------------------------------------------------- loading
async function loadModels() {
  meta = await (await fetch('/models/models.json')).json()
  const names = Object.keys(meta)
  let n = 0
  await Promise.all(names.map(name => new Promise((res, rej) => {
    loader.load(`/models/${name}.glb`, g => {
      g.scene.traverse(o => {
        // Blender emission strengths are tuned for its renderer; tone them down so bloom doesn't blow out
        if (o.isMesh && o.material?.emissiveIntensity > 1) o.material.emissiveIntensity = Math.min(o.material.emissiveIntensity * 0.45, 2.2)
      })
      models[name] = g.scene
      $('ovBody').textContent = `Loading models ${++n} of ${names.length}`
      res()
    }, undefined, rej)
  })))
  await loadKit((k, n) => { $('ovBody').textContent = `Loading street kit ${k} of ${n}` })
}

function place(name, x, y, z, rotY = 0) {
  const o = models[name].clone()
  o.position.set(x, y, z)
  o.rotation.y = rotY
  scene.add(o)
  return o
}

// Static objects (buildings, lamps, props, skyline) are batched: every copy of a model is drawn
// in one instanced call per material instead of one call per copy. Big win on level 3.
let batches = {}
const _m = new THREE.Matrix4(), _q = new THREE.Quaternion(), _s = new THREE.Vector3(), _p = new THREE.Vector3()
function stat(name, x, y, z, rotY = 0, scale = 1) {
  _q.setFromAxisAngle(new THREE.Vector3(0, 1, 0), rotY)
  ;(batches[name] ||= []).push(new THREE.Matrix4().compose(_p.set(x, y, z), _q, _s.set(scale, scale, scale)))
}
function flushStatic() {
  for (const [name, mats] of Object.entries(batches)) {
    const root = models[name]
    root.updateMatrixWorld(true)
    root.traverse(mesh => {
      if (!mesh.isMesh) return
      const inst = new THREE.InstancedMesh(mesh.geometry, mesh.material, mats.length)
      mats.forEach((m, i) => inst.setMatrixAt(i, _m.multiplyMatrices(m, mesh.matrixWorld)))
      inst.computeBoundingSphere()
      inst.matrixAutoUpdate = false
      scene.add(inst)
    })
  }
  batches = {}
}

// Ground textures come from Blender (blender/textures.py), repeated across the city.
const texLoader = new THREE.TextureLoader()
function groundTex(name, repeat) {
  const t = texLoader.load(`/textures/${name}.png`)
  t.wrapS = t.wrapT = THREE.RepeatWrapping
  t.repeat.set(repeat, repeat)
  t.colorSpace = THREE.SRGBColorSpace
  t.anisotropy = 8
  return t
}

// A small scene of coloured light panels, baked into an environment map once.
// Glass, car paint and the wet road reflect it, which gives the neon smear on the street.
let envCache = null
function neonEnv() {
  if (envCache) return envCache
  const env = new THREE.Scene()
  env.background = new THREE.Color(0x0a0610)
  const panel = (color, x, y, z, w, h) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide }))
    m.position.set(x, y, z)
    m.lookAt(0, 0, 0)
    env.add(m)
  }
  const cols = [0xff1a80, 0x10c8ff, 0xffa020, 0x8030ff, 0x30ff70, 0xff3020]
  for (let i = 0; i < 24; i++) {
    const a = (i / 24) * Math.PI * 2
    panel(cols[i % cols.length], Math.cos(a) * 10, 1 + (i % 4) * 2.2, Math.sin(a) * 10, 1.2 + (i % 3), 0.6 + (i % 2))
  }
  panel(0x2a1840, 0, 12, 0, 30, 30)
  const pm = new THREE.PMREMGenerator(renderer)
  envCache = pm.fromScene(env, 0.03).texture
  pm.dispose()
  return envCache
}

// ---------------------------------------------------------------- level build
function buildLevel(index) {
  const L = LEVELS[index]
  if (L.kit) return buildKitLevel(index)
  const rand = rng(1000 + index * 77)
  $('talk').style.display = 'none'
  talkTimer = 0
  scene = new THREE.Scene()
  scene.background = new THREE.Color(0x160a24)
  scene.fog = new THREE.FogExp2(0x1f0f2e, 0.0105)     // magenta-tinted haze, like light bouncing off wet smog
  scene.environment = neonEnv()                          // reflections of neon on glass, cars and wet road

  scene.add(new THREE.HemisphereLight(0x7a6ab0, 0x221a30, 1.6))
  const moon = new THREE.DirectionalLight(0x9fb0ff, 0.8)
  moon.position.set(-80, 120, 40)
  scene.add(moon)

  const ext = cityExtent(L.blocks)
  Object.assign(state, {
    level: index, collected: 0, total: L.shards, time: 0, done: false, gateOpen: false,
    colliders: [], shards: [], people: [], cars: [], flyers: [], interact: [], ext,
  })

  // ground, pavements, lane markings
  const asphalt = groundTex('asphalt', (ext + 200) / 8)
  const road = new THREE.Mesh(new THREE.PlaneGeometry(ext + 200, ext + 200),
    new THREE.MeshStandardMaterial({ map: asphalt, color: 0x9a96aa, roughness: 0.14, metalness: 0.55, envMapIntensity: 1.6 }))
  road.rotation.x = -Math.PI / 2
  scene.add(road)
  const paveMat = new THREE.MeshStandardMaterial({ map: groundTex('pavement', BLOCK / 4), color: 0xb0aabd,
                                                   roughness: 0.35, metalness: 0.25, envMapIntensity: 1.0 })
  const centers = blockCenters(L.blocks)
  for (const c of centers) {
    const slab = new THREE.Mesh(new THREE.BoxGeometry(BLOCK, 0.15, BLOCK), paveMat)
    slab.position.set(c.x, 0.075, c.z)
    scene.add(slab)
  }
  const dashMat = new THREE.MeshBasicMaterial({ color: 0x8a7a2a })
  const lines = roadLines(L.blocks)
  for (const p of lines) {
    for (let t = -ext / 2; t < ext / 2; t += 6) {
      const a = new THREE.Mesh(new THREE.PlaneGeometry(0.25, 2.6), dashMat)
      a.rotation.x = -Math.PI / 2
      a.position.set(p, 0.01, t)
      scene.add(a)
      const b = a.clone()
      b.rotation.z = Math.PI / 2
      b.position.set(t, 0.01, p)
      scene.add(b)
    }
  }
  // city edge wall so the player stays inside
  const edge = ext / 2
  for (const [x, z, w, d] of [[0, -edge - 1, ext + 4, 2], [0, edge + 1, ext + 4, 2], [-edge - 1, 0, 2, ext + 4], [edge + 1, 0, 2, ext + 4]]) {
    const wall = new THREE.Mesh(new THREE.BoxGeometry(w, 4, d), new THREE.MeshStandardMaterial({ color: 0x1a1726 }))
    wall.position.set(x, 2, z)
    scene.add(wall)
    state.colliders.push({ x, z, hx: w / 2, hz: d / 2 })
  }

  // buildings
  state.lots = planLots(L.blocks, meta, rand)
  for (const lot of state.lots) {
    stat(lot.name, lot.x, 0.15, lot.z, lot.rotY)
    state.colliders.push({ x: lot.x, z: lot.z, hx: lot.ex / 2, hz: lot.ez / 2 })
  }

  // street lamps, holo boards, vending machines and rubbish along block edges
  for (const c of centers) {
    for (let t = -BLOCK / 2 + 6; t < BLOCK / 2; t += 14) {
      stat('streetlamp', c.x + t, 0.15, c.z - BLOCK / 2 + 0.8, -Math.PI / 2)
      stat('streetlamp', c.x + t, 0.15, c.z + BLOCK / 2 - 0.8, Math.PI / 2)
    }
    if (rand() < 0.6) stat('holo_board', c.x - BLOCK / 2 + 1.5, 0.15, c.z + (rand() - 0.5) * 20, Math.PI / 2)
    for (let k = 0; k < 3; k++) {
      const t = (rand() - 0.5) * (BLOCK - 10)
      const prop = rand() < 0.5 ? 'vending' : 'trash'
      const [x, z, r] = rand() < 0.5 ? [c.x + t, c.z - BLOCK / 2 + 1.6, Math.PI] : [c.x + BLOCK / 2 - 1.6, c.z + t, -Math.PI / 2]
      if (!blocked(x, z, 0.6)) {
        stat(prop, x, 0.15, z, r)
        state.colliders.push({ x, z, hx: 0.7, hz: 0.7 })
      }
    }
  }

  // coloured light spilling from shops onto the wet street (a handful of real lights; the rest is emission)
  const spill = [0xff2a8c, 0x18d8ff, 0xffa020, 0x50ff80, 0xa040ff]
  for (const lot of state.lots.filter(() => rand() < 0.35).slice(0, 14)) {
    const light = new THREE.PointLight(spill[Math.floor(rand() * spill.length)], 22, 22, 1.8)
    light.position.set(lot.x + Math.sin(lot.rotY) * (lot.ex / 2 + 1), 4.5, lot.z + Math.cos(lot.rotY) * (lot.ez / 2 + 1))
    scene.add(light)
  }

  // elevated monorail along the middle road, with one train running on it
  const railZ = lines[Math.floor(lines.length / 2)]
  for (let x = -ext / 2 + 8; x < ext / 2; x += 16) stat('rail_segment', x, 0, railZ)
  state.colliders.push(...Array.from({ length: Math.ceil(ext / 16) }, (_, i) => ({ x: -ext / 2 + 8 + i * 16, z: railZ, hx: 1, hz: 1 })))
  const train = place('train', 0, 10.6, railZ)
  train.userData = { alongX: true, line: railZ, dir: 1, speed: 16, t: 0 }
  state.train = train

  // power and data cables strung across the streets between rooftops
  const cableMat = new THREE.LineBasicMaterial({ color: 0x050407 })
  for (let i = 0; i < L.blocks * 10; i++) {
    const a = state.lots[Math.floor(rand() * state.lots.length)]
    const b = state.lots[Math.floor(rand() * state.lots.length)]
    const dist = Math.hypot(a.x - b.x, a.z - b.z)
    if (a === b || dist > 50 || dist < 18) continue
    const ya = Math.min(a.h, 14) * (0.5 + rand() * 0.4), yb = Math.min(b.h, 14) * (0.5 + rand() * 0.4)
    const pts = []
    for (let k = 0; k <= 16; k++) {
      const t = k / 16
      pts.push(new THREE.Vector3(a.x + (b.x - a.x) * t, ya + (yb - ya) * t - Math.sin(t * Math.PI) * dist * 0.08, a.z + (b.z - a.z) * t))
    }
    scene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), cableMat))
  }

  // distant skyline beyond the city wall: big towers fading into the haze
  const far = ['megablock', 'arcology', 'glass_tower', 'corp_hq', 'twin_towers'].filter(n => models[n])
  for (let k = 0; k < 28; k++) {
    const a = (k / 28) * Math.PI * 2 + rand() * 0.1
    const r = ext / 2 + 70 + rand() * 90
    stat(far[k % far.length], Math.cos(a) * r, 0, Math.sin(a) * r, rand() * 6, 1.6 + rand() * 1.2)
  }

  // shards on pavements and road edges, away from buildings
  for (let i = 0; i < L.shards; i++) {
    let x, z, tries = 0
    do {
      const c = centers[Math.floor(rand() * centers.length)]
      const side = Math.floor(rand() * 4)
      const t = (rand() - 0.5) * (BLOCK - 6)
      const off = BLOCK / 2 + 2.5
      ;[x, z] = [[c.x + t, c.z - off], [c.x + t, c.z + off], [c.x - off, c.z + t], [c.x + off, c.z + t]][side]
    } while (blocked(x, z, 1.2) && ++tries < 40)
    const s = place('shard', x, 1.3, z)
    s.userData = { type: 'shard', baseY: 1.3, phase: rand() * 6 }
    state.shards.push(s)
    state.interact.push(s)
  }

  // exit gate at the far corner road crossing
  const gx = lines[lines.length - 1], gz = lines[lines.length - 1]
  state.gate = place('exit_gate', gx, 0, gz - 2, Math.PI)
  state.gate.userData = { type: 'gate' }
  state.interact.push(state.gate)
  setGateLit(false)

  // traffic on the roads
  for (let i = 0; i < L.cars; i++) {
    const alongX = rand() < 0.5
    const line = lines[Math.floor(rand() * lines.length)]
    const dir = rand() < 0.5 ? 1 : -1
    const kind = rand()
    const car = place(kind < 0.2 ? 'bike' : kind < 0.5 ? 'taxi' : 'car', 0, 0, 0)
    car.userData = { alongX, line: line + dir * 3.2, dir, speed: 8 + rand() * 9, t: (rand() - 0.5) * ext }
    state.cars.push(car)
  }
  for (let i = 0; i < L.flyers; i++) {
    const f = place('flying_car', 0, 0, 0)
    f.userData = { alongX: rand() < 0.5, line: lines[Math.floor(rand() * lines.length)], dir: rand() < 0.5 ? 1 : -1,
                   speed: 14 + rand() * 14, t: (rand() - 0.5) * ext, y: 18 + rand() * 40, phase: rand() * 6 }
    state.flyers.push(f)
  }
  // people walking along pavements
  const looks = ['person_a', 'person_b', 'person_c', 'person_d']
  for (let i = 0; i < L.people; i++) {
    const c = centers[Math.floor(rand() * centers.length)]
    const alongX = rand() < 0.5
    const off = (rand() < 0.5 ? -1 : 1) * (BLOCK / 2 - 1.2)
    const p = place(looks[i % looks.length], 0, 0.15, 0)
    p.userData = { type: 'person', c, alongX, off, t: (rand() - 0.5) * (BLOCK - 4), dir: rand() < 0.5 ? 1 : -1,
                   speed: 1 + rand() * 0.8, phase: rand() * 6, line: LINES[i % LINES.length] }
    state.people.push(p)
    state.interact.push(p)
  }

  // rain
  const n = L.rain
  const pos = new Float32Array(n * 6)
  for (let i = 0; i < n; i++) {
    const x = (Math.random() - 0.5) * 120, y = Math.random() * 60, z = (Math.random() - 0.5) * 120
    pos.set([x, y, z, x + 0.05, y - 0.9, z], i * 6)
  }
  const rg = new THREE.BufferGeometry()
  rg.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  state.rain = new THREE.LineSegments(rg, new THREE.LineBasicMaterial({ color: 0x6f7aa8, transparent: true, opacity: 0.35 }))
  scene.add(state.rain)

  flushStatic()

  // start at the opposite corner from the gate
  camera.position.set(lines[0] + 2, EYE, lines[0] + 2)
  camera.rotation.set(0, Math.PI * 1.25, 0)
  camera.lookAt(lines[0] + 2, EYE + 2, 0)      // look down the street, not into a wall

  composer = new EffectComposer(renderer)
  composer.addPass(new RenderPass(scene, camera))
  bloom = new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), 0.4, 0.4, 0.88)
  composer.addPass(bloom)
  composer.addPass(new OutputPass())

  $('lvl').textContent = `${index + 1} ${L.name}`
  updateHud()
}

// ---------------------------------------------------------------- kit level
// One street from the Blender kit: 48 m of shophouses, a dead end to the west and a T-junction to the east.
function buildKitLevel(index) {
  const L = LEVELS[index]
  const rand = rng(1000 + index * 77)
  $('talk').style.display = 'none'
  talkTimer = 0
  scene = new THREE.Scene()
  scene.background = new THREE.Color(0x0b0d14)
  scene.fog = new THREE.FogExp2(0x0d1018, 0.016)       // rain haze over an overcast night
  const env = neonEnv()
  scene.environment = env
  scene.add(new THREE.HemisphereLight(0x5a6890, 0x14141a, 0.55))
  const moon = new THREE.DirectionalLight(0xaab8ff, 0.25)
  moon.position.set(-60, 120, 40)
  scene.add(moon)

  Object.assign(state, {
    level: index, collected: 0, total: L.shards, time: 0, done: false, gateOpen: false,
    colliders: [], shards: [], people: [], cars: [], flyers: [], interact: [], ext: 80, train: null,
  })
  const built = buildKitStatic(scene, env)
  state.colliders.push(...built.colliders)
  state.lots = built.colliders.map(c => ({ x: c.x, z: c.z, ex: c.hx * 2, ez: c.hz * 2 }))
  // keep the player in the street and the junction mouth
  for (const [x, z, hx, hz] of [[8, -10.4, 34, 0.5], [8, 10.4, 34, 0.5], [-24.6, 0, 0.5, 11], [37, 0, 0.5, 11]])
    state.colliders.push({ x, z, hx, hz })

  // distant towers past the rooftops, lost in the haze
  const far = ['megablock', 'arcology', 'glass_tower', 'corp_hq', 'twin_towers'].filter(n => models[n])
  for (let k = 0; k < 18; k++) {
    const a = (k / 18) * Math.PI * 2 + rand() * 0.15
    const r = 110 + rand() * 80
    stat(far[k % far.length], 8 + Math.cos(a) * r, 0, Math.sin(a) * r, rand() * 6, 1.4 + rand())
  }

  // shards on the pavements and in the junction
  const spots = [[-17, -7.6], [-3, 8.2], [9, -8.4], [21, 7.6], [30, -6], [-12, 7.8], [4, -7.4]]
  for (let i = 0; i < L.shards; i++) {
    const [x, z] = spots.splice(Math.floor(rand() * spots.length), 1)[0]
    const sh = place('shard', x, 1.3, z)
    sh.userData = { type: 'shard', baseY: 1.3, phase: rand() * 6 }
    state.shards.push(sh)
    state.interact.push(sh)
  }
  // exit gate in the junction, in front of the end terrace, facing back down the street
  state.gate = place('exit_gate', 33, 0, 0, -Math.PI / 2)
  state.gate.userData = { type: 'gate' }
  state.interact.push(state.gate)
  setGateLit(false)

  // people on both pavements
  const looks = ['person_a', 'person_b', 'person_c', 'person_d']
  for (let i = 0; i < L.people; i++) {
    const z = (i % 2 ? 1 : -1) * (7.2 + rand() * 1.6)
    const p = place(looks[i % looks.length], 0, 0.15, 0)
    p.userData = { type: 'person', kit: true, z, xmin: -22, xmax: 22, t: -20 + rand() * 40, dir: rand() < 0.5 ? 1 : -1,
                   speed: 0.9 + rand() * 0.7, phase: rand() * 6, line: LINES[i % LINES.length] }
    state.people.push(p)
    state.interact.push(p)
  }
  for (let i = 0; i < L.flyers; i++) {
    const f = place('flying_car', 0, 0, 0)
    f.userData = { alongX: rand() < 0.6, line: (rand() - 0.5) * 60, dir: rand() < 0.5 ? 1 : -1,
                   speed: 14 + rand() * 12, t: (rand() - 0.5) * 80, y: 34 + rand() * 30, phase: rand() * 6 }
    state.flyers.push(f)
  }

  const n = L.rain
  const pos = new Float32Array(n * 6)
  for (let i = 0; i < n; i++) {
    const x = (Math.random() - 0.5) * 120, y = Math.random() * 60, z = (Math.random() - 0.5) * 120
    pos.set([x, y, z, x + 0.05, y - 0.9, z], i * 6)
  }
  const rg = new THREE.BufferGeometry()
  rg.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  state.rain = new THREE.LineSegments(rg, new THREE.LineBasicMaterial({ color: 0x5a6680, transparent: true, opacity: 0.3 }))
  scene.add(state.rain)
  flushStatic()

  // start where the Blender comparison camera stands, looking down the street
  const cam = built.cameras.CAM_eye_street
  camera.position.set(cam.p[0], EYE, cam.p[2])
  camera.lookAt(cam.p[0] + cam.d[0], EYE, cam.p[2] + cam.d[2])

  composer = new EffectComposer(renderer)
  composer.addPass(new RenderPass(scene, camera))
  bloom = new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), 0.35, 0.5, 0.9)
  composer.addPass(bloom)
  composer.addPass(new OutputPass())
  // compile every shader and upload every texture now, not the first time each comes into view
  renderer.compile(scene, camera)
  scene.traverse(o => { if (o.material) for (const k of ['map', 'normalMap', 'roughnessMap', 'emissiveMap', 'aoMap'])
    if (o.material[k]) renderer.initTexture(o.material[k]) })
  $('lvl').textContent = `${index + 1} ${L.name}`
  updateHud()
}

const LINES = [
  'Rain again. The drains on this street have been blocked since spring.',
  'If you are after shards, try the alleys by the market. People drop them there.',
  'The exit gate only opens once the grid reads every shard in the district.',
  'I used to fix bikes at the repair shop. Now I just watch the flyers go past.',
  'Noodle 24 is open all night. The owner never seems to sleep.',
  'Patrol drones skip this block. Nobody knows why.',
]

function setGateLit(on) {
  state.gate.traverse(o => {
    if (o.isMesh && o.material.emissive) {
      o.material = o.material.clone()
      o.material.emissiveIntensity = on ? 1 : 0.15
    }
  })
}

// ---------------------------------------------------------------- collision
function blocked(x, z, r = RADIUS) {
  for (const c of state.colliders)
    if (Math.abs(x - c.x) < c.hx + r && Math.abs(z - c.z) < c.hz + r) return true
  return false
}

function move(dt) {
  const speed = (keys.ShiftLeft || keys.ShiftRight) ? RUN : WALK
  const f = (keys.KeyW ? 1 : 0) - (keys.KeyS ? 1 : 0)
  const s = (keys.KeyD ? 1 : 0) - (keys.KeyA ? 1 : 0)
  if (!f && !s) return
  const len = Math.hypot(f, s)
  const before = camera.position.clone()
  controls.moveForward((f / len) * speed * dt)
  controls.moveRight((s / len) * speed * dt)
  const target = camera.position.clone()
  // slide along walls: try x and z separately
  camera.position.copy(before)
  if (!blocked(target.x, before.z)) camera.position.x = target.x
  if (!blocked(camera.position.x, target.z)) camera.position.z = target.z
  camera.position.y = EYE + Math.sin(state.time * speed * 1.6) * 0.03
}

// ---------------------------------------------------------------- interaction
const ray = new THREE.Raycaster()
const center = new THREE.Vector2(0, 0)

function rootOf(o) {
  while (o && !o.userData?.type) o = o.parent
  return o
}

function lookTarget() {
  ray.setFromCamera(center, camera)
  ray.far = REACH + 2
  const hits = ray.intersectObjects(state.interact, true)
  if (!hits.length) return null
  const root = rootOf(hits[0].object)
  return root && hits[0].distance <= (root.userData.type === 'gate' ? REACH + 2 : REACH) ? root : null
}

function interact() {
  const t = lookTarget()
  if (!t) return
  const u = t.userData
  if (u.type === 'shard') {
    scene.remove(t)
    state.shards = state.shards.filter(s => s !== t)
    state.interact = state.interact.filter(s => s !== t)
    state.collected++
    if (state.collected === state.total) { state.gateOpen = true; setGateLit(true); say('All shards read. The exit gate is open.') }
    updateHud()
  } else if (u.type === 'gate') {
    if (state.gateOpen) finishLevel()
    else say(`The gate needs ${state.total - state.collected} more shard${state.total - state.collected === 1 ? '' : 's'}.`)
  } else if (u.type === 'person') {
    say(u.line)
  }
}

let talkTimer = 0
function say(text) {
  $('talk').textContent = text
  $('talk').style.display = 'block'
  talkTimer = 4
}

addEventListener('mousedown', e => {
  if (e.button === 0 && controls.isLocked) interact()
})

// ---------------------------------------------------------------- level flow
function overlay(title, body, go) {
  $('ovTitle').textContent = title
  $('ovBody').textContent = body
  $('ovGo').textContent = go
  $('overlay').style.display = 'grid'
}

function finishLevel() {
  state.done = true
  state.stats.push({ level: state.level + 1, time: +state.time.toFixed(1), shards: state.total })
  controls.unlock()
  const next = state.level + 1
  if (next < LEVELS.length) {
    overlay(`Level ${state.level + 1} cleared`, `${state.time.toFixed(1)} s. Next up: ${LEVELS[next].name}.`, 'Click to continue')
    pendingLevel = next
  } else {
    overlay('District cleared', state.stats.map(s => `Level ${s.level}: ${s.time} s`).join('   '), 'Click to play again')
    pendingLevel = 0
    state.stats = []
  }
}

let pendingLevel = null
$('overlay').addEventListener('click', () => {
  if (pendingLevel !== null) { buildLevel(pendingLevel); pendingLevel = null }
  controls.lock()
})
controls.addEventListener('lock', () => { $('overlay').style.display = 'none'; state.running = true })
controls.addEventListener('unlock', () => {
  state.running = false
  if (!state.done) overlay('Paused', LEVELS[state.level].name, 'Click to resume')
})

function updateHud() {
  $('shards').textContent = `${state.collected}/${state.total}`
}

// ---------------------------------------------------------------- update loop
const clock = new THREE.Clock()
// Adaptive resolution: if frames stay slow for 2 s, render fewer pixels (down to 60 %); recover when fast.
let pixelRatio = Math.min(devicePixelRatio, 1.25), slowFor = 0, fastFor = 0
function adaptResolution(dt) {
  if (!state.running) return
  if (dt > 1 / 45) { slowFor += dt; fastFor = 0 } else if (dt < 1 / 70) { fastFor += dt; slowFor = 0 }
  let next = pixelRatio
  if (slowFor > 2 && pixelRatio > 0.6) next = Math.max(0.6, pixelRatio - 0.15)
  if (fastFor > 4 && pixelRatio < Math.min(devicePixelRatio, 1.25)) next = Math.min(Math.min(devicePixelRatio, 1.25), pixelRatio + 0.15)
  if (next !== pixelRatio) {
    pixelRatio = next
    slowFor = fastFor = 0
    renderer.setPixelRatio(pixelRatio)
    composer?.setPixelRatio?.(pixelRatio)
    composer?.setSize(innerWidth, innerHeight)
  }
}
function tick() {
  const dt = Math.min(clock.getDelta(), 0.05)
  adaptResolution(clock.elapsedTime > 1 ? dt : 0)
  const now = clock.elapsedTime
  if (state.running) {
    state.time += dt
    move(dt)
    $('time').textContent = state.time.toFixed(1)
  }
  const half = state.ext / 2
  for (const c of state.cars) {
    const u = c.userData
    u.t += u.dir * u.speed * dt
    if (u.t > half) u.t = -half
    if (u.t < -half) u.t = half
    if (u.alongX) { c.position.set(u.t, 0, u.line); c.rotation.y = u.dir > 0 ? 0 : Math.PI }
    else { c.position.set(u.line, 0, u.t); c.rotation.y = u.dir > 0 ? -Math.PI / 2 : Math.PI / 2 }
  }
  for (const f of state.flyers) {
    const u = f.userData
    u.t += u.dir * u.speed * dt
    if (u.t > half + 40) u.t = -half - 40
    if (u.t < -half - 40) u.t = half + 40
    const y = u.y + Math.sin(now + u.phase) * 0.6
    if (u.alongX) { f.position.set(u.t, y, u.line); f.rotation.y = u.dir > 0 ? 0 : Math.PI }
    else { f.position.set(u.line, y, u.t); f.rotation.y = u.dir > 0 ? -Math.PI / 2 : Math.PI / 2 }
  }
  for (const p of state.people) {
    const u = p.userData
    u.t += u.dir * u.speed * dt
    if (u.kit) {
      if (u.t > u.xmax || u.t < u.xmin) { u.dir *= -1; u.t = Math.max(u.xmin, Math.min(u.xmax, u.t)) }
      p.position.set(u.t, 0.15 + Math.abs(Math.sin(now * 6 + u.phase)) * 0.04, u.z)
      p.rotation.y = u.dir > 0 ? Math.PI : 0
      continue
    }
    const lim = BLOCK / 2 - 3
    if (Math.abs(u.t) > lim) { u.dir *= -1; u.t = Math.sign(u.t) * lim }
    // models face -X in Blender, which stays -X in three.js
    if (u.alongX) { p.position.set(u.c.x + u.t, 0.15 + Math.abs(Math.sin(now * 6 + u.phase)) * 0.04, u.c.z + u.off); p.rotation.y = u.dir > 0 ? Math.PI : 0 }
    else { p.position.set(u.c.x + u.off, 0.15 + Math.abs(Math.sin(now * 6 + u.phase)) * 0.04, u.c.z + u.t); p.rotation.y = u.dir > 0 ? Math.PI / 2 : -Math.PI / 2 }
  }
  if (state.train) {
    const u = state.train.userData
    u.t += u.speed * dt
    if (u.t > half + 30) u.t = -half - 30
    state.train.position.x = u.t
  }
  for (const s of state.shards) {
    s.rotation.y += dt * 1.6
    s.position.y = s.userData.baseY + Math.sin(now * 2 + s.userData.phase) * 0.15
  }
  if (state.rain) {
    state.rain.position.set(camera.position.x, 0, camera.position.z)
    state.rain.position.y = -((now * 22) % 60) + 30
  }
  if (talkTimer > 0 && (talkTimer -= dt) <= 0) $('talk').style.display = 'none'

  const t = state.running ? lookTarget() : null
  const hint = $('hint')
  if (t) {
    hint.style.display = 'block'
    hint.textContent = { shard: 'Click to take shard', gate: state.gateOpen ? 'Click to leave' : 'Gate locked', person: 'Click to talk' }[t.userData.type]
  } else hint.style.display = 'none'

  if (composer) composer.render()
  drawMinimap($('map'), state, camera, controls)
  requestAnimationFrame(tick)
}

// ---------------------------------------------------------------- debug
// Open with ?debug to play without mouse lock (for automated tests and for touch screens).
if (new URLSearchParams(location.search).has('debug')) {
  window.game = { state, keys, camera, renderer, get scene() { return scene }, interact, lookTarget, buildLevel, finishLevel,
                  run() { $('overlay').style.display = 'none'; state.running = true } }
}

// ---------------------------------------------------------------- start
await loadModels()
buildLevel(0)
overlay(`Level 1: ${LEVELS[0].name}`, `Find ${LEVELS[0].shards} data shards in the streets, then walk to the green exit gate.`, 'Click to start')
tick()
