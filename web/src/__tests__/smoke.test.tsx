import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import '@testing-library/jest-dom/vitest'
import App from '../App'
import fixtures from './fixtures.json'

// Real backend responses, exported by scripts/export_web_fixtures.py
const responses: Record<string, unknown> = fixtures
const summary = fixtures['/api/monte-carlo/summary']
const sim = fixtures['/api/simulate/closed-loop']
const pct = (v: number) => `${(v * 100).toFixed(1)}%`

// Mock ThreeScene Canvas because WebGL Canvas is not implemented in JSDOM
vi.mock('../components/ThreeScene', () => ({
  ThreeScene: () => <div data-testid="mock-three-scene">3D Scene Canvas</div>,
}))

vi.mock('../components/PhysicsScene', () => ({
  PhysicsScene: ({ frame }: { frame: { t: number } | null }) => <div>physics frame {frame ? 'loaded' : 'empty'}</div>,
}))

vi.mock('../components/WorldScene', () => ({
  WorldScene: ({ world, frame }: { world: { id: string }; frame: { t: number } | null }) => (
    <div>{world.id} {frame ? 'running' : 'waiting'}</div>
  ),
}))

describe('WAYLO Web App Smoke Tests', () => {
  beforeEach(() => {
    HTMLCanvasElement.prototype.getContext = vi.fn(() => null) as never // JSDOM has no canvas
    Element.prototype.scrollIntoView = vi.fn()
    vi.stubGlobal('fetch', vi.fn((url: string) =>
      url in responses
        ? Promise.resolve({ ok: true, json: () => Promise.resolve(responses[url]) })
        : Promise.reject(new Error(`No fixture for ${url}`))
    ))
  })

  it('1. Page loads and renders the Hero headline with marker highlight', async () => {
    render(<App />)

    // Headline check
    const headline = await screen.findByRole('heading', { level: 1 })
    expect(headline).toBeInTheDocument()
    expect(headline.textContent).toContain('Your world. Your way.')

    // Primary and secondary CTAs
    expect(screen.getByText('Try the doorway demo')).toBeInTheDocument()
    expect(screen.getByText('See the evidence')).toBeInTheDocument()

    // Floating badges
    expect(screen.getByText('0 Images')).toBeInTheDocument()
    expect(screen.getByText('Runs locally')).toBeInTheDocument()
  })

  it('2. Stat cards dynamically render empirical Monte Carlo figures', async () => {
    render(<App />)

    expect((await screen.findAllByText(pct(summary.overall.waylo.collision_rate))).length).toBeGreaterThan(0)
    expect(screen.getAllByText(pct(summary.by_door_width['0.81'].waylo.pass_rate)).length).toBeGreaterThan(0)
    const clearance = summary.overall.waylo.min_door_clearance_passed_only.mean * 100
    expect(screen.getByText(clearance.toFixed(1))).toBeInTheDocument()
  })

  it('3. Voice compilation displays Fallback (offline) badge when model is offline', async () => {
    render(<App />)

    const voiceInput = await screen.findByLabelText('Voice command text input')
    fireEvent.change(voiceInput, { target: { value: 'Slow down through narrow doors' } })

    const compileBtn = screen.getByRole('button', { name: /send voice command/i })
    fireEvent.click(compileBtn)

    // Offline fallback badge
    expect(await screen.findByText('Fallback (offline)')).toBeInTheDocument()
    // Safety layer approved badge
    expect(await screen.findByText('Values bounded locally')).toBeInTheDocument()
    // Result parameter chip
    expect(await screen.findByText(/Speed cap: 0.40 m\/s/i)).toBeInTheDocument()
    expect(await screen.findByText(/Extra margin: \+25 cm/i)).toBeInTheDocument()
  })

  it('4. Simulation controls trigger closed-loop API and display telemetry', async () => {
    render(<App />)

    // Wait for initial mount simulation to complete so button says "Run Simulation"
    const runBtn = await screen.findByRole('button', { name: /run simulation/i }, { timeout: 3000 })
    fireEvent.click(runBtn)

    expect(await screen.findByText('SAFE PASS')).toBeInTheDocument()
    const clearance = `+${(sim.waylo.summary.min_door_clearance_m * 100).toFixed(1)} cm`
    expect((await screen.findAllByText(clearance)).length).toBeGreaterThan(0)
    expect(await screen.findByText('COLLISION')).toBeInTheDocument()
  })

  it('5. Switches to Evidence page and displays N=1000 Monte Carlo and failure cases', async () => {
    render(<App />)

    const evidenceNavBtn = await screen.findByRole('button', { name: /evidence \(n=1000\)/i })
    fireEvent.click(evidenceNavBtn)

    expect(await screen.findByText('Scientific')).toBeInTheDocument()
    expect(screen.getByText(/Doorway Passage & Collision Table/)).toBeInTheDocument()
    expect(screen.getByText('WAYLO Failure Cases')).toBeInTheDocument()
    expect(screen.getByText(/Preliminary Synthetic Depth-Image Benchmark/i)).toBeInTheDocument()

    // Every value the page reads must exist in the API response
    expect(document.body.textContent).not.toMatch(/NaN|undefined/)
    const worst = fixtures['/api/depth-benchmark/results'].overall_max_abs_width_error_m * 100
    expect(screen.getByText(`${worst.toFixed(1)} cm`)).toBeInTheDocument()
  })

  it('6. Caregiver section shows the real summary and the audit log opens without crashing', async () => {
    render(<App />)
    expect(await screen.findByText(fixtures['/api/v1/narrate-incident'].narrative)).toBeInTheDocument()

    fireEvent.click(screen.getByText('View Nebius Audit Log'))
    expect(await screen.findByText('narrate_incident')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/NaN|undefined/)
  })

  it('7. Choosing a standard runs the simulator at that door width', async () => {
    render(<App />)
    fireEvent.click(await screen.findByText('Test this standard in 3D simulator'))

    const width = fixtures['/api/accessibility/search'].min_doorway_width_m
    await waitFor(() => {
      const calls = vi.mocked(fetch).mock.calls.filter(([url]) => url === '/api/simulate/closed-loop')
      expect(JSON.parse(String(calls[calls.length - 1][1]?.body)).door_width_m).toBeCloseTo(width)
    })
  })

  it('8. Shows no invented numbers when the backend is down', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))))
    render(<App />)
    expect(await screen.findByText(/No summary available/)).toBeInTheDocument()
    expect(document.getElementById('ledger')?.textContent).not.toMatch(/85%|1,420/)
  })

  it('9. 3D physics page runs a manoeuvre and compares it with hand calculations', async () => {
    render(<App />)
    fireEvent.click(screen.getByText('3D Simulator'))
    fireEvent.click(screen.getByText('Physics check'))
    expect(screen.getByText('physics frame empty')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Chair'), { target: { value: 'wide' } })
    fireEvent.click(screen.getByRole('button', { name: 'Run in 3D' }))

    expect(await screen.findByText('Turning radius')).toBeInTheDocument()
    expect(screen.getByText('physics frame loaded')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/NaN|undefined/)
    const call = vi.mocked(fetch).mock.calls.find(([url]) => url === '/api/physics/maneuver')
    expect(JSON.parse(String(call?.[1]?.body)).chair).toBe('wide')
  })

  it('10. 3D physics page explains when the engine is not installed', async () => {
    render(<App />)
    fireEvent.click(screen.getByText('3D Simulator'))
    fireEvent.click(screen.getByText('Physics check'))
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({
      ok: false, status: 503, text: () => Promise.resolve('Run: pip install -r requirements-sim.txt'),
    })))
    fireEvent.click(screen.getByRole('button', { name: 'Run in 3D' }))
    expect((await screen.findByRole('alert')).textContent).toContain('requirements-sim.txt')
  })

  it('11. A 3D world can be chosen, driven and varied', async () => {
    render(<App />)
    fireEvent.click(screen.getByText('3D Simulator'))
    expect(await screen.findByText('apartment waiting')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('World'), { target: { value: 'cafe_table' } })
    fireEvent.click(screen.getByRole('button', { name: 'Drive this world' }))
    expect((await screen.findByRole('status')).textContent).toContain('without touching anything')
    expect(screen.getByText('cafe_table running')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Try a new variation' }))
    await waitFor(() => {
      const bodies = vi.mocked(fetch).mock.calls
        .filter(([url]) => url === '/api/worlds/run')
        .map(([, init]) => JSON.parse(String(init?.body)))
      expect(bodies.map((b) => [b.world_id, b.seed])).toEqual([['cafe_table', 42], ['cafe_table', 43]])
    })
    expect(document.body.textContent).not.toMatch(/NaN|undefined/)
  })

  it('12. The sensor panel shows true and measured door widths and any fault', async () => {
    const run = structuredClone(fixtures['/api/worlds/run'])
    run.sensors.readings[0].problems.lidar = ['frozen'] as never[]
    vi.stubGlobal('fetch', vi.fn((url: string) =>
      Promise.resolve({ ok: true, json: () => Promise.resolve(url === '/api/worlds/run' ? run : responses[url]) })))
    render(<App />)
    fireEvent.click(screen.getByText('3D Simulator'))
    await screen.findByText('apartment waiting')
    fireEvent.change(screen.getByLabelText(/Sensor fault/), { target: { value: 'lidar_frozen' } })
    fireEvent.click(screen.getByRole('button', { name: 'Drive this world' }))
    fireEvent.change(await screen.findByLabelText('Playback position'), { target: { value: '2' } })

    expect(await screen.findByText('Problem: frozen')).toBeInTheDocument()
    const door = run.sensors.doors[0]
    expect(screen.getByText(door.name)).toBeInTheDocument()
    expect(screen.getAllByText(`${(door.true_width * 100).toFixed(1)} cm`).length).toBeGreaterThan(0)
    const call = vi.mocked(fetch).mock.calls.find(([url]) => url === '/api/worlds/run')
    expect(JSON.parse(String(call?.[1]?.body)).sensor_fault).toBe('lidar_frozen')
  })
})
