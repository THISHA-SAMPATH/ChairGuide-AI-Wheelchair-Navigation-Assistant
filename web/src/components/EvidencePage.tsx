import React, { useState, useEffect } from 'react'
import {
  ShieldAlert,
  Camera,
  ArrowLeft,
} from 'lucide-react'
import { api } from '../api/client'
import type {
  MonteCarloSummaryResponse,
  SensitivitySweepResponse,
  DepthBenchmarkResponse,
} from '../types'

interface EvidencePageProps {
  onBackToApp: () => void
}

function pct(val: number | undefined): string {
  if (val === undefined || isNaN(val)) return '—'
  return `${(val * 100).toFixed(1)}%`
}

function ciPct(ci: [number, number] | undefined): string {
  if (!ci || ci.length < 2) return ''
  return `[${(ci[0] * 100).toFixed(1)}%, ${(ci[1] * 100).toFixed(1)}%]`
}

export const EvidencePage: React.FC<EvidencePageProps> = ({ onBackToApp }) => {
  const [summary, setSummary] = useState<MonteCarloSummaryResponse | null>(null)
  const [sensitivity, setSensitivity] = useState<SensitivitySweepResponse | null>(null)
  const [depthBench, setDepthBench] = useState<DepthBenchmarkResponse | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const fetchData = async () => {
      setLoading(true)
      setError(null)
      try {
        const [sumRes, sensRes, depthRes] = await Promise.all([
          api.getMonteCarloSummary().catch(() => null),
          api.getSensitivitySweep().catch(() => null),
          api.getDepthBenchmark().catch(() => null),
        ])
        if (sumRes) setSummary(sumRes)
        if (sensRes) setSensitivity(sensRes)
        if (depthRes) setDepthBench(depthRes)
      } catch (err: any) {
        setError(err?.message || 'Failed to fetch evidence telemetry')
      } finally {
        setLoading(false)
      }
    }
    fetchData()
  }, [])

  const failures = summary?.waylo_failure_cases.cases ?? []

  return (
    <div className="py-12 md:py-20 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-16">
      {/* Page Header */}
      <div className="space-y-4">
        <button
          onClick={onBackToApp}
          className="inline-flex items-center gap-2 text-sm font-semibold text-[#17352B] hover:text-[#14201B] transition p-1"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Doorway Copilot App</span>
        </button>

        <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
          <div>
            <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-[#17352B]/5 text-xs font-semibold text-[#17352B] mb-2">
              <span className="w-2 h-2 rounded-full bg-[#F26B3A]"></span>
              <span>Simulation Results & Limitations</span>
            </div>
            <h1 className="text-4xl sm:text-6xl font-bold tracking-tight text-[#14201B]">
              Scientific <span className="marker-highlight">Evidence</span>
            </h1>
            <p className="text-lg text-[#5B6B63] mt-2 max-w-3xl leading-relaxed">
              Every benchmark number below is computed from simulation runs and simulator-rendered depth images. No real wheelchair, sensor or user data.
            </p>
          </div>

          <div className="p-3 rounded-2xl bg-amber-50 border border-amber-200 text-amber-950 text-xs max-w-xs">
            <span className="font-bold block mb-1">Honest Reporting Policy:</span>
            No medical claims, no production-grade claims. All figures derived from simulated trials.
          </div>
        </div>
      </div>

      {loading ? (
        <div className="p-12 text-center text-[#5B6B63] animate-pulse">
          Loading Monte Carlo summary and empirical sensitivity tables...
        </div>
      ) : error ? (
        <div className="p-6 rounded-2xl bg-red-50 text-red-900 border border-red-200">
          {error}
        </div>
      ) : (
        <>
          {/* Section 1: Monte Carlo Breakdown Table by Door Width */}
          <div className="rounded-3xl bg-white border border-[#14201B]/10 p-6 sm:p-10 shadow-soft-lg space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 border-b border-[#14201B]/10 gap-2">
              <div>
                <h2 className="text-2xl font-bold text-[#14201B]">
                  Doorway Passage & Collision Table (N={summary?.metadata.n_trials ?? 1000})
                </h2>
                <p className="text-sm text-[#5B6B63]">
                  Stratified by doorway clear width across 3 control conditions with 95% Wilson Score CIs.
                </p>
              </div>
              <span className="text-xs font-mono bg-[#F4F2EC] px-3 py-1.5 rounded-xl border border-[#14201B]/5 text-[#5B6B63] self-start">
                Random seed: 42 · Passed-only clearance
              </span>
            </div>

            {summary && (
              <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Scrollable results table">
                <table className="w-full text-left text-sm border-collapse min-w-[720px]">
                  <thead>
                    <tr className="border-b border-[#14201B]/15 text-xs font-semibold text-[#5B6B63] uppercase tracking-wider bg-[#F4F2EC]/60">
                      <th className="py-3 px-4">Door Width</th>
                      <th className="py-3 px-4">Unassisted Collision Rate</th>
                      <th className="py-3 px-4">Corrective Collision Rate</th>
                      <th className="py-3 px-4 text-[#1F7A4D]">WAYLO Collision Rate</th>
                      <th className="py-3 px-4 text-[#1F7A4D]">WAYLO Pass Rate (95% CI)</th>
                      <th className="py-3 px-4">WAYLO Mean Clearance</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#14201B]/10 text-xs sm:text-sm">
                    {Object.entries(summary.by_door_width).map(([widthKey, rawRow]: [string, any]) => {
                      const doorWidthM = rawRow.door_width_m ?? parseFloat(widthKey)
                      const unassistedRow = rawRow.uncorrected || rawRow.unassisted
                      const correctiveRow = rawRow.corrective
                      const wayloRow = rawRow.waylo
                      const meanClearance = wayloRow?.min_door_clearance_passed_only?.mean ?? wayloRow?.min_clearance_passed_mean ?? 0

                      return (
                        <tr key={widthKey} className="hover:bg-[#F4F2EC]/40 transition">
                          <td className="py-3.5 px-4 font-mono font-bold text-[#14201B]">
                            {doorWidthM.toFixed(2)} m
                            {doorWidthM <= 0.82 && (
                              <span className="ml-2 px-2 py-0.5 rounded text-[10px] bg-[#E3F26D] text-[#17352B] font-bold">
                                ADA MIN
                              </span>
                            )}
                          </td>
                          <td className="py-3.5 px-4 font-mono text-[#C2410C]">
                            {pct(unassistedRow?.collision_rate)}{' '}
                            <span className="text-[11px] text-[#5B6B63]">
                              {ciPct(unassistedRow?.collision_ci_95)}
                            </span>
                          </td>
                          <td className="py-3.5 px-4 font-mono text-[#5B6B63]">
                            {pct(correctiveRow?.collision_rate)}{' '}
                            <span className="text-[11px] text-[#5B6B63]">
                              {ciPct(correctiveRow?.collision_ci_95)}
                            </span>
                          </td>
                          <td className="py-3.5 px-4 font-mono font-bold text-[#1F7A4D] bg-[#1F7A4D]/5">
                            {pct(wayloRow?.collision_rate)}{' '}
                            <span className="text-[11px]">
                              {ciPct(wayloRow?.collision_ci_95)}
                            </span>
                          </td>
                          <td className="py-3.5 px-4 font-mono font-bold text-[#1F7A4D] bg-[#1F7A4D]/5">
                            {pct(wayloRow?.pass_rate)}{' '}
                            <span className="text-[11px]">
                              {ciPct(wayloRow?.pass_ci_95)}
                            </span>
                          </td>
                          <td className="py-3.5 px-4 font-mono text-[#14201B]">
                            +{(meanClearance * 100).toFixed(1)} cm
                          </td>
                        </tr>
                      )
                    })}
                    {/* Overall Totals */}
                    {(() => {
                      const overallUnassisted = summary.overall.uncorrected || summary.overall.unassisted
                      const overallCorrective = summary.overall.corrective
                      const overallWaylo = summary.overall.waylo
                      const overallClearance = overallWaylo?.min_door_clearance_passed_only?.mean ?? overallWaylo?.min_clearance_passed_mean ?? 0

                      return (
                        <tr className="bg-[#17352B] text-white font-bold">
                          <td className="py-4 px-4 font-mono text-[#E3F26D]">
                            OVERALL (N={summary.metadata.n_trials})
                          </td>
                          <td className="py-4 px-4 font-mono text-red-200">
                            {pct(overallUnassisted?.collision_rate)}{' '}
                            <span className="text-[11px] text-white/70">
                              {ciPct(overallUnassisted?.collision_ci_95)}
                            </span>
                          </td>
                          <td className="py-4 px-4 font-mono text-white/80">
                            {pct(overallCorrective?.collision_rate)}{' '}
                            <span className="text-[11px] text-white/70">
                              {ciPct(overallCorrective?.collision_ci_95)}
                            </span>
                          </td>
                          <td className="py-4 px-4 font-mono text-[#E3F26D]">
                            {pct(overallWaylo?.collision_rate)}{' '}
                            <span className="text-[11px] text-white/70">
                              {ciPct(overallWaylo?.collision_ci_95)}
                            </span>
                          </td>
                          <td className="py-4 px-4 font-mono text-[#E3F26D]">
                            {pct(overallWaylo?.pass_rate)}{' '}
                            <span className="text-[11px] text-white/70">
                              {ciPct(overallWaylo?.pass_ci_95)}
                            </span>
                          </td>
                          <td className="py-4 px-4 font-mono text-white">
                            +{(overallClearance * 100).toFixed(1)} cm
                          </td>
                        </tr>
                      )
                    })()}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Section 2: Physiological Sensitivity Sweep */}
          <div className="rounded-3xl bg-white border border-[#14201B]/10 p-6 sm:p-10 shadow-soft-lg space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 border-b border-[#14201B]/10 gap-2">
              <div>
                <h2 className="text-2xl font-bold text-[#14201B]">
                  Driver-Model Sensitivity Sweep
                </h2>
                <p className="text-sm text-[#5B6B63]">
                  Analysis of driver reaction delays, visual tracking gains, tremor amplitude, and progressive fatigue.
                </p>
              </div>
              <span className="text-xs font-mono bg-[#F4F2EC] px-3 py-1.5 rounded-xl border border-[#14201B]/5 text-[#5B6B63]">
                Source: data/monte_carlo/sensitivity.csv
              </span>
            </div>

            {sensitivity && sensitivity.rows.length > 0 ? (
              <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Scrollable results table">
                <table className="w-full text-left text-sm border-collapse min-w-[650px]">
                  <thead>
                    <tr className="border-b border-[#14201B]/15 text-xs font-semibold text-[#5B6B63] uppercase bg-[#F4F2EC]/60">
                      <th className="py-3 px-4">Parameter Swept</th>
                      <th className="py-3 px-4">Value</th>
                      <th className="py-3 px-4">Condition</th>
                      <th className="py-3 px-4">Collision Rate</th>
                      <th className="py-3 px-4">Pass Rate</th>
                      <th className="py-3 px-4">Min Clearance</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#14201B]/10 text-xs">
                    {sensitivity.rows.map((row, idx) => (
                      <tr key={idx} className="hover:bg-[#F4F2EC]/30">
                        <td className="py-3 px-4 font-semibold text-[#14201B]">{row.parameter}</td>
                        <td className="py-3 px-4 font-mono">{row.param_value}</td>
                        <td className="py-3 px-4">
                          <span
                            className={`px-2 py-0.5 rounded text-[11px] font-bold ${
                              row.condition === 'waylo'
                                ? 'bg-[#1F7A4D]/10 text-[#1F7A4D]'
                                : 'bg-[#5B6B63]/10 text-[#5B6B63]'
                            }`}
                          >
                            {row.condition}
                          </span>
                        </td>
                        <td className="py-3 px-4 font-mono font-semibold">
                          {(parseFloat(row.collision_rate) * 100).toFixed(1)}%
                        </td>
                        <td className="py-3 px-4 font-mono">
                          {(parseFloat(row.pass_rate) * 100).toFixed(1)}%
                        </td>
                        <td className="py-3 px-4 font-mono">
                          {(parseFloat(row.min_clearance_passed_mean) * 100).toFixed(1)} cm
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-sm text-[#5B6B63]">Sensitivity sweep rows pending.</p>
            )}
          </div>

          {/* Section 3: WAYLO failure cases, computed from summary.json */}
          {summary && (
            <div className="rounded-3xl bg-white border border-[#14201B]/10 p-6 sm:p-10 shadow-soft-lg space-y-6">
              <div className="flex items-center gap-3">
                <ShieldAlert className="w-6 h-6 text-[#C2410C]" />
                <div>
                  <h2 className="text-2xl font-bold text-[#14201B]">WAYLO Failure Cases</h2>
                  <p className="text-sm text-[#5B6B63]">
                    {summary.waylo_failure_cases.count} of {summary.metadata.n_trials} assisted doorway trials ended in a
                    collision or did not finish.
                  </p>
                </div>
              </div>

              {failures.length > 0 && (
                <div className="overflow-x-auto max-h-96" tabIndex={0} role="region" aria-label="Scrollable data table">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-[#14201B]/15 text-[#5B6B63] uppercase">
                        <th className="py-2 px-3">Trial</th>
                        <th className="py-2 px-3">Door</th>
                        <th className="py-2 px-3">Drift</th>
                        <th className="py-2 px-3">Speed</th>
                        <th className="py-2 px-3">Braked</th>
                        <th className="py-2 px-3">Outcome</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#14201B]/10 font-mono">
                      {failures.map((f) => (
                        <tr key={f.trial_id}>
                          <td className="py-2 px-3">{f.trial_id}</td>
                          <td className="py-2 px-3">{f.door_width_m.toFixed(2)} m</td>
                          <td className="py-2 px-3">{f.drift_deg.toFixed(1)}°</td>
                          <td className="py-2 px-3">{f.speed_mps.toFixed(2)} m/s</td>
                          <td className="py-2 px-3">{f.aeb_triggered ? 'yes' : 'no'}</td>
                          <td className="py-2 px-3">{f.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <p className="p-4 rounded-2xl bg-[#F4F2EC] text-xs text-[#5B6B63]">
                These trials cover doorways only, and every trial starts centred and facing the door. Off-centre starts and
                moving obstacles are harder and are not part of this table.
              </p>
            </div>
          )}

          {/* Section 4: Preliminary Synthetic Depth Benchmark */}
          <div className="rounded-3xl bg-white border border-[#14201B]/10 p-6 sm:p-10 shadow-soft-lg space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 border-b border-[#14201B]/10 gap-2">
              <div className="flex items-center gap-3">
                <Camera className="w-6 h-6 text-[#17352B]" />
                <div>
                  <h2 className="text-2xl font-bold text-[#14201B]">
                    Preliminary Synthetic Depth-Image Benchmark
                  </h2>
                  <p className="text-sm text-[#5B6B63]">
                    20 indoor frames from the ETHZ FunThor dataset, rendered in the AI2-THOR simulator.
                  </p>
                </div>
              </div>
              <span className="px-3 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-900 border border-amber-300">
                Preliminary (N=20 frames)
              </span>
            </div>

            {depthBench ? (
              <div className="space-y-6">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div className="p-4 rounded-xl bg-[#F4F2EC] border border-[#14201B]/5">
                    <p className="text-xs text-[#5B6B63] uppercase">Aperture Reported</p>
                    <p className="text-3xl font-extrabold text-[#17352B] font-mono mt-1">
                      {depthBench.detected_count} / {depthBench.total_frames}
                    </p>
                    <p className="text-xs text-[#5B6B63] mt-0.5">
                      Not recall: frames have no door labels
                    </p>
                  </div>
                  <div className="p-4 rounded-xl bg-[#F4F2EC] border border-[#14201B]/5">
                    <p className="text-xs text-[#5B6B63] uppercase">Mean Width Error</p>
                    <p className="text-3xl font-extrabold text-[#C2410C] font-mono mt-1">
                      {(depthBench.overall_mean_abs_width_error_m * 100).toFixed(1)} cm
                    </p>
                    <p className="text-xs text-[#5B6B63] mt-0.5">
                      Against an assumed {depthBench.nominal_ground_truth_width_m.toFixed(2)} m door. Not usable for control yet.
                    </p>
                  </div>
                  <div className="p-4 rounded-xl bg-[#F4F2EC] border border-[#14201B]/5">
                    <p className="text-xs text-[#5B6B63] uppercase">Max Width Error</p>
                    <p className="text-3xl font-extrabold text-[#C2410C] font-mono mt-1">
                      {(depthBench.overall_max_abs_width_error_m * 100).toFixed(1)} cm
                    </p>
                    <p className="text-xs text-[#5B6B63] mt-0.5">
                      Worst single frame
                    </p>
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-amber-50/70 border border-amber-200 text-xs text-amber-950 space-y-1">
                  <span className="font-bold block">Known limitations:</span>
                  <ul className="list-disc pl-4 space-y-1">
                    {depthBench.limitations.map((l) => (
                      <li key={l}>{l}</li>
                    ))}
                  </ul>
                </div>
              </div>
            ) : (
              <p className="text-sm text-[#5B6B63]">Depth benchmark data loading...</p>
            )}
          </div>

          {/* Section 5: Physical Limitations & Explicit Disclaimers */}
          <div className="rounded-3xl bg-[#17352B] text-white p-8 sm:p-12 space-y-6">
            <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-[#E3F26D]">
              Physical Limitations & Disclaimers
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-8 text-xs sm:text-sm text-white/80 leading-relaxed">
              <div className="space-y-3">
                <p className="font-semibold text-white">Kinematic & Speed Limits:</p>
                <p>
                  WAYLO is an assistive copilot designed for low-speed navigation (&le; 1.2 m/s). It cannot prevent collisions if the chair approaches an obstructed opening at excessive velocity without sufficient stopping distance, or if the door opening is physically narrower than the chair footprint (0.65 m).
                </p>
                <p className="font-semibold text-white">Sensor Horizon & Noise:</p>
                <p>
                  Our simulation models LiDAR range noise (sigma = 2 cm), 2% beam dropout, a 100 ms sensor delay and small odometry errors. If more than half the rays are lost, the chair stops. Highly reflective glass doors or transparent acoustic barriers must be supplemented with ultrasonic or tactile bumper sensors.
                </p>
              </div>

              <div className="space-y-3">
                <p className="font-semibold text-white">Driver Authority & Disengagement:</p>
                <p>
                  Assistance is blended with the driver input, and can reach full authority near a door or during emergency braking. Braking triggers when an obstacle in the chair path is inside the modelled stopping distance. A manual override is not implemented yet.
                </p>
                <p className="font-semibold text-white">Regulatory Notice:</p>
                <p>
                  WAYLO is an experimental hackathon research demonstration and open-source project. It is not an FDA-cleared medical device and is not certified for unsupervised use on public thoroughfares.
                </p>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
