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

const $ = id => document.getElementById(id)
const EYE = 1.7, RADIUS = 0.45, WALK = 5.5, RUN = 10, REACH = 4.5

// ---------------------------------------------------------------- renderer
const canvas = $('view')
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true })
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5))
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
}

function place(name, x, y, z, rotY = 0) {
  const o = models[name].clone()
  o.position.set(x, y, z)
  o.rotation.y = rotY
  scene.add(o)
  return o
}

// ---------------------------------------------------------------- level build
function buildLevel(index) {
  const L = LEVELS[index]
  const rand = rng(1000 + index * 77)
  $('talk').style.display = 'none'
  talkTimer = 0
  scene = new THREE.Scene()
  scene.background = new THREE.Color(0x0a0814)
  scene.fog = new THREE.FogExp2(0x120c22, 0.0085)

  scene.add(new THREE.HemisphereLight(0x8a80c0, 0x2a2638, 2.4))
  const moon = new THREE.DirectionalLight(0xb0c0ff, 1.4)
  moon.position.set(-80, 120, 40)
  scene.add(moon)

  const ext = cityExtent(L.blocks)
  Object.assign(state, {
    level: index, collected: 0, total: L.shards, time: 0, done: false, gateOpen: false,
    colliders: [], shards: [], people: [], cars: [], flyers: [], interact: [], ext,
  })

  // ground, pavements, lane markings
  const road = new THREE.Mesh(new THREE.PlaneGeometry(ext + 200, ext + 200),
    new THREE.MeshStandardMaterial({ color: 0x1a1822, roughness: 0.4, metalness: 0.15 }))
  road.rotation.x = -Math.PI / 2
  scene.add(road)
  const paveMat = new THREE.MeshStandardMaterial({ color: 0x3a3744, roughness: 0.85 })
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
    place(lot.name, lot.x, 0.15, lot.z, lot.rotY)
    state.colliders.push({ x: lot.x, z: lot.z, hx: lot.ex / 2, hz: lot.ez / 2 })
  }

  // street lamps and holo boards along block edges
  for (const c of centers) {
    for (let t = -BLOCK / 2 + 6; t < BLOCK / 2; t += 14) {
      place('streetlamp', c.x + t, 0.15, c.z - BLOCK / 2 + 0.8, -Math.PI / 2)
      place('streetlamp', c.x + t, 0.15, c.z + BLOCK / 2 - 0.8, Math.PI / 2)
    }
    if (rand() < 0.5) place('holo_board', c.x - BLOCK / 2 + 1.5, 0.15, c.z + (rand() - 0.5) * 20, Math.PI / 2)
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
    const car = place(rand() < 0.25 ? 'bike' : 'car', 0, 0, 0)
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
  const looks = ['person_a', 'person_b', 'person_c']
  for (let i = 0; i < L.people; i++) {
    const c = centers[Math.floor(rand() * centers.length)]
    const alongX = rand() < 0.5
    const off = (rand() < 0.5 ? -1 : 1) * (BLOCK / 2 - 1.2)
    const p = place(looks[i % 3], 0, 0.15, 0)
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

  // start at the opposite corner from the gate
  camera.position.set(lines[0] + 2, EYE, lines[0] + 2)
  camera.rotation.set(0, Math.PI * 1.25, 0)
  camera.lookAt(0, EYE, 0)

  composer = new EffectComposer(renderer)
  composer.addPass(new RenderPass(scene, camera))
  bloom = new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), 0.4, 0.4, 0.88)
  composer.addPass(bloom)
  composer.addPass(new OutputPass())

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
function tick() {
  const dt = Math.min(clock.getDelta(), 0.05)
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
    const lim = BLOCK / 2 - 3
    if (Math.abs(u.t) > lim) { u.dir *= -1; u.t = Math.sign(u.t) * lim }
    // models face -X in Blender, which stays -X in three.js
    if (u.alongX) { p.position.set(u.c.x + u.t, 0.15 + Math.abs(Math.sin(now * 6 + u.phase)) * 0.04, u.c.z + u.off); p.rotation.y = u.dir > 0 ? Math.PI : 0 }
    else { p.position.set(u.c.x + u.off, 0.15 + Math.abs(Math.sin(now * 6 + u.phase)) * 0.04, u.c.z + u.t); p.rotation.y = u.dir > 0 ? Math.PI / 2 : -Math.PI / 2 }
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
  window.game = { state, keys, camera, interact, lookTarget, buildLevel, finishLevel,
                  run() { $('overlay').style.display = 'none'; state.running = true } }
}

// ---------------------------------------------------------------- start
await loadModels()
buildLevel(0)
overlay(`Level 1: ${LEVELS[0].name}`, `Find ${LEVELS[0].shards} data shards in the streets, then walk to the green exit gate.`, 'Click to start')
tick()
