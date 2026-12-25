import React, { Component, lazy, Suspense, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Showcase, ShowcaseRun } from '../types'
import { ControlPanel } from './ControlPanel'
import { PlaybackBar, usePlayback } from './Playback'

const WorldScene = lazy(() => import('./WorldScene').then((m) => ({ default: m.WorldScene })))

/** The page still works where the browser cannot draw in 3D. */
class SceneGuard extends Component<{ children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError = () => ({ failed: true })
  render() {
    return this.state.failed
      ? <p className="h-full grid place-items-center p-8 text-center text-muted">This browser cannot show the 3D view. The result of each drive is written below.</p>
      : this.props.children
  }
}

const RUNS = [
  { id: 'driver', label: 'Driver alone' },
  { id: 'assisted', label: 'Same driver with the copilot' },
] as const

const ending = (run: ShowcaseRun) => run.outcome === 'arrived'
  ? `Arrived after ${run.summary.duration_s.toFixed(0)} s without touching anything`
  : run.contact ? `Hit the ${run.contact.object} after ${run.contact.t.toFixed(1)} s` : `Did not arrive (${run.outcome})`

const Player: React.FC<{ data: Showcase }> = ({ data }) => {
  const [id, setId] = useState<(typeof RUNS)[number]['id']>('driver')
  const run = data.runs[id]
  const { restart, ...playback } = usePlayback(run.frames.length)
  const frame = run.frames[playback.index]
  const reading = run.readings.findLast((r) => r.t <= frame.t) ?? null

  useEffect(() => {
    if (!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) restart()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <div className="rounded-3xl bg-white border border-ink/10 shadow-soft-lg p-3 sm:p-4 space-y-4">
      <div className="h-[300px] sm:h-[400px]">
        <SceneGuard>
          <Suspense fallback={<p className="h-full grid place-items-center text-muted text-sm">Loading the 3D view…</p>}>
            <WorldScene world={data.world} spec={run.spec} frames={run.frames} frame={frame} reading={reading} />
          </Suspense>
        </SceneGuard>
      </div>
      <PlaybackBar playback={{ ...playback, restart }} frame={frame} />
      <div role="group" aria-label="Choose a drive to replay" className="grid sm:grid-cols-2 gap-2">
        {RUNS.map((r) => {
          const good = data.runs[r.id].outcome === 'arrived'
          return (
            <button
              key={r.id} aria-pressed={id === r.id}
              onClick={() => {
                setId(r.id)
                restart()
              }}
              className={`text-left rounded-2xl border-2 p-3 transition-colors ${id === r.id ? 'border-primary bg-page' : 'border-ink/10 hover:border-ink/30'}`}
            >
              <span className="block text-sm font-bold">{r.label}</span>
              <span className={`block text-sm ${good ? 'text-success' : 'text-danger'}`}>{ending(data.runs[r.id])}</span>
            </button>
          )
        })}
      </div>
      {id === 'assisted' && <ControlPanel frame={frame} mode="assisted" />}
      <p className="text-xs text-muted">
        One recorded simulation of an invented flat, chosen as an example. The driver's hand pulls {data.drift_deg.toFixed(0)}° to
        one side in both drives. Orange dots are what the chair's LiDAR sees.
      </p>
    </div>
  )
}

export const Replay: React.FC = () => {
  const [data, setData] = useState<Showcase | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    api.getShowcase().then(setData, () => setFailed(true))
  }, [])
  if (data) return <Player data={data} />
  return (
    <div className="rounded-3xl bg-white border border-ink/10 min-h-[420px] grid place-items-center p-8 text-center text-muted">
      {failed ? <p role="alert">The recorded drive could not be loaded. Is the ChairGuide server running?</p> : <p role="status">Loading a recorded drive…</p>}
    </div>
  )
}
