// Tempo dashboard. Owner: P2.
// TODO (P2): player picker (/api/players), belief bar chart, death heatmap,
// cluster + tips cards (/tips), static vs adaptive chart (/api/eval).
import { useEffect, useState } from 'react'
import { LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid } from 'recharts'
import mockProfile from '../../mocks/profile.json'

const API = 'http://localhost:8000'

export default function App() {
  const [profile, setProfile] = useState(mockProfile)
  const [source, setSource] = useState('mock data')
  const playerId = 'p_1' // TODO: from player picker

  useEffect(() => {
    const load = () =>
      fetch(`${API}/api/player/${playerId}/profile`)
        .then(r => (r.ok ? r.json() : Promise.reject()))
        .then(p => { setProfile(p); setSource('server') })
        .catch(() => setSource('mock data'))
    load()
    const t = setInterval(load, 3000)
    return () => clearInterval(t)
  }, [])

  return (
    <main style={{ padding: 24, maxWidth: 1100, margin: '0 auto' }}>
      <h1 style={{ marginBottom: 4 }}>Tempo dashboard</h1>
      <p style={{ color: '#666', marginTop: 0 }}>
        Player {profile.player_id} · flow rate {Math.round(profile.flow_rate * 100)}% · {profile.cluster} · source: {source}
      </p>
      <h2>Difficulty tier per segment</h2>
      <LineChart width={700} height={260} data={profile.segments}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis dataKey="seg_no" />
        <YAxis domain={[1, 5]} allowDecimals={false} />
        <Tooltip />
        <Line type="stepAfter" dataKey="tier" stroke="#e4002b" strokeWidth={3} />
      </LineChart>
    </main>
  )
}
