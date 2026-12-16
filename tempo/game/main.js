// Tempo game client. Owner: P1.
// TODO (P1): player movement (WASD), shooting toward mouse, enemies per params,
// 30 s waves, health, telemetry fields from HANDOFF.md, then postWave().
import mockSession from '../mocks/session.json'
import mockWave from '../mocks/wave.json'

const API = 'http://localhost:8000'
const canvas = document.getElementById('c')
const ctx = canvas.getContext('2d')
const $ = id => document.getElementById(id)

let state = { session: null, level: 3, params: null, waveNo: 0 }

async function api(path, body, mock) {
  try {
    const r = await fetch(API + path, {
      method: body ? 'POST' : 'GET',
      headers: { 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined,
    })
    if (!r.ok) throw new Error(r.status)
    $('status').textContent = 'server'
    return await r.json()
  } catch {
    $('status').textContent = 'mock data'
    return mock
  }
}

async function startSession(name) {
  const s = await api('/api/session', { player_name: name }, mockSession)
  state = { ...state, session: s, level: s.level, params: s.params }
}

// Call this at the end of every wave with the full telemetry body.
export async function postWave(telemetry) {
  const res = await api('/api/wave', { session_id: state.session.session_id, ...telemetry }, mockWave)
  state.level = res.next_level
  state.params = res.params
  return res
}

function draw() {
  ctx.clearRect(0, 0, canvas.width, canvas.height)
  ctx.fillStyle = '#e4002b'
  ctx.beginPath()
  ctx.arc(canvas.width / 2, canvas.height / 2, 12, 0, Math.PI * 2)
  ctx.fill()
  ctx.fillStyle = '#888'
  ctx.font = '18px system-ui'
  ctx.fillText('Template: game loop goes here (P1)', 24, 36)
  $('lvl').textContent = `Level ${state.level}`
  $('wave').textContent = `Wave ${state.waveNo}`
  requestAnimationFrame(draw)
}

await startSession(prompt('Player name?') || 'Guest')
draw()
