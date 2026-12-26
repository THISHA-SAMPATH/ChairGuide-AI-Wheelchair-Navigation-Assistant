// API & Domain Types for ChairGuide Web Application

export interface TrajectoryPoint {
  t: number
  x: number
  y: number
  phi: number
  v: number
  alpha: number
  risk: number
  clear_left: number
  clear_right: number
  front_range: number
  aeb: boolean
}

export interface SimulationSummary {
  status?: string
  passed?: boolean
  passed_door?: boolean
  task_success?: boolean
  task_outcome?: string
  aeb_triggered?: boolean
  collision: boolean
  min_clearance_m?: number
  min_door_clearance_m?: number
  peak_alpha: number
  duration_s: number
  scrape_count?: number
  reason?: string
}

export interface SimulationConditionResult {
  trajectory: TrajectoryPoint[]
  summary: SimulationSummary
}

export interface ClosedLoopResponse {
  params: {
    drift_deg: number
    door_width_m: number
    tremor_deg: number
    duration_s: number
    reaction_delay_s?: number
    visual_gain?: number
    fatigue_rate?: number
  }
  unassisted: SimulationConditionResult
  corrective: SimulationConditionResult
  waylo: SimulationConditionResult
}

export interface VoiceCommandResponse {
  stop_requested?: boolean
  understood?: boolean // false: the values are only defaults
  speed_cap_mps: number
  clearance_margin_m: number
  door_mode: string
  intent_summary: string
  source: string
  model: string | null
}

export interface IncidentNarrationResponse {
  event_type: string
  narrative: string
  source: string
  model: string | null
}

export interface AuditCall {
  timestamp: number // Unix seconds
  task: string
  model: string | null
  latency_ms: number
  tokens: { prompt_tokens: number; completion_tokens: number; total_tokens: number }
  source: string
  status: string
}

export interface NebiusAuditResponse {
  status: string
  total_calls: number
  calls: AuditCall[]
}

export interface LedgerMetricsResponse {
  independence_ratio: number
  total_operating_time_s: number
  assisted_time_s: number
  corrections_saved: number
  total_events_logged: number
  estimated_repair_cost_avoided_usd: number
  event_counts: {
    assist_engaged: number
    near_miss: number
    scrape: number
    collision: number
    human_rescue: number
  }
}

export interface AccessibilityStandardResponse {
  region: string
  region_name: string
  standard_code: string
  min_doorway_width_m: number
  source: string
  standards_context: string
}

export interface ConditionStats {
  collision_rate: number
  collision_ci_95: [number, number]
  pass_rate: number
  pass_ci_95: [number, number]
  total_runs?: number
  collision_count?: number
  pass_count?: number
  min_door_clearance_passed_only?: {
    mean: number
    std: number
    median?: number
    ci_lower?: number
    ci_upper?: number
    count?: number
  }
  min_clearance_passed_mean?: number
  min_clearance_passed_std?: number
  n?: number
}

export interface MonteCarloSummaryResponse {
  metadata: {
    n_trials: number
    conditions: string[]
    door_widths: number[]
    master_seed?: number
    seed?: number
  }
  overall: {
    uncorrected?: ConditionStats
    unassisted?: ConditionStats
    corrective: ConditionStats
    waylo: ConditionStats
  }
  by_door_width: Record<string, {
    door_width_m?: number
    uncorrected?: ConditionStats
    unassisted?: ConditionStats
    corrective: ConditionStats
    waylo: ConditionStats
  }>
  waylo_failure_cases: {
    count: number
    failure_rate: number
    cases: WayloFailureCase[]
  }
}

export interface WayloFailureCase {
  trial_id: number
  door_width_m: number
  drift_deg: number
  speed_mps: number
  collision: boolean
  min_clearance_m: number | null
  aeb_triggered: boolean
  reason: string
}

export interface SensitivityRow {
  parameter: string
  param_value: string
  condition: string
  collision_rate: string
  pass_rate: string
  min_clearance_passed_mean: string
}

export interface SensitivitySweepResponse {
  status: string
  rows: SensitivityRow[]
}

export interface DepthBenchmarkFrame {
  frame_idx: number
  filename: string
  detected: boolean
  width_m: number
  width_error_m: number | null
}

export interface DepthBenchmarkResponse {
  sensor: string
  total_frames: number
  detected_count: number
  nominal_ground_truth_width_m: number
  overall_mean_abs_width_error_m: number
  overall_max_abs_width_error_m: number
  limitations: string[]
  frames: DepthBenchmarkFrame[]
}

export type PhysicsManeuver = 'straight_stop' | 'turn' | 'spin'
export type ChairSize = 'compact' | 'standard' | 'wide'

export interface PhysicsRequest {
  maneuver: PhysicsManeuver
  chair: ChairSize
  speed_mps: number
  yaw_rate: number
  slope_deg: number
  friction: number
}

export interface PhysicsSpec {
  label: string
  width: number
  length: number
  track: number
  total_mass: number
  wheel_radius: number
  wheel_width: number
  axle_offset: number
  caster_radius: number
  caster_trail: number
  caster_x: number
  caster_y: number
}

export interface PhysicsFrame {
  t: number
  x: number
  y: number
  z: number
  heading_rad: number // clockwise from +y
  pitch_deg: number
  v: number
  slip_mps: number
  caster_left_deg: number
  caster_right_deg: number
}

export interface PhysicsResponse {
  spec: PhysicsSpec
  settings: { speed_mps: number; yaw_rate: number; slope_deg: number; friction: number }
  checks: { quantity: string; unit: string; expected: number; measured: number; error_pct: number }[]
  summary: { duration_s: number; max_tilt_deg: number; tipped: boolean; max_slip_mps: number; stopped: boolean }
  frames: PhysicsFrame[]
}

export type Point = [number, number]

export interface World {
  id: string
  label: string
  description: string
  bounds: [number, number, number, number] // x min, y min, x max, y max
  route: Point[]
  wall_parts: [Point, Point][]
  doors: { name: string; width: number }[]
  boxes: { name: string; center: Point; size: [number, number, number]; base: number; drivable: boolean; glass: boolean }[]
  ramps: { name: string; start: Point; end: Point; width: number; rise: number; slope_deg: number }[]
  people: { name: string }[]
}

export interface WorldRunRequest {
  world_id: string
  chair: ChairSize
  seed: number
  sensor_fault: SensorFault
  mode: DriveMode
  override: boolean
}

export interface LiveSettings {
  speed_cap_mps: number
  clearance_margin_m: number
  door_mode: string
}

export interface LiveState {
  frame: WorldFrame
  goal: Point
  settings: LiveSettings
  stopped: boolean
  touches: number
  last_touch: { object: string; t: number; speed_mps: number } | null
  distance_m: number
  tipped: boolean
  pace?: number // 1 is real time
}

export type DriveMode = 'assisted' | 'driver' | 'hand_tuned' | 'route'

export type SensorFault = 'none' | 'lidar_dead' | 'lidar_dirty' | 'lidar_frozen' | 'camera_dead' | 'camera_noisy' | 'sides_dead'
  | 'lidar_silent' | 'lidar_late' | 'lidar_flicker' | 'odometry_stuck' | 'odometry_drift' | 'joystick_stuck' | 'motor_dead'

export interface SensorReading {
  t: number
  lidar: Point[]
  sides?: Point[] // what the side scanners see; only the copilot uses them
  depth: string // base64, one byte per pixel, bottom row first: 0 no reading, 1-254 distance, 255 nothing in range
  problems: { lidar: string[]; camera: string[]; left?: string[]; right?: string[] }
  plan?: Point[] // the copilot's route
  people?: [number, number, number, number][] // tracked people: x, y and velocity
}

export interface WorldSensors {
  depth_picture: { columns: number; rows: number; max_range: number }
  readings: SensorReading[]
  doors: { name: string; true_width: number; lidar_width: number | null; camera_width: number | null }[]
}

export interface WorldFrame extends PhysicsFrame {
  people: Point[]
  alpha?: number // copilot's share of control, absent on the fixed route
  status?: string
}

export interface WorldRunResponse {
  world_id: string
  chair: ChairSize
  seed: number
  mode: DriveMode
  outcome: 'arrived' | 'contact' | 'tipped' | 'timeout' | 'stopped'
  contact: { object: string; t: number; speed_mps: number } | null
  spec: PhysicsSpec
  summary: { duration_s: number; distance_m: number; route_m: number; max_tilt_deg: number; max_slip_mps: number
    mean_alpha: number; final_status: string | null }
  sensors: WorldSensors
  frames: WorldFrame[]
}

/** A recorded drive for the start page. */
export interface ShowcaseRun {
  mode: DriveMode
  outcome: WorldRunResponse['outcome']
  contact: WorldRunResponse['contact']
  spec: PhysicsSpec
  summary: WorldRunResponse['summary']
  frames: WorldFrame[]
  readings: Pick<SensorReading, 't' | 'lidar' | 'sides' | 'plan' | 'people'>[]
}

export interface Showcase {
  world_id: string
  chair: ChairSize
  seed: number
  drift_deg: number
  world: World
  runs: { driver: ShowcaseRun; assisted: ShowcaseRun }
}

// --- Saved benchmark results ---
export interface Share { count: number; pct: number; ci95: [number, number] }
export interface DriveGroup { runs: number; arrived: Share; stopped: Share; hit: Share; walked_into: Share }
export interface StressGroup extends DriveGroup {
  hit: Share & { what: { 'wall or furniture': number; 'person in view': number; 'person out of view': number } }
  noticed?: { count: number; median_s: number | null }
}
export interface SensorScore { readings: number; door_found_rate: number; width_error_median_cm: number; width_error_p95_cm: number; width_error_max_cm: number }
export type DriveKind = 'overall_without_glass' | 'doorway' | 'people' | 'unaware_people' | 'built_in' | 'glass'

export interface Results {
  driving: { scenarios: number; seed: number; modes: Record<'driver' | 'hand_tuned' | 'assisted_front_only' | 'assisted', Record<DriveKind, DriveGroup>> }
  timing: { control_step: { median: number; p99: number; max: number }; control_budget: number; control_steps_over_budget_pct: number }
  stress: { scenarios: number; seed: number; false_alarm_runs: number; groups: Record<string, StressGroup> }
  stress_front_only: Results['stress'] // the same drives without the side scanners
  intent: {
    rooms: number; seed: number
    drives: Record<'alone' | 'hand_tuned' | 'known' | 'never' | 'rule' | 'learned', Record<string, DriveGroup & { against_driver_pct: number }>>
    guesses: Record<string, Record<string, { accuracy_pct: number; answered_pct: number; accuracy_when_answered_pct: number }>>
    room_by_room: Record<string, { only_the_model_arrived: number; only_the_other_arrived: number; chance_if_equal: number }>
  }
  home: { homes: number; places: number; blocked: number; poses: number; poses_touching: number; broken_promises: number
    missed_by_coarse_grid: number; opened_by_changes: number }
  sensors: { rooms: number; sensors: Record<'lidar' | 'camera', { overall: SensorScore }>; limitations: string[] }
  physics: { engine: string; passed: boolean; tolerance_pct: number; worst_error_pct: number; checks: number; limitations: string[] }
}

// --- Home accessibility checker ---
export interface HomeDoor { name: string; at: number; width: number; step_m: number }
export interface HomeWall { name: string; start: Point; end: Point; doors: HomeDoor[] }
export interface Furniture { name: string; center: Point; size: Point; height: number; movable: boolean }
export interface HomePlace { name: string; at: Point }
export interface Home {
  name: string
  start: Point
  walls: HomeWall[]
  furniture: Furniture[]
  places: HomePlace[]
}

export interface ChairMeasures {
  width: number
  length: number
  drive: 'rear' | 'middle'
  climb_m: number
}

export type HomeChange =
  | { kind: 'widen' | 'ramp'; item: string; from_m: number; to_m: number }
  | { kind: 'remove'; item: string }
  | { kind: 'move'; item: string; to: Point; right_m: number; up_m: number }

export type FitLevel = 'easy' | 'tight' | 'blocked'

export interface HomeReport {
  start_free: boolean
  places: { name: string; result: FitLevel; can_turn_round: boolean; route: [number, number, number][] }[]
  doors: { name: string; width_m: number; step_m: number; result: 'easy' | 'tight' | 'narrow' | 'step'; meets_guidance: boolean }[]
  changes: {
    needed: HomeChange[]
    comfort: HomeChange[]
    never: string[]
    after: { needed: Record<string, FitLevel>; all: Record<string, FitLevel> }
    home_after_needed: Home
    home_after_all: Home
  } | null
  guidance: { region: string; standard: string; door_width_m: number; description: string }
  world: World
  drive_chair: ChairSize
}
