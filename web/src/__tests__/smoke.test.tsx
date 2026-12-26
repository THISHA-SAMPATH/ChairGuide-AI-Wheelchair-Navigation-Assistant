import { describe, it, expect, vi, beforeEach } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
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

describe('ChairGuide Web App Smoke Tests', () => {
  beforeEach(() => {
    HTMLCanvasElement.prototype.getContext = vi.fn(() => null) as never // JSDOM has no canvas
    Element.prototype.scrollIntoView = vi.fn()
    window.history.replaceState(null, '', '/')
    vi.stubGlobal('fetch', vi.fn((url: string) =>
      url in responses
        ? Promise.resolve({ ok: true, json: () => Promise.resolve(responses[url]) })
        : Promise.reject(new Error(`No fixture for ${url}`))
    ))
  })

  const go = (path: string) => {
    window.location.hash = `#/${path}`
    return render(<App />)
  }

  it('1. The start page replays both recorded drives and shows the measured numbers', async () => {
    render(<App />)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('You steer. It helps.')
    expect(await screen.findByText('apartment running')).toBeInTheDocument()
    expect(screen.getByText('Hit the living room wall after 5.3 s')).toBeInTheDocument()

    const { driver, assisted } = fixtures['/api/results'].driving.modes
    for (const mode of [driver, assisted])
      expect(await screen.findByText(`${mode.overall_without_glass.hit.pct.toFixed(0)}%`)).toBeInTheDocument()

    const last = fixtures['/api/showcase'].runs.assisted.frames.length - 1
    fireEvent.click(screen.getByRole('button', { name: /with the copilot/ }))
    const bar = screen.getByLabelText('Playback position')
    expect(bar).toHaveAttribute('max', String(last))
    fireEvent.change(bar, { target: { value: String(last) } })
    expect(screen.getByText('Now: arrived')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/NaN|undefined/)
  })

  it('1b. The menu changes the address, the page and its title, and Back works', async () => {
    render(<App />)
    const menu = screen.getByRole('navigation', { name: 'Main' })
    expect(within(menu).getAllByRole('link').map((a) => a.textContent)).toEqual(['Start', 'Watch', 'Drive', 'Check a home', 'Results'])
    fireEvent.click(within(menu).getByText('Results'))
    expect(await screen.findByRole('heading', { level: 1, name: 'Results' })).toBeInTheDocument()
    expect(window.location.hash).toBe('#/results')
    expect(document.title).toBe('Results | ChairGuide')
    expect(within(menu).getByText('Results')).toHaveAttribute('aria-current', 'page')
    act(() => window.history.back())
    expect(await screen.findByRole('heading', { level: 1, name: /You steer/ })).toBeInTheDocument()
  })

  it('1c. An unknown address opens the start page', () => {
    go('nothing-here')
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('You steer')
  })

  it('2. Stat cards dynamically render empirical Monte Carlo figures', async () => {
    go('doorway-lab')

    expect((await screen.findAllByText(pct(summary.overall.waylo.collision_rate))).length).toBeGreaterThan(0)
    expect(screen.getAllByText(pct(summary.by_door_width['0.81'].waylo.pass_rate)).length).toBeGreaterThan(0)
    const clearance = summary.overall.waylo.min_door_clearance_passed_only.mean * 100
    expect(screen.getByText(clearance.toFixed(1))).toBeInTheDocument()
  })

  it('3. Voice compilation displays Fallback (offline) badge when model is offline', async () => {
    go('doorway-lab')

    const voiceInput = await screen.findByLabelText('Voice command text input')
    fireEvent.change(voiceInput, { target: { value: 'Slow down through narrow doors' } })

    const compileBtn = screen.getByRole('button', { name: /compile/i })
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
    go('doorway-lab')

    // Wait for initial mount simulation to complete so button says "Run Simulation"
    const runBtn = await screen.findByRole('button', { name: /run simulation/i }, { timeout: 3000 })
    fireEvent.click(runBtn)

    expect(await screen.findByText('SAFE PASS')).toBeInTheDocument()
    const clearance = `+${(sim.waylo.summary.min_door_clearance_m * 100).toFixed(1)} cm`
    expect((await screen.findAllByText(clearance)).length).toBeGreaterThan(0)
    expect(await screen.findByText('COLLISION')).toBeInTheDocument()
  })

  it('5. The results page shows the saved benchmarks, including the failures', async () => {
    go('results')
    const { driving, stress, home } = fixtures['/api/results']
    expect(await screen.findByText('Does the copilot help?')).toBeInTheDocument()
    const table = screen.getByRole('region', { name: 'Drives that hit something, by scenario' })
    const row = within(table).getByRole('row', { name: /People who never stop/ })
    expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toEqual(
      [driving.modes.driver, driving.modes.hand_tuned, driving.modes.assisted_front_only, driving.modes.assisted]
        .map((m) => `${Math.round((100 * m.unaware_people.hit.count) / m.unaware_people.runs)}%`))
    expect(within(table).getByRole('row', { name: /Glass/ })).toHaveTextContent(`${driving.modes.assisted.glass.hit.pct.toFixed(0)}%`)

    const guessing = fixtures['/api/results'].intent.drives.learned.unseen
    const ways = screen.getByRole('region', { name: 'Driving without a chosen destination' })
    expect(within(ways).getByRole('row', { name: /trained model/ })).toHaveTextContent(`${guessing.hit.count} of ${guessing.runs}`)

    const dead = stress.groups.motor_dead
    const faults = screen.getByRole('region', { name: 'Faults noticed', hidden: true })
    expect(within(faults).getByRole('row', { name: /One motor dead/, hidden: true })).toHaveTextContent(`${dead.noticed.count} of ${dead.runs}`)
    expect(screen.getByText(`${home.opened_by_changes} of ${home.blocked}`)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /1,000 doorway trials/ }))
    expect(await screen.findByText('ChairGuide Failure Cases')).toBeInTheDocument()
    expect(screen.getByText(/Doorway Passage & Collision Table/)).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/NaN|undefined/) // every value the page reads must exist in the API response
    const worst = fixtures['/api/depth-benchmark/results'].overall_max_abs_width_error_m * 100
    expect(screen.getByText(`${worst.toFixed(1)} cm`)).toBeInTheDocument()
  })

  it('6. Caregiver section shows the real summary and the audit log opens without crashing', async () => {
    go('doorway-lab')
    expect(await screen.findByText(fixtures['/api/v1/narrate-incident'].narrative)).toBeInTheDocument()

    fireEvent.click(screen.getByText('View Nebius Audit Log'))
    expect(await screen.findByText('narrate_incident')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/NaN|undefined/)
  })

  it('7. Choosing a standard runs the simulator at that door width', async () => {
    go('doorway-lab')
    fireEvent.click(await screen.findByText('Test this standard in 3D simulator'))

    const width = fixtures['/api/accessibility/search'].min_doorway_width_m
    await waitFor(() => {
      const calls = vi.mocked(fetch).mock.calls.filter(([url]) => url === '/api/simulate/closed-loop')
      expect(JSON.parse(String(calls[calls.length - 1][1]?.body)).door_width_m).toBeCloseTo(width)
    })
  })

  it('8. Shows no invented numbers when the backend is down', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))))
    go('doorway-lab')
    expect(await screen.findByText(/No summary available/)).toBeInTheDocument()
    expect(document.getElementById('ledger')?.textContent).not.toMatch(/85%|1,420/)
  })

  it('8b. The start and results pages say so when the backend is down', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))))
    const { unmount } = render(<App />)
    expect(await screen.findByText(/recorded drive could not be loaded/)).toBeInTheDocument()
    expect(await screen.findByText(/saved results could not be loaded/)).toBeInTheDocument()
    unmount()
    go('results')
    expect(await screen.findByText(/results could not be loaded: offline/)).toBeInTheDocument()
  })

  it('9. 3D physics page runs a manoeuvre and compares it with hand calculations', async () => {
    go('physics')
    await screen.findByText('physics frame empty')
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
    go('physics')
    await screen.findByText('physics frame empty')
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({
      ok: false, status: 503, text: () => Promise.resolve('Run: pip install -r requirements-sim.txt'),
    })))
    fireEvent.click(screen.getByRole('button', { name: 'Run in 3D' }))
    expect((await screen.findByRole('alert')).textContent).toContain('requirements-sim.txt')
  })

  it('11. A 3D world can be chosen, driven and varied', async () => {
    go('watch')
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
    go('watch')
    await screen.findByText('apartment waiting')
    fireEvent.change(screen.getByLabelText(/^Fault/), { target: { value: 'lidar_frozen' } })
    fireEvent.click(screen.getByRole('button', { name: 'Drive this world' }))
    fireEvent.change(await screen.findByLabelText('Playback position'), { target: { value: '2' } })

    expect(await screen.findByText('Problem: frozen')).toBeInTheDocument()
    const door = run.sensors.doors[0]
    expect(screen.getByText(door.name)).toBeInTheDocument()
    expect(screen.getAllByText(`${(door.true_width * 100).toFixed(1)} cm`).length).toBeGreaterThan(0)
    const call = vi.mocked(fetch).mock.calls.find(([url]) => url === '/api/worlds/run')
    expect(JSON.parse(String(call?.[1]?.body)).sensor_fault).toBe('lidar_frozen')
  })

  it('13. The driving mode, manual override and copilot share are shown and sent', async () => {
    go('watch')
    await screen.findByText('apartment waiting')
    fireEvent.click(screen.getByLabelText(/Driver takes over/))
    fireEvent.click(screen.getByRole('button', { name: 'Drive this world' }))

    const run = fixtures['/api/worlds/run']
    const at = run.frames.findIndex((f) => 'status' in f && f.status === 'helping')
    expect(at).toBeGreaterThan(0)
    fireEvent.change(await screen.findByLabelText('Playback position'), { target: { value: String(at) } })
    expect(screen.getByText('Now: helping')).toBeInTheDocument()
    const share = Math.round((run.frames[at] as { alpha: number }).alpha * 100)
    expect(screen.getByRole('meter', { name: 'Copilot share of control' })).toHaveAttribute('aria-valuenow', String(share))

    fireEvent.change(screen.getByLabelText('Who drives'), { target: { value: 'driver' } })
    expect(screen.queryByLabelText(/Driver takes over/)).not.toBeInTheDocument()
    const call = vi.mocked(fetch).mock.calls.find(([url]) => url === '/api/worlds/run')
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({ mode: 'assisted', override: true })
  })

  describe('Drive it yourself', () => {
    class FakeSocket {
      static OPEN = 1
      static last: FakeSocket
      readyState = 1
      sent: any[] = []
      onopen?: () => void
      onmessage?: (e: { data: string }) => void
      onclose?: () => void
      url: string
      constructor(url: string) {
        this.url = url
        FakeSocket.last = this
      }
      send(data: string) { this.sent.push(JSON.parse(data)) }
      close() { this.onclose?.() }
      say(message: object) { act(() => this.onmessage?.({ data: JSON.stringify(message) })) }
    }
    const run = fixtures['/api/worlds/run']
    const state = {
      frame: { ...run.frames[0], alpha: 0, status: 'ready' }, goal: [1, 1], stopped: false, touches: 0, last_touch: null,
      settings: { speed_cap_mps: 0.6, clearance_margin_m: 0.15, door_mode: 'standard' }, distance_m: 0, tipped: false,
    }
    const begin = async () => {
      vi.stubGlobal('WebSocket', FakeSocket)
      go('drive')
      await screen.findByText('apartment waiting')
      fireEvent.click(screen.getByRole('button', { name: 'Start driving' }))
      const socket = FakeSocket.last
      act(() => socket.onopen?.())
      socket.say({ spec: run.spec, reading: null, ...state })
      return socket
    }
    const joystick = async (socket: FakeSocket) => {
      const before = socket.sent.length
      await waitFor(() => expect(socket.sent.slice(before).some((m) => m.joystick)).toBe(true))
      return socket.sent.findLast((m) => m.joystick).joystick
    }

    it('14. Keys and buttons drive only while held, and losing focus lets go', async () => {
      const socket = await begin()
      expect(socket.url).toMatch(/^ws:.*\/api\/live$/)
      expect(socket.sent[0]).toMatchObject({ world_id: 'apartment', assist: true })
      expect(await joystick(socket)).toEqual({ forward: 0, turn: 0, override: false })
      fireEvent.keyDown(window, { code: 'ArrowUp' })
      fireEvent.keyDown(window, { code: 'KeyD' })
      expect(await joystick(socket)).toMatchObject({ forward: 1, turn: 1 })
      fireEvent.keyUp(window, { code: 'KeyD' })
      expect(await joystick(socket)).toMatchObject({ forward: 1, turn: 0 })
      fireEvent.blur(window)
      expect(await joystick(socket)).toMatchObject({ forward: 0, turn: 0 })

      const left = screen.getByRole('button', { name: 'Turn left' })
      fireEvent.pointerDown(left)
      expect(await joystick(socket)).toMatchObject({ turn: -1 })
      fireEvent.pointerUp(left)
      expect(await joystick(socket)).toMatchObject({ turn: 0 })

      // Typing a request must not drive the chair
      fireEvent.keyDown(screen.getByLabelText('Request'), { code: 'KeyW' })
      expect(await joystick(socket)).toMatchObject({ forward: 0 })
    })

    it('20. With press-once buttons nobody has to hold anything, and Stop releases them', async () => {
      const socket = await begin()
      fireEvent.click(screen.getByLabelText(/can't hold buttons/))
      const forward = screen.getByRole('button', { name: 'Forward' })
      fireEvent.click(forward)
      expect(forward).toHaveAttribute('aria-pressed', 'true')
      expect(await joystick(socket)).toMatchObject({ forward: 1 })
      fireEvent.click(screen.getByRole('button', { name: 'Back up' })) // the opposite replaces it
      expect(await joystick(socket)).toMatchObject({ forward: -1 })
      fireEvent.click(screen.getAllByRole('button', { name: 'Stop' })[0])
      expect(socket.sent.some((m) => m.stop)).toBe(true)
      expect(await joystick(socket)).toMatchObject({ forward: 0 })
      fireEvent.click(forward)
      fireEvent.blur(window)
      expect(await joystick(socket)).toMatchObject({ forward: 0 })
      expect(forward).toHaveAttribute('aria-pressed', 'false')
    })

    it('21. The destination can be moved without a mouse', async () => {
      const socket = await begin()
      fireEvent.click(screen.getByRole('button', { name: 'Choose a destination' }))
      fireEvent.click(screen.getByRole('button', { name: 'Destination right' }))
      const goal = socket.sent.findLast((m) => m.goal).goal
      expect(goal).toHaveLength(2)
      expect(goal.every(Number.isFinite)).toBe(true)
    })

    it('15. Voice changes settings, stops the chair, and ignores what it did not understand', async () => {
      const socket = await begin()
      const reply = (body: object) => vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve(body) })))
      const settings = { speed_cap_mps: 0.4, clearance_margin_m: 0.25, door_mode: 'cautious' }

      reply({ ...settings, stop_requested: false, understood: true })
      fireEvent.click(screen.getByRole('button', { name: 'Slow down' }))
      await screen.findByText(/now uses these settings/)
      expect(socket.sent.find((m) => m.settings).settings).toEqual(settings)

      reply({ ...settings, speed_cap_mps: 0.7, stop_requested: false, understood: false })
      fireEvent.change(screen.getByLabelText('Request'), { target: { value: 'banana' } })
      fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
      await screen.findByText(/Nothing was changed/)
      expect(socket.sent.filter((m) => m.settings)).toHaveLength(1)

      reply({ ...settings, stop_requested: true })
      fireEvent.click(screen.getAllByRole('button', { name: 'Stop' }).at(-1)!)
      await waitFor(() => expect(socket.sent.some((m) => m.stop === true)).toBe(true))
      socket.say({ ...state, stopped: true })
      fireEvent.click(screen.getByRole('button', { name: 'Resume' }))
      expect(socket.sent.some((m) => m.stop === false)).toBe(true)
    })

    it('16. A lost connection is explained', async () => {
      const socket = await begin()
      act(() => socket.onclose?.())
      expect((await screen.findByRole('alert')).textContent).toMatch(/Lost the connection/)
      expect(screen.getByRole('button', { name: 'Start driving' })).toBeInTheDocument()
    })
  })

  describe('Check your home', () => {
    const sample = fixtures['/api/home/sample']
    const checked = fixtures['/api/home/check']
    const bodies = () => vi.mocked(fetch).mock.calls.filter(([url]) => url === '/api/home/check').map(([, init]) => JSON.parse(String(init?.body)))
    const open = async () => {
      localStorage.clear()
      go('check-a-home')
      await screen.findByRole('heading', { name: 'Doors' })
    }

    it('17. Shows the report, puts changes into the plan and can undo them', async () => {
      const quick = { ...checked, changes: null }
      vi.stubGlobal('fetch', vi.fn((url: string, init?: RequestInit) => Promise.resolve({
        ok: true,
        json: () => Promise.resolve(url === '/api/home/sample' ? sample : JSON.parse(String(init?.body)).suggest ? checked : quick),
      })))
      await open()
      expect(screen.getAllByText(/Cannot be reached/)).toHaveLength(checked.places.filter((p) => p.result === 'blocked').length)
      fireEvent.click(screen.getByRole('button', { name: 'Find changes that help' }))
      expect(await screen.findByText('Widen bathroom door from 65 cm to 95 cm')).toBeInTheDocument()
      expect(screen.getByText(/Move wardrobe .* left on the plan/)).toBeInTheDocument()

      fireEvent.click(screen.getByRole('button', { name: 'Put these changes in the plan' }))
      await waitFor(() => expect(bodies().at(-1).home).toEqual(checked.changes!.home_after_all))
      fireEvent.click(screen.getByRole('button', { name: 'Undo' }))
      await waitFor(() => expect(bodies().at(-1).home).toEqual(sample))
      expect(document.body.textContent).not.toMatch(/NaN|undefined/)
    })

    it('18. Measurements can be typed without a mouse, and a bad plan is explained', async () => {
      await open()
      const edit = screen.getByLabelText('Edit') as HTMLSelectElement
      fireEvent.change(edit, { target: { value: [...edit.options].find((o) => o.text === 'bathroom door')!.value } })
      const width = screen.getByLabelText('Clear width with the door open (cm)')
      expect(width).toHaveValue('65')
      fireEvent.change(width, { target: { value: '82,5' } })
      await waitFor(() => expect(bodies().at(-1).home.walls[4].doors[0].width).toBe(0.825))
      fireEvent.change(width, { target: { value: 'abc' } })
      fireEvent.blur(width)
      expect(width).toHaveValue('82.5')

      vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({
        ok: false, status: 422, text: () => Promise.resolve(JSON.stringify({ detail: "Problem in the plan: two things are called 'bed'" })),
      })))
      fireEvent.click(screen.getByRole('button', { name: 'Add a place' }))
      expect((await screen.findByRole('alert')).textContent).toBe("Problem in the plan: two things are called 'bed'")
      expect(screen.queryByRole('heading', { name: 'Doors' })).not.toBeInTheDocument()
    })

    it('19. A place in the plan can be driven to in 3D', async () => {
      const sent: any[] = []
      class Socket {
        onopen?: () => void
        constructor() { setTimeout(() => this.onopen?.()) }
        send(data: string) { sent.push(JSON.parse(data)) }
        close() {}
      }
      vi.stubGlobal('WebSocket', Socket)
      await open()
      fireEvent.click(screen.getAllByRole('button', { name: 'Drive there in 3D' })[1])
      fireEvent.click(await screen.findByRole('button', { name: 'Start driving' }))
      await waitFor(() => expect(sent[0]).toMatchObject({ place: sample.places[1].name, home: { name: sample.name }, chair: 'wide' }))
      fireEvent.click(screen.getByRole('button', { name: '← Back to the plan' }))
      expect(await screen.findByRole('heading', { name: 'Check your home' })).toBeInTheDocument()
    })
  })
})
