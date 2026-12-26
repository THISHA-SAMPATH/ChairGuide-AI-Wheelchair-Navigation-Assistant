import React, { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { DriveGroup, DriveKind, Results } from '../types'
import { EvidencePage } from './EvidencePage'

const ENDINGS = [
  { key: 'arrived', label: 'Arrived', colour: '#1F7A4D', ink: 'text-white' },
  { key: 'stopped', label: 'Stopped before the end', colour: '#E0A100', ink: 'text-ink' },
  { key: 'hit', label: 'Hit something', colour: '#C2410C', ink: 'text-white' },
  { key: 'walked_into', label: 'A person walked into the still chair', colour: '#6485D6', ink: 'text-ink' },
] as const

const MODES = [
  { id: 'driver', label: 'Driver alone' },
  { id: 'hand_tuned', label: 'Earlier controller' },
  { id: 'assisted_front_only', label: 'Copilot, front sensors only' },
  { id: 'assisted', label: 'Copilot with side sensors' },
] as const

const KINDS: { id: DriveKind; label: string }[] = [
  { id: 'doorway', label: 'Doorways' },
  { id: 'built_in', label: 'Built-in worlds' },
  { id: 'people', label: 'People who stop for the chair' },
  { id: 'unaware_people', label: 'People who never stop' },
  { id: 'glass', label: 'Glass panel in the way' },
]

const GUESSING = [
  { id: 'alone', label: 'Driver alone' },
  { id: 'hand_tuned', label: 'Earlier controller' },
  { id: 'never', label: 'Copilot, never guesses' },
  { id: 'rule', label: 'Copilot, goes where the joystick points' },
  { id: 'learned', label: 'Copilot, trained model' },
  { id: 'known', label: 'Copilot, destination known' },
] as const

const FAULTS: Record<string, string> = {
  lidar_dead: 'LiDAR dead', lidar_dirty: 'LiDAR dirty', lidar_frozen: 'LiDAR frozen', lidar_silent: 'LiDAR silent',
  lidar_late: 'LiDAR late', lidar_flicker: 'LiDAR flickering', camera_dead: 'Depth camera dead', camera_noisy: 'Depth camera noisy', sides_dead: 'Side scanners dead',
  odometry_stuck: 'Wheel sensors stuck', odometry_drift: 'Wheel sensors read wrong', motor_dead: 'One motor dead', joystick_stuck: 'Joystick stuck',
}

/** From the counts: rounding the stored, already rounded percentage again would turn 88.46% into 89%. */
const whole = (count: number, runs: number) => `${Math.round((100 * count) / runs)}%`
const range = ([low, high]: [number, number]) => `${low.toFixed(0)} to ${high.toFixed(0)}%`

const TABLE = 'w-full text-left text-base border-collapse'
const CELL = 'py-3 pr-2 sm:pr-4 align-top'

const Scroll: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <div className="overflow-x-auto" role="region" tabIndex={0} aria-label={label}>{children}</div>
)

/** How the drives ended, one bar per group. The same numbers are in the table below it. */
const EndingChart: React.FC<{ rows: { label: string; group: DriveGroup }[]; name: string }> = ({ rows, name }) => (
  <figure className="space-y-5">
    <ul className="flex flex-wrap gap-x-5 gap-y-2 text-sm" aria-label="Colours">
      {ENDINGS.map((e) => (
        <li key={e.key} className="flex items-center gap-2">
          <span aria-hidden="true" className="w-3 h-3 rounded-sm" style={{ background: e.colour }} /> {e.label}
        </li>
      ))}
    </ul>
    <div aria-hidden="true" className="space-y-4">
      {rows.map(({ label, group }) => (
        <div key={label} className="grid md:grid-cols-[13rem_1fr] gap-x-4 gap-y-1 items-center">
          <span className="text-base font-semibold">{label} <span className="font-normal text-muted">({group.runs})</span></span>
          <div className="flex gap-[2px] h-9">
            {ENDINGS.filter((e) => group[e.key].count > 0).map((e) => (
              <div
                key={e.key} title={`${label}: ${e.label}, ${group[e.key].count} of ${group.runs} (${group[e.key].pct}%)`}
                style={{ background: e.colour, width: `${group[e.key].pct}%` }}
                className={`min-w-[3px] rounded-[4px] grid place-items-center text-sm font-bold overflow-hidden hover:brightness-110 ${e.ink}`}
              >
                {group[e.key].pct >= 8 ? whole(group[e.key].count, group.runs) : ''}
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
    <details>
      <summary className="cursor-pointer min-h-[44px] flex items-center font-semibold text-base underline underline-offset-4 decoration-ink/30">Show as a table</summary>
      <Scroll label={name}>
        <table className={`${TABLE} min-w-[640px]`}>
          <caption className="sr-only">{name}</caption>
          <thead>
            <tr className="border-b border-ink/20">
              <th scope="col" className={CELL}>Drives</th>
              {ENDINGS.map((e) => <th scope="col" key={e.key} className={CELL}>{e.label}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ label, group }) => (
              <tr key={label} className="border-b border-ink/10">
                <th scope="row" className={CELL}>{label} ({group.runs})</th>
                {ENDINGS.map((e) => (
                  <td key={e.key} className={CELL}>
                    {group[e.key].pct}%<span className="block text-sm text-muted">95% range {range(group[e.key].ci95)}</span>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </Scroll>
    </details>
  </figure>
)

const Part: React.FC<{ title: string; source: string; command: string; children: React.ReactNode }> = ({ title, source, command, children }) => (
  <section className="rounded-3xl bg-white border border-ink/10 p-5 sm:p-10 space-y-6">
    <h2 className="text-2xl font-bold tracking-tight">{title}</h2>
    {children}
    <p className="pt-4 border-t border-ink/10 text-sm text-muted break-words">
      Saved in <code className="font-mono">{source}</code>. Repeat it with <code className="font-mono">{command}</code>.
    </p>
  </section>
)

const Loaded: React.FC<{ r: Results }> = ({ r }) => {
  const { modes } = r.driving
  const { groups } = r.stress
  const clear = groups['no fault']
  const broken = groups['with a fault']
  const before = r.stress_front_only.groups
  const total = (g: Record<string, DriveGroup>, count: (d: DriveGroup) => number) => count(g['no fault']) + count(g['with a fault'])
  const hits = (g: Record<string, DriveGroup>) => total(g, (d) => d.hit.count)
  const touched = (g: Record<string, DriveGroup>) => total(g, (d) => d.hit.count + d.walked_into.count)
  return (
    <>
      <Part title="Does the copilot help?" source="data/assist_benchmark/results.json" command="python scripts/evaluate_assist.py">
        <p className="text-muted max-w-3xl">
          One simulated driver, whose hand pulls to one side, drove the same {modes.driver.overall_without_glass.runs} scenarios in
          four ways. These scenarios were not used while the copilot was being developed.
        </p>
        <EndingChart name="How the drives ended" rows={MODES.map((m) => ({ label: m.label, group: modes[m.id].overall_without_glass }))} />
        <h3 className="text-lg font-bold pt-2">Where it helps, and where it does not</h3>
        <Scroll label="Drives that hit something, by scenario">
          <table className={TABLE}>
            <caption className="text-left text-muted pb-2">Drives in which the chair hit something</caption>
            <thead>
              <tr className="border-b border-ink/20">
                <th scope="col" className={CELL}>Scenario</th>
                {MODES.map((m) => <th scope="col" key={m.id} className={CELL}>{m.label}</th>)}
              </tr>
            </thead>
            <tbody>
              {KINDS.map((k) => (
                <tr key={k.id} className="border-b border-ink/10">
                  <th scope="row" className={`${CELL} font-medium`}>{k.label} ({modes.driver[k.id].runs})</th>
                  {MODES.map((m) => (
                    <td key={m.id} className={`${CELL} ${m.id === 'assisted' ? 'font-bold' : ''}`}>{whole(modes[m.id][k.id].hit.count, modes[m.id][k.id].runs)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </Scroll>
        <p className="text-muted max-w-3xl">
          Glass is invisible to all sensors, so the copilot does not help there. Those {modes.driver.glass.runs} drives are left out
          of the chart.
        </p>
      </Part>

      <Part title="What happens when something breaks?" source="data/stress_test/results.json" command="python scripts/stress_test.py">
        <p className="text-muted max-w-3xl">
          {r.stress.scenarios} drives with random rooms, homes, chairs, floors and people. In half of them a sensor, motor or joystick
          broke at a random moment.
        </p>
        <EndingChart name="How the stress-test drives ended" rows={[{ label: 'Nothing broken', group: clear }, { label: 'Something broken', group: broken }]} />
        <ul className="list-disc pl-5 space-y-2 text-muted max-w-3xl">
          <li>Walls and furniture were hit {clear.hit.what['wall or furniture']} times with nothing broken, and {broken.hit.what['wall or furniture']} times with a fault.</li>
          <li>With the side scanners the chair hit something in {hits(r.stress.groups)} drives. In the same drives without them it was {hits(before)}.</li>
          <li>Counting people who walked into the still chair too, there was contact in {touched(r.stress.groups)} drives with the scanners and {touched(before)} without. The chair now stops for people coming from any side, but it does not get out of their way.</li>
          <li>The chair raised a false alarm in {r.stress.false_alarm_runs} drives.</li>
        </ul>
        <details>
          <summary className="cursor-pointer min-h-[44px] flex items-center font-semibold text-base underline underline-offset-4 decoration-ink/30">Which faults does the chair notice?</summary>
          <Scroll label="Faults noticed">
            <table className={`${TABLE} min-w-[480px]`}>
              <thead>
                <tr className="border-b border-ink/20">
                  <th scope="col" className={CELL}>Fault</th><th scope="col" className={CELL}>Noticed before any contact</th>
                  <th scope="col" className={CELL}>Typical delay</th><th scope="col" className={CELL}>Hit something</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(FAULTS).filter(([id]) => groups[id]).map(([id, label]) => (
                  <tr key={id} className="border-b border-ink/10">
                    <th scope="row" className={`${CELL} font-medium`}>{label}</th>
                    <td className={CELL}>{groups[id].noticed?.count ?? 0} of {groups[id].runs}</td>
                    <td className={CELL}>{groups[id].noticed?.median_s == null ? 'none' : `${groups[id].noticed.median_s.toFixed(1)} s`}</td>
                    <td className={CELL}>{groups[id].hit.count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroll>
          <p className="mt-3 text-muted">With a broken camera or side scanner the chair drives on more slowly. A stuck joystick looks like a normal command.</p>
        </details>
      </Part>

      <Part title="Can a trained model guess the destination?" source="data/intent_model/results.json" command="python scripts/evaluate_intent.py">
        <p className="text-muted max-w-3xl">
          Not better than a simple rule, so the app does not use it. A small neural network guessed the driver's direction from
          the joystick and the free space around the chair. It was tested in {r.intent.drives.learned.unseen.runs} new rooms with
          kinds of driver that were not in its training.
        </p>
        <Scroll label="Driving without a chosen destination">
          <table className={`${TABLE} min-w-[480px]`}>
            <thead>
              <tr className="border-b border-ink/20">
                <th scope="col" className={CELL}>Way of driving</th><th scope="col" className={CELL}>Arrived</th>
                <th scope="col" className={CELL}>Hit something</th><th scope="col" className={CELL}>Time against the driver</th>
              </tr>
            </thead>
            <tbody>
              {GUESSING.map(({ id, label }) => {
                const g = r.intent.drives[id].unseen
                return (
                  <tr key={id} className="border-b border-ink/10">
                    <th scope="row" className={`${CELL} font-medium`}>{label}</th>
                    <td className={CELL}>{whole(g.arrived.count, g.runs)}</td>
                    <td className={CELL}>{g.hit.count} of {g.runs}</td>
                    <td className={CELL}>{g.against_driver_pct.toFixed(0)}%</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </Scroll>
        <ul className="list-disc pl-5 space-y-2 text-muted max-w-3xl">
          <li>Model against rule, room by room: only the model arrived in {r.intent.room_by_room.rule.only_the_model_arrived}, only the rule in {r.intent.room_by_room.rule.only_the_other_arrived}. That is no reliable difference.</li>
          <li>The model named the right direction {r.intent.guesses.unseen.learned.accuracy_pct.toFixed(0)}% of the time. Always answering "ahead" is right {r.intent.guesses.unseen['always ahead'].accuracy_pct.toFixed(0)}% of the time.</li>
          <li>It is too sure of itself with new drivers: when it did answer, {r.intent.guesses.unseen.learned.accuracy_when_answered_pct.toFixed(0)}% was right, not the intended 92%.</li>
        </ul>
      </Part>

      <Part title="Can the home check be trusted?" source="data/home_check/results.json" command="python scripts/validate_home_check.py">
        <p className="text-muted max-w-3xl">
          The routes it found through {r.home.homes} random homes were replayed in the physics simulation of the same homes. This tests
          the geometry, not whether a person could drive the route.
        </p>
        <dl className="grid sm:grid-cols-2 gap-x-10 gap-y-5">
          {[
            ['Chair positions replayed that touched something', `${r.home.poses_touching} of ${r.home.poses.toLocaleString('en')}`],
            ['Suggested changes that did not do what the report said', `${r.home.broken_promises}`],
            ['Places wrongly called blocked', `${r.home.missed_by_coarse_grid} of ${r.home.places}`],
            ['Blocked places opened by the suggested changes', `${r.home.opened_by_changes} of ${r.home.blocked}`],
          ].map(([label, value]) => (
            <div key={label} className="flex flex-col-reverse border-t border-ink/10 pt-3">
              <dt className="text-base text-muted">{label}</dt><dd className="text-2xl font-bold">{value}</dd>
            </div>
          ))}
        </dl>
      </Part>

      <Part title="Are the simulated parts sound?" source="data/sensor_benchmark/results.json" command="python scripts/validate_sensors.py">
        <Scroll label="Sensor accuracy">
          <table className={`${TABLE} min-w-[480px]`}>
            <caption className="text-left text-muted pb-2">Finding doors and measuring their width in {r.sensors.rooms} random rooms</caption>
            <thead>
              <tr className="border-b border-ink/20">
                {['Sensor', 'Doors found', 'Typical error', '95% of errors under', 'Worst error'].map((h) => <th scope="col" key={h} className={CELL}>{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {([['LiDAR', r.sensors.sensors.lidar], ['Depth camera', r.sensors.sensors.camera]] as const).map(([label, { overall }]) => (
                <tr key={label} className="border-b border-ink/10">
                  <th scope="row" className={`${CELL} font-medium`}>{label}</th>
                  <td className={CELL}>{Math.round(100 * overall.door_found_rate)}%</td>
                  {[overall.width_error_median_cm, overall.width_error_p95_cm, overall.width_error_max_cm].map((v, i) => <td key={i} className={CELL}>{v.toFixed(1)} cm</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </Scroll>
        <ul className="list-disc pl-5 space-y-2 text-muted max-w-3xl">
          <li>
            The 3D physics {r.physics.passed ? 'agrees' : 'does not agree'} with hand calculations in {r.physics.checks} checks: worst
            difference {r.physics.worst_error_pct}%, allowed {r.physics.tolerance_pct}%. It has not been compared with a real wheelchair.
          </li>
          <li>
            A control step typically takes {r.timing.control_step.median} ms, but {r.timing.control_steps_over_budget_pct}% took longer
            than the {r.timing.control_budget} ms allowed. It is not ready for a real chair.
          </li>
        </ul>
      </Part>
    </>
  )
}

export const ResultsPage: React.FC = () => {
  const [results, setResults] = useState<Results | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [older, setOlder] = useState(false)
  useEffect(() => {
    api.getResults().then(setResults, (err) => setError(err instanceof Error ? err.message : 'no answer'))
  }, [])
  return (
    <div className="space-y-8">
      <div className="max-w-3xl">
        <h1 className="text-3xl sm:text-4xl font-extrabold">Results</h1>
        <p className="mt-3 text-muted">
          Everything here comes from simulation, read from the files the test scripts saved. The rooms, people and driver are invented.
          None of it shows that a real chair would be safe, or says anything about real wheelchair users.
        </p>
      </div>
      {error && <p role="alert" className="text-danger">The results could not be loaded: {error}</p>}
      {!results && !error && <p role="status" className="text-muted">Loading the results…</p>}
      {results && <Loaded r={results} />}
      <section className="rounded-3xl bg-white border border-ink/10 p-5 sm:p-10">
        <h2 className="text-2xl font-bold tracking-tight">The first 2D doorway test</h2>
        <button
          aria-expanded={older} onClick={() => setOlder(!older)}
          className="mt-4 min-h-[44px] px-4 rounded-xl border border-ink/20 text-sm font-semibold hover:border-ink/50"
        >
          {older ? 'Hide' : 'Show'} the 1,000 doorway trials
        </button>
        {older && <EvidencePage />}
      </section>
    </div>
  )
}
