// Tempo dashboard. Owner: P2.
// Live view of one player: difficulty per wave, the engine's belief, the
// profile (playstyle, skill, strengths, weaknesses, trend), coaching tips,
// death heatmap, and the evaluation. Polls the server every 3 s and falls
// back to the example responses in ../../mocks when the server is down.
import { useEffect, useMemo, useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceArea, ResponsiveContainer,
  Tooltip, XAxis, YAxis, LabelList,
} from 'recharts'
import mockProfile from '../../mocks/profile.json'
import mockTips from '../../mocks/tips.json'
import mockEval from '../../mocks/eval.json'
import accuracyPng from '../../docs/eval/5_model_accuracy.png'
import benchPng from '../../docs/eval/4_bench.png'
import './styles.css'

const API = import.meta.env.VITE_TEMPO_API || 'http://localhost:8000'
const C = { blue: '#257de0', orange: '#f47230', aqua: '#00b894', base: '#a6a6a6', grid: '#ececec', text2: '#666' }
const ENEMY_COLORS = [C.blue, C.orange, C.aqua]   // categorical slots in fixed order
const HEAT = ['#f7f7f7', '#ececec', '#dddddd', '#cacaca', '#b4b4b4', '#9a9a9a']   // grey ramp, so enemy-coloured dots stand out
const pct = v => (v == null ? '–' : `${Math.round(v * 100)}%`)

async function getJson(path) {
  const r = await fetch(API + path)
  if (!r.ok) throw new Error(r.status)
  return r.json()
}

export default function App() {
  const [players, setPlayers] = useState([])
  const [playerId, setPlayerId] = useState(null)
  const [profile, setProfile] = useState(mockProfile)
  const [tips, setTips] = useState(mockTips)
  const [evaluation, setEvaluation] = useState(mockEval)
  const [engine, setEngine] = useState(null)
  const [live, setLive] = useState(false)

  useEffect(() => {   // player list, every 5 s
    const load = () => getJson('/api/players').then(ps => {
      setPlayers(ps)
      setPlayerId(cur => cur ?? (ps.length ? ps[ps.length - 1].player_id : null))
    }).catch(() => setLive(false))
    load()
    getJson('/api/eval').then(setEvaluation).catch(() => {})
    getJson('/api/engine').then(setEngine).catch(() => {})
    const t = setInterval(load, 5000)
    return () => clearInterval(t)
  }, [])

  useEffect(() => {   // the selected player, every 3 s
    if (!playerId) return
    const load = () => Promise.all([getJson(`/api/player/${playerId}/profile`), getJson(`/api/player/${playerId}/tips`)])
      .then(([p, t]) => { setProfile(p); setTips(t); setLive(true) })
      .catch(() => setLive(false))
    load()
    const t = setInterval(load, 3000)
    return () => clearInterval(t)
  }, [playerId])

  const waves = profile.waves || []
  const [low, high] = profile.flow_band || [0.2, 0.7]
  const lastLevel = waves.length ? waves[waves.length - 1].level : null

  return (
    <main>
      <header>
        <div>
          <h1>Tempo dashboard</h1>
          <p className="muted">
            {live ? 'Live from the server' : 'Example data (server offline)'}
            {engine && ` · engine: ${engine.neural ? 'neural-guided bandit' : 'tuned bandit'}`}
          </p>
        </div>
        <label className="picker">
          Player{' '}
          <select value={playerId ?? ''} onChange={e => setPlayerId(e.target.value)} disabled={!players.length}>
            {!players.length && <option value="">{profile.player_id}</option>}
            {players.map(p => <option key={p.player_id} value={p.player_id}>{p.name} ({p.player_id})</option>)}
          </select>
        </label>
      </header>

      <section className="tiles">
        <Tile label="Waves in flow" value={pct(profile.flow_rate)} note={`${waves.length} waves played`} />
        <Tile label="Playstyle" value={profile.cluster}
              note={profile.cluster_confidence != null ? `${pct(profile.cluster_confidence)} confidence` : ''} />
        <Tile label="Skill level" value={profile.skill_level ?? '–'} />
        <Tile label="Trend" value={(profile.trend ?? '–').replace('_', ' ')} />
        <Tile label="Current level" value={lastLevel ?? '–'} note="1 easiest · 5 hardest" />
      </section>

      <section className="row">
        <Card title="Difficulty level per wave" note="Filled dot: the wave was in flow.">
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={waves} margin={{ top: 8, right: 16, bottom: 4, left: -16 }}>
              <CartesianGrid stroke={C.grid} vertical={false} />
              <XAxis dataKey="wave_no" tickLine={false} />
              <YAxis domain={[1, 5]} ticks={[1, 2, 3, 4, 5]} tickLine={false} axisLine={false} />
              <Tooltip formatter={(v, n) => [v, n === 'level' ? 'Level' : n]} labelFormatter={w => `Wave ${w}`} />
              <Line type="stepAfter" dataKey="level" stroke={C.blue} strokeWidth={2} isAnimationActive={false}
                    dot={({ cx, cy, payload, index }) => (
                      <circle key={index} cx={cx} cy={cy} r={5} stroke={C.blue} strokeWidth={2}
                              fill={payload.in_flow ? C.blue : '#fff'} />)} />
            </LineChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Health lost per wave" note={`Shaded: this player's flow band, ${pct(low)}–${pct(high)}.`}>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={waves} margin={{ top: 8, right: 16, bottom: 4, left: -16 }}>
              <CartesianGrid stroke={C.grid} vertical={false} />
              <ReferenceArea y1={low} y2={high} fill={C.aqua} fillOpacity={0.12} />
              <XAxis dataKey="wave_no" tickLine={false} />
              <YAxis domain={[0, 1]} tickFormatter={pct} tickLine={false} axisLine={false} />
              <Tooltip formatter={v => [pct(v), 'Health lost']} labelFormatter={w => `Wave ${w}`} />
              <Bar dataKey="damage_taken_ratio" radius={[4, 4, 0, 0]} isAnimationActive={false}>
                {waves.map((w, i) => <Cell key={i} fill={w.in_flow ? C.blue : C.base} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Card>
      </section>

      <section className="row">
        <Card title="Engine belief: chance of flow at each level"
              note="After the latest wave. Includes the player model's prediction.">
          {profile.belief ? (
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={profile.belief.map((p, i) => ({ level: i + 1, p }))}
                        margin={{ top: 20, right: 16, bottom: 4, left: -16 }}>
                <CartesianGrid stroke={C.grid} vertical={false} />
                <XAxis dataKey="level" tickFormatter={l => `L${l}`} tickLine={false} />
                <YAxis domain={[0, 1]} tickFormatter={pct} tickLine={false} axisLine={false} />
                <Tooltip formatter={v => [pct(v), 'Chance of flow']} labelFormatter={l => `Level ${l}`} />
                <Bar dataKey="p" radius={[4, 4, 0, 0]} isAnimationActive={false}>
                  {profile.belief.map((_, i) => <Cell key={i} fill={i + 1 === lastLevel ? C.blue : '#9dc8f7'} />)}
                  <LabelList dataKey="p" position="top" formatter={pct} fontSize={11} fill="#191919" />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          ) : <p className="muted">No decisions logged yet.</p>}
        </Card>
        <Card title="Playstyle" note="Soft membership: real players blend styles (docs/eval/README.md).">
          <HBars data={Object.entries(profile.cluster_probabilities || {}).map(([k, v]) => ({ name: k, v }))}
                 highlight={profile.cluster} fmt={pct} />
          <div className="lists">
            <List title="Strengths" items={profile.strengths} />
            <List title="Weaknesses" items={profile.weaknesses} />
          </div>
        </Card>
      </section>

      <section className="row">
        <Card title="Coach" note={tips.source === 'llm' ? 'Written by the LLM, checked against the evidence.' : 'Template tips.'}>
          <ol className="tips">{(tips.tips || []).map((t, i) => <li key={i}>{t}</li>)}</ol>
          {tips.evidence?.length > 0 && (
            <details>
              <summary>Evidence ({tips.evidence.length} facts)</summary>
              <ul className="evidence">{tips.evidence.map(e => <li key={e.id}>{e.text}</li>)}</ul>
            </details>
          )}
        </Card>
        <Card title="Where and how they die"
              note={signalNote(profile.signals)}>
          <div className="deaths">
            <Heatmap deaths={profile.deaths || []} grid={profile.signals?.heatmap} />
            <HBars data={Object.entries(profile.signals?.deaths_by_enemy || {}).map(([k, v]) => ({ name: k, v }))}
                   fmt={v => v} colors={ENEMY_COLORS} />
          </div>
        </Card>
      </section>

      <section className="row">
        <Card title="Fixed level 3 vs the adaptive engine" note={`Waves in flow, ${evaluation.note}.`}>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={(evaluation.players || []).map(p => ({
              name: p, fixed: evaluation.static_flow_rate[p], adaptive: evaluation.adaptive_flow_rate[p] }))}
                      margin={{ top: 20, right: 16, bottom: 4, left: -16 }} barGap={2}>
              <CartesianGrid stroke={C.grid} vertical={false} />
              <XAxis dataKey="name" tickLine={false} />
              <YAxis domain={[0, 1]} tickFormatter={pct} tickLine={false} axisLine={false} />
              <Tooltip formatter={(v, n) => [pct(v), n === 'fixed' ? 'Fixed level 3' : 'Adaptive engine']} />
              <Bar dataKey="fixed" fill={C.base} radius={[4, 4, 0, 0]} isAnimationActive={false}>
                <LabelList dataKey="fixed" position="top" formatter={pct} fontSize={11} fill="#191919" />
              </Bar>
              <Bar dataKey="adaptive" fill={C.blue} radius={[4, 4, 0, 0]} isAnimationActive={false}>
                <LabelList dataKey="adaptive" position="top" formatter={pct} fontSize={11} fill="#191919" />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          <p className="legend"><span style={{ background: C.base }} /> Fixed level 3 <span style={{ background: C.blue }} /> Adaptive engine</p>
        </Card>
      </section>

      <section className="row">
        <Card title="Model accuracy" note="Orange: real Call of Duty players (Kaggle). Blue: simulated or synthetic.">
          <img src={accuracyPng} alt="Accuracy of each Tempo model on real and simulated data" />
        </Card>
      </section>
      <section className="row">
        <Card title="Policy benchmark" note="Simulated players with mid-session shifts and a quit model.">
          <img src={benchPng} alt="Flow, waves played and level changes for each difficulty policy" />
        </Card>
      </section>
    </main>
  )
}

function signalNote(s) {
  if (!s) return ''
  const parts = []
  if (s.avg_time_to_first_damage_s != null) parts.push(`first hit after ${s.avg_time_to_first_damage_s} s`)
  if (s.headshot_rate != null) parts.push(`headshot rate ${pct(s.headshot_rate)}`)
  return parts.length ? `On average: ${parts.join(', ')}.` : 'Death positions on the 800 × 600 arena map.'
}

function Tile({ label, value, note }) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className="tile-value">{value}</div>
      {note && <div className="tile-note">{note}</div>}
    </div>
  )
}

function Card({ title, note, children }) {
  return (
    <div className="card">
      <h2>{title}</h2>
      {note && <p className="muted small">{note}</p>}
      {children}
    </div>
  )
}

function List({ title, items }) {
  return (
    <div>
      <h3>{title}</h3>
      <ul>{(items || []).map(x => <li key={x}>{x}</li>)}</ul>
    </div>
  )
}

function HBars({ data, highlight, fmt, colors }) {
  if (!data.length) return <p className="muted">No data yet.</p>
  return (
    <ResponsiveContainer width="100%" height={36 * data.length + 10}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 40, bottom: 0, left: 0 }}>
        <XAxis type="number" hide domain={[0, 'dataMax']} />
        <YAxis type="category" dataKey="name" width={90} tickLine={false} axisLine={false} />
        <Tooltip formatter={v => [fmt(v), '']} />
        <Bar dataKey="v" barSize={14} radius={[0, 4, 4, 0]} isAnimationActive={false}>
          {data.map((d, i) => <Cell key={d.name}
            fill={colors ? colors[i % colors.length] : (d.name === highlight ? C.blue : '#9dc8f7')} />)}
          <LabelList dataKey="v" position="right" formatter={fmt} fontSize={11} fill="#191919" />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

function Heatmap({ deaths, grid }) {
  const W = 800, H = 600
  const cells = grid?.grid || []
  const max = Math.max(1, ...cells.flat())
  const rows = cells.length, cols = cells[0]?.length || 0
  const types = useMemo(() => [...new Set(deaths.map(d => d.enemy_type))], [deaths])
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="heatmap" role="img" aria-label={`Death positions: ${deaths.length} deaths`}>
      {cells.map((row, y) => row.map((n, x) => (
        <rect key={`${x}-${y}`} x={(x * W) / cols + 2} y={(y * H) / rows + 2} width={W / cols - 4} height={H / rows - 4}
              rx={6} fill={HEAT[Math.round((n / max) * (HEAT.length - 1))]}>
          <title>{`${n} death${n === 1 ? '' : 's'}`}</title>
        </rect>)))}
      {deaths.map((d, i) => (
        <circle key={i} cx={d.x} cy={d.y} r={22} stroke="#fff" strokeWidth={5}
                fill={ENEMY_COLORS[types.indexOf(d.enemy_type) % ENEMY_COLORS.length]}>
          <title>{`Killed by ${d.enemy_type}`}</title>
        </circle>))}
    </svg>
  )
}
