import React, { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { ChairSize, SensorFault, World, WorldRunResponse } from '../types'
import { PlaybackBar, usePlayback } from './Playback'
import { SensorPanel } from './SensorPanel'
import { WorldScene } from './WorldScene'

const FIELD = 'w-full min-h-[44px] rounded-xl border border-[#14201B]/15 bg-white px-3 text-sm'
const message = (err: unknown) => (err instanceof Error ? err.message : 'The simulation failed')

function outcomeText(result: WorldRunResponse): string {
  switch (result.outcome) {
    case 'arrived':
      return 'Reached the end without touching anything'
    case 'contact':
      return `Touched: ${result.contact?.object} at ${result.contact?.speed_mps.toFixed(2)} m/s`
    case 'tipped':
      return 'The chair tipped over'
    case 'timeout':
      return 'Did not finish in time'
  }
}

export const WorldsLab: React.FC = () => {
  const [worlds, setWorlds] = useState<World[]>([])
  const [worldId, setWorldId] = useState('')
  const [chair, setChair] = useState<ChairSize>('standard')
  const [fault, setFault] = useState<SensorFault>('none')
  const [seed, setSeed] = useState(42)
  const [result, setResult] = useState<WorldRunResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.getWorlds().then(
      (list) => {
        setWorlds(list)
        setWorldId(list[0]?.id ?? '')
      },
      (err) => setError(message(err)),
    )
  }, [])

  const world = worlds.find((w) => w.id === worldId)
  const frames = result?.frames ?? []
  const playback = usePlayback(frames.length)
  const frame = frames[playback.index] ?? null
  // The latest sensor reading at this moment of the playback
  const reading = (frame && result?.sensors.readings.findLast((r) => r.t <= frame.t)) ?? null

  const run = async (runSeed: number) => {
    setSeed(runSeed)
    setLoading(true)
    setError(null)
    try {
      setResult(await api.runWorld({ world_id: worldId, chair, seed: runSeed, sensor_fault: fault }))
      playback.restart()
    } catch (err) {
      setError(message(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <section className="space-y-8">
      <div className="max-w-3xl">
        <h1 className="text-3xl sm:text-4xl font-extrabold">3D worlds</h1>
        <p className="mt-3 text-[#5B6B63]">
          Send a wheelchair through homes, corridors, ramps and lifts. Its virtual LiDAR and
          depth camera record what they see, but do not steer yet: it follows a fixed route and can bump into people. The layouts are invented, not surveys of real buildings.
        </p>
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 rounded-3xl bg-white border border-[#14201B]/10 p-4 space-y-4">
          <div className="h-[500px]">
            {world && <WorldScene world={world} spec={result?.spec ?? null} frames={frames} frame={frame} reading={reading} />}
          </div>
          {frame && <PlaybackBar playback={playback} frame={frame} />}
        </div>

        <div className="rounded-3xl bg-white border border-[#14201B]/10 p-6 space-y-5">
          <label className="block text-sm font-medium">
            World
            <select
              className={FIELD} value={worldId} disabled={loading}
              onChange={(e) => {
                setWorldId(e.target.value)
                setResult(null)
              }}
            >
              {worlds.map((w) => <option key={w.id} value={w.id}>{w.label}</option>)}
            </select>
          </label>
          {world && (
            <div className="text-sm text-[#5B6B63] space-y-2">
              <p>{world.description}</p>
              {world.doors.length > 0 && (
                <p>Openings: {world.doors.map((d) => `${d.name} ${(d.width * 100).toFixed(0)} cm`).join(', ')}.</p>
              )}
            </div>
          )}
          <label className="block text-sm font-medium">
            Wheelchair
            <select className={FIELD} value={chair} disabled={loading} onChange={(e) => setChair(e.target.value as ChairSize)}>
              <option value="compact">Compact indoor (58 cm wide)</option>
              <option value="standard">Standard (65 cm wide)</option>
              <option value="wide">Wide heavy-duty (76 cm wide)</option>
            </select>
          </label>
          <label className="block text-sm font-medium">
            Sensor fault (starts after 3 s)
            <select className={FIELD} value={fault} disabled={loading} onChange={(e) => setFault(e.target.value as SensorFault)}>
              <option value="none">None</option>
              <option value="lidar_dead">LiDAR stops working</option>
              <option value="lidar_dirty">LiDAR partly covered by dirt</option>
              <option value="lidar_frozen">LiDAR picture freezes</option>
              <option value="camera_dead">Depth camera stops working</option>
              <option value="camera_noisy">Depth camera gets very noisy</option>
            </select>
          </label>
          <button
            onClick={() => run(seed)} disabled={loading || !world}
            className="w-full min-h-[48px] rounded-xl bg-[#17352B] text-white font-semibold disabled:opacity-60"
          >
            {loading ? 'Running…' : 'Drive this world'}
          </button>
          <button
            onClick={() => run(seed + 1)} disabled={loading || !world}
            className="w-full min-h-[48px] rounded-xl border border-[#14201B]/20 font-semibold disabled:opacity-60"
          >
            Try a new variation
          </button>
          <p className="text-xs text-[#5B6B63]">
            Variation {seed}. It changes the starting position and when people walk by. The same number always repeats the
            same run.
          </p>
          {error && <p role="alert" className="text-sm text-[#C2410C] break-words">{error}</p>}
          {result && (
            <div role="status" className="rounded-2xl bg-[#F4F2EC] p-4 text-sm space-y-1">
              <p className={`font-bold ${result.outcome === 'arrived' ? 'text-[#1F7A4D]' : 'text-[#C2410C]'}`}>
                {outcomeText(result)}
              </p>
              <p className="text-[#5B6B63]">
                {result.summary.distance_m.toFixed(1)} m in {result.summary.duration_s.toFixed(0)} s, largest tilt{' '}
                {result.summary.max_tilt_deg.toFixed(1)}°
              </p>
            </div>
          )}
        </div>
      </div>
      {result && reading && <SensorPanel sensors={result.sensors} reading={reading} />}
    </section>
  )
}
