// North-up minimap in the bottom-left corner. Shows 90 m around the player.
import { Vector3 } from 'three'
const VIEW = 90

export function drawMinimap(cv, state, camera) {
  const g = cv.getContext('2d')
  const W = cv.width, H = cv.height
  const k = W / (VIEW * 2)
  const px = camera.position.x, pz = camera.position.z
  const sx = x => W / 2 + (x - px) * k
  const sz = z => H / 2 + (z - pz) * k

  g.clearRect(0, 0, W, H)
  g.fillStyle = '#121019'
  g.fillRect(0, 0, W, H)

  // buildings
  g.fillStyle = '#3b3750'
  for (const l of state.lots) {
    const x = sx(l.x - l.ex / 2), z = sz(l.z - l.ez / 2)
    if (x > W || z > H || x + l.ex * k < 0 || z + l.ez * k < 0) continue
    g.fillRect(x, z, l.ex * k, l.ez * k)
  }
  // city edge
  g.strokeStyle = '#5a5470'
  g.strokeRect(sx(-state.ext / 2), sz(-state.ext / 2), state.ext * k, state.ext * k)

  // shards
  g.fillStyle = '#39e6ff'
  for (const s of state.shards) {
    g.beginPath()
    g.arc(clamp(sx(s.position.x), W), clamp(sz(s.position.z), H), 3, 0, 7)
    g.fill()
  }
  // exit gate
  if (state.gate) {
    g.fillStyle = state.gateOpen ? '#4dff8a' : '#2d6b45'
    g.fillRect(clamp(sx(state.gate.position.x), W) - 4, clamp(sz(state.gate.position.z), H) - 4, 8, 8)
  }

  // player arrow, pointing where the camera looks
  const dir = camera.getWorldDirection(tmp)
  const a = Math.atan2(dir.z, dir.x)
  g.save()
  g.translate(W / 2, H / 2)
  g.rotate(a)
  g.fillStyle = '#ff2a8c'
  g.beginPath()
  g.moveTo(8, 0)
  g.lineTo(-5, -5)
  g.lineTo(-2, 0)
  g.lineTo(-5, 5)
  g.closePath()
  g.fill()
  g.restore()

  g.fillStyle = '#8c87a3'
  g.font = '11px Consolas, monospace'
  g.fillText('N', W / 2 - 3, 12)
}

const tmp = new Vector3()
function clamp(v, max) { return Math.max(4, Math.min(max - 4, v)) }
