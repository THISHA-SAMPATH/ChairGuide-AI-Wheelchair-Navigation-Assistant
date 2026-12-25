import type {
  ClosedLoopResponse,
  SimulationConditionResult,
  SimulationSummary,
  TrajectoryPoint,
  VoiceCommandResponse,
  IncidentNarrationResponse,
  NebiusAuditResponse,
  LedgerMetricsResponse,
  AccessibilityStandardResponse,
  MonteCarloSummaryResponse,
  SensitivitySweepResponse,
  DepthBenchmarkResponse,
  PhysicsRequest,
  PhysicsResponse,
  World,
  WorldRunRequest,
  WorldRunResponse,
  ChairMeasures,
  Home,
  HomeReport,
  Results,
  Showcase,
} from '../types'

const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

async function handleResponse<T>(res: Response, fallbackDesc: string): Promise<T> {
  if (!res.ok) {
    const errorText = await res.text().catch(() => res.statusText)
    let detail: unknown
    try {
      detail = JSON.parse(errorText).detail
    } catch {
      // not JSON
    }
    if (res.status < 500 && typeof detail === 'string') throw new Error(detail) // already a plain sentence
    throw new Error(`${fallbackDesc} failed (${res.status}): ${errorText}`)
  }
  return res.json() as Promise<T>
}

function parseSimulationCondition(raw: any): SimulationConditionResult {
  if (!raw) {
    return {
      trajectory: [],
      summary: { collision: false, peak_alpha: 0, duration_s: 0 },
    }
  }

  // If already array of points
  if (Array.isArray(raw.trajectory) && raw.trajectory.length > 0) {
    const rawSum = raw.summary || {}
    return {
      trajectory: raw.trajectory,
      summary: {
        status: rawSum.status || (rawSum.task_outcome === 'success' ? 'PASSED' : rawSum.task_outcome || (rawSum.passed_door ? 'PASSED' : rawSum.collision ? 'COLLISION' : 'RUNNING')),
        passed: Boolean(rawSum.task_success ?? rawSum.passed_door ?? !rawSum.collision),
        passed_door: Boolean(rawSum.passed_door),
        task_success: rawSum.task_success,
        task_outcome: rawSum.task_outcome,
        aeb_triggered: rawSum.aeb_triggered,
        collision: Boolean(rawSum.collision),
        min_clearance_m: rawSum.min_door_clearance_m ?? rawSum.min_clearance_m ?? undefined,
        min_door_clearance_m: rawSum.min_door_clearance_m,
        peak_alpha: rawSum.peak_alpha ?? 0,
        duration_s: rawSum.duration_s ?? 0,
        scrape_count: rawSum.scrape_count ?? 0,
        reason: rawSum.reason,
      },
    }
  }

  // Columnar format (t: number[], x: number[], y: number[]...)
  const tArr: number[] = raw.t || []
  const xArr: number[] = raw.x || []
  const yArr: number[] = raw.y || []
  const phiArr: number[] = raw.phi_deg || raw.phi || []
  const vArr: number[] = raw.v || []
  const alphaArr: number[] = raw.alpha || []
  const riskArr: number[] = raw.risk || []
  const clearLArr: number[] = raw.clear_left || raw.clear_l || []
  const clearRArr: number[] = raw.clear_right || raw.clear_r || []
  const frontRangeArr: number[] = raw.front_range || []
  const aebArr: any[] = raw.aeb || []

  const n = tArr.length
  const trajectory: TrajectoryPoint[] = []

  for (let i = 0; i < n; i++) {
    trajectory.push({
      t: tArr[i] ?? 0,
      x: xArr[i] ?? 0,
      y: yArr[i] ?? 0,
      phi: phiArr[i] ?? 0,
      v: vArr[i] ?? 0.8,
      alpha: alphaArr[i] ?? 0,
      risk: riskArr[i] ?? 0,
      clear_left: clearLArr[i] ?? 0.5,
      clear_right: clearRArr[i] ?? 0.5,
      front_range: frontRangeArr[i] ?? 4.0,
      aeb: Boolean(aebArr[i]),
    })
  }

  const rawSum = raw.summary || {}
  const summary: SimulationSummary = {
    status: rawSum.status || (rawSum.task_outcome === 'success' ? 'PASSED' : rawSum.task_outcome || (rawSum.passed_door ? 'PASSED' : rawSum.collision ? 'COLLISION' : 'RUNNING')),
    passed: Boolean(rawSum.task_success ?? rawSum.passed_door ?? !rawSum.collision),
    passed_door: Boolean(rawSum.passed_door),
    task_success: rawSum.task_success,
    task_outcome: rawSum.task_outcome,
    aeb_triggered: rawSum.aeb_triggered,
    collision: Boolean(rawSum.collision),
    min_clearance_m: rawSum.min_door_clearance_m ?? rawSum.min_clearance_m ?? undefined,
    min_door_clearance_m: rawSum.min_door_clearance_m,
    peak_alpha: rawSum.peak_alpha ?? 0,
    duration_s: rawSum.duration_s ?? (tArr[n - 1] || 0),
    scrape_count: rawSum.scrape_count ?? 0,
    reason: rawSum.reason,
  }

  return { trajectory, summary }
}

/** Address of the live driving connection, on the same server as the API. */
export const liveUrl = () =>
  new URL(`${API_BASE}/api/live`, window.location.href).href.replace(/^http/, 'ws')

export const api = {
  async getMonteCarloSummary(): Promise<MonteCarloSummaryResponse> {
    const res = await fetch(`${API_BASE}/api/monte-carlo/summary`)
    return handleResponse<MonteCarloSummaryResponse>(res, 'Fetch Monte Carlo summary')
  },

  async getResults(): Promise<Results> {
    return handleResponse<Results>(await fetch(`${API_BASE}/api/results`), 'Loading the results')
  },

  async getShowcase(): Promise<Showcase> {
    return handleResponse<Showcase>(await fetch(`${API_BASE}/api/showcase`), 'Loading the recorded drive')
  },

  async getSensitivitySweep(): Promise<SensitivitySweepResponse> {
    const res = await fetch(`${API_BASE}/api/monte-carlo/sensitivity`)
    return handleResponse<SensitivitySweepResponse>(res, 'Fetch sensitivity sweep')
  },

  async getDepthBenchmark(): Promise<DepthBenchmarkResponse> {
    const res = await fetch(`${API_BASE}/api/depth-benchmark/results`)
    return handleResponse<DepthBenchmarkResponse>(res, 'Fetch depth benchmark')
  },

  async simulateClosedLoop(params: {
    drift_deg: number
    door_width_m: number
    scenario_id?: 'doorway_centering' | 'corridor_navigation' | 'table_docking' | 'dynamic_obstacle'
    tremor_deg: number
    duration_s?: number
    reaction_delay_s?: number
    visual_gain?: number
    fatigue_rate?: number
  }): Promise<ClosedLoopResponse> {
    const res = await fetch(`${API_BASE}/api/simulate/closed-loop`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        duration_s: 9.0,
        reaction_delay_s: 0.35,
        visual_gain: 1.2,
        fatigue_rate: 0.05,
        ...params,
      }),
    })
    const raw = await handleResponse<any>(res, 'Simulate closed-loop')
    return {
      params: raw.params || params,
      unassisted: parseSimulationCondition(raw.unassisted),
      corrective: parseSimulationCondition(raw.corrective || raw.unassisted),
      waylo: parseSimulationCondition(raw.waylo),
    }
  },

  async runPhysicsManeuver(params: PhysicsRequest): Promise<PhysicsResponse> {
    const res = await fetch(`${API_BASE}/api/physics/maneuver`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    })
    return handleResponse<PhysicsResponse>(res, 'Physics simulation')
  },

  async getWorlds(): Promise<World[]> {
    const res = await fetch(`${API_BASE}/api/worlds`)
    return (await handleResponse<{ worlds: World[] }>(res, 'Loading worlds')).worlds
  },

  async runWorld(params: WorldRunRequest): Promise<WorldRunResponse> {
    const res = await fetch(`${API_BASE}/api/worlds/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    })
    return handleResponse<WorldRunResponse>(res, 'World simulation')
  },

  async getSampleHome(): Promise<Home> {
    return handleResponse<Home>(await fetch(`${API_BASE}/api/home/sample`), 'Loading the example')
  },

  async checkHome(params: { home: Home; chair: ChairMeasures; region: string; suggest: boolean }): Promise<HomeReport> {
    const res = await fetch(`${API_BASE}/api/home/check`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    })
    return handleResponse<HomeReport>(res, 'Home check')
  },

  async sendVoiceCommand(utterance: string): Promise<VoiceCommandResponse> {
    const res = await fetch(`${API_BASE}/api/v1/voice-command`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ command: utterance, utterance }),
    })
    return handleResponse<VoiceCommandResponse>(res, 'Voice command')
  },

  async narrateIncident(payload: {
    event_type?: string
    peak_risk?: number
    speed_mps?: number
    min_clearance_m?: number
    alpha?: number
  }): Promise<IncidentNarrationResponse> {
    const event = {
      event_type: 'doorway_entry_assist',
      peak_risk: 0.85,
      speed_mps: 0.9,
      min_clearance_m: 0.06,
      alpha: 0.68,
      ...payload,
    }
    const res = await fetch(`${API_BASE}/api/v1/narrate-incident`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ event, ...event }),
    })
    return handleResponse<IncidentNarrationResponse>(res, 'Narrate incident')
  },

  async getLedgerMetrics(): Promise<LedgerMetricsResponse> {
    const res = await fetch(`${API_BASE}/api/v1/ledger/metrics`)
    return handleResponse<LedgerMetricsResponse>(res, 'Fetch ledger metrics')
  },

  async getNebiusAudit(): Promise<NebiusAuditResponse> {
    const res = await fetch(`${API_BASE}/api/nebius/audit`)
    return handleResponse<NebiusAuditResponse>(res, 'Fetch Nebius audit')
  },

  async getAccessibilityStandard(region: string): Promise<AccessibilityStandardResponse> {
    const res = await fetch(`${API_BASE}/api/accessibility/search`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ region }),
    })
    return handleResponse<AccessibilityStandardResponse>(res, 'Accessibility standard search')
  },
}
