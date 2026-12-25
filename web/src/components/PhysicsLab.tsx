import React, { useState } from 'react'
import { api } from '../api/client'
import type { ChairSize, PhysicsManeuver, PhysicsRequest, PhysicsResponse } from '../types'
import { PlaybackBar, usePlayback } from './Playback'
import { PhysicsScene } from './PhysicsScene'

const FIELD = 'w-full min-h-[44px] rounded-xl border border-[#14201B]/15 bg-white px-3 text-sm'

export const PhysicsLab: React.FC = () => {
  const [params, setParams] = useState<PhysicsRequest>({
    maneuver: 'turn',
    chair: 'standard',
    speed_mps: 0.8,
    yaw_rate: 0.6,
    slope_deg: 0,
    friction: 0.9,
  })
  const [result, setResult] = useState<PhysicsResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const frames = result?.frames ?? []
  const playback = usePlayback(frames.length)
  const frame = frames[playback.index] ?? null

  const set = (change: Partial<PhysicsRequest>) => setParams((p) => ({ ...p, ...change }))

  const run = async () => {
    setLoading(true)
    setError(null)
    try {
      setResult(await api.runPhysicsManeuver(params))
      playback.restart()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The physics simulation failed')
    } finally {
      setLoading(false)
    }
  }

  const turning = params.maneuver !== 'straight_stop'
  const slider = (label: string, key: 'speed_mps' | 'yaw_rate' | 'slope_deg', min: number, max: number, step: number, unit: string) => (
    <label className="block text-sm font-medium">
      <span className="flex justify-between">
        <span>{label}</span>
        <span className="font-mono">{params[key].toFixed(1)} {unit}</span>
      </span>
      <input
        type="range" min={min} max={max} step={step} value={params[key]}
        onChange={(e) => set({ [key]: Number(e.target.value) })}
        className="w-full accent-[#17352B]"
      />
    </label>
  )

  return (
    <section className="space-y-8">
      <div className="max-w-3xl">
        <h1 className="text-3xl sm:text-4xl font-extrabold">3D chair physics</h1>
        <p className="mt-3 text-[#5B6B63]">
          A wheelchair with weight, motor limits, swivelling casters and tyre grip. Each run is compared with a hand
          calculation. Chair sizes are typical values, and the model has not been checked against a real wheelchair.
        </p>
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        <div className="min-w-0 lg:col-span-2 rounded-3xl bg-white border border-[#14201B]/10 p-4 space-y-4">
          <div className="h-[440px]">
            <PhysicsScene spec={result?.spec ?? null} frames={frames} frame={frame} slopeDeg={result?.settings.slope_deg ?? 0} />
          </div>
          {frame && <PlaybackBar playback={playback} frame={frame} />}
        </div>

        <div className="rounded-3xl bg-white border border-[#14201B]/10 p-6 space-y-5">
          <label className="block text-sm font-medium">
            Chair
            <select className={FIELD} value={params.chair} onChange={(e) => set({ chair: e.target.value as ChairSize })}>
              <option value="compact">Compact indoor (58 cm wide)</option>
              <option value="standard">Standard (65 cm wide)</option>
              <option value="wide">Wide heavy-duty (76 cm wide)</option>
            </select>
          </label>
          <label className="block text-sm font-medium">
            Manoeuvre
            <select className={FIELD} value={params.maneuver} onChange={(e) => set({ maneuver: e.target.value as PhysicsManeuver })}>
              <option value="turn">Drive in a curve</option>
              <option value="straight_stop">Drive straight, then brake</option>
              <option value="spin">Turn on the spot</option>
            </select>
          </label>
          <label className="block text-sm font-medium">
            Floor
            <select className={FIELD} value={params.friction} onChange={(e) => set({ friction: Number(e.target.value) })}>
              <option value={0.9}>Dry floor</option>
              <option value={0.3}>Wet, smooth floor</option>
              <option value={0.1}>Ice</option>
            </select>
          </label>
          {params.maneuver !== 'spin' && slider('Speed', 'speed_mps', 0.2, 1.2, 0.1, 'm/s')}
          {turning && slider('Turn rate (right)', 'yaw_rate', 0.2, 1.5, 0.1, 'rad/s')}
          {slider('Ramp (+ uphill)', 'slope_deg', -15, 15, 1, '°')}
          <button
            onClick={run} disabled={loading}
            className="w-full min-h-[48px] rounded-xl bg-[#17352B] text-white font-semibold disabled:opacity-60"
          >
            {loading ? 'Running…' : 'Run in 3D'}
          </button>
          {error && <p role="alert" className="text-sm text-[#C2410C] break-words">{error}</p>}
        </div>
      </div>

      {result && (
        <div className="rounded-3xl bg-white border border-[#14201B]/10 p-6 space-y-4">
          <h2 className="text-xl font-bold">
            {result.spec.label}, {result.spec.total_mass.toFixed(0)} kg with user
          </h2>
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Scrollable table">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-[#14201B]/15 text-[#5B6B63]">
                  <th className="py-2 pr-4">Quantity</th>
                  <th className="py-2 pr-4">Hand calculation</th>
                  <th className="py-2 pr-4">3D physics</th>
                  <th className="py-2">Difference</th>
                </tr>
              </thead>
              <tbody className="font-mono">
                {result.checks.map((c) => (
                  <tr key={c.quantity} className="border-b border-[#14201B]/5">
                    <td className="py-2 pr-4 font-sans">{c.quantity}</td>
                    <td className="py-2 pr-4">{c.expected.toFixed(2)} {c.unit}</td>
                    <td className="py-2 pr-4">{c.measured.toFixed(2)} {c.unit}</td>
                    <td className="py-2">{c.error_pct.toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-sm text-[#5B6B63]">
            {result.summary.tipped
              ? 'The chair tipped over.'
              : `Largest tilt relative to the floor: ${result.summary.max_tilt_deg.toFixed(1)}°. Largest tyre slip: ${result.summary.max_slip_mps.toFixed(2)} m/s.`}{' '}
            The hand calculation assumes good grip and enough motor power, so large differences are expected on slippery
            or steep floors.
          </p>
        </div>
      )}
    </section>
  )
}
