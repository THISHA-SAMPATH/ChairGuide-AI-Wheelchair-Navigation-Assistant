import React, { useEffect, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { api } from '../api/client'
import { link, type Page } from '../hooks/useRoute'
import type { Results } from '../types'
import { Replay } from './Replay'

const TASKS: { page: Page; title: string; text: string; action: string }[] = [
  { page: 'watch', title: 'Watch it drive', action: 'Choose a world',
    text: 'Send the chair through a flat, an office corridor, a ramp, a café or a lift. Break a sensor halfway and see what it does.' },
  { page: 'drive', title: 'Drive it yourself', action: 'Take the joystick',
    text: 'Use a keyboard, a gamepad or on-screen buttons. Let go and the chair stops. Take over from the copilot whenever you like.' },
  { page: 'check', title: 'Check a home', action: 'Draw a floor plan',
    text: 'Draw the rooms with real measurements. See which places a wheelchair can reach, which door is the problem and what to change.' },
]

const STEPS = [
  ['You steer', 'The chair moves only while you push the joystick, and never faster than you ask.'],
  ['It looks', 'A LiDAR and a depth camera, both simulated, show the chair the walls, furniture and people ahead.'],
  ['It corrects the path', 'It takes more of the steering when you drift towards something. The screen shows how much it is doing, and you can take over.'],
  ['A separate check decides', 'Fixed rules test every command, 50 times a second in simulated time, and slow or stop the chair if it could not stop in time.'],
]

const MORE: { page: Page; title: string; text: string }[] = [
  { page: 'doorway', title: 'Doorway lab', text: 'The first 2D prototype, with voice settings, caregiver summary and door-width standards.' },
  { page: 'physics', title: 'Physics check', text: 'Compare the 3D chair with hand calculations, on dry floors, ramps and ice.' },
]

const Numbers: React.FC = () => {
  const [results, setResults] = useState<Results | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    api.getResults().then(setResults, () => setFailed(true))
  }, [])
  if (failed) return <p role="alert" className="text-white/80">The saved results could not be loaded.</p>
  if (!results) return <p role="status" className="text-white/80">Loading the saved results…</p>
  const { driver, assisted } = results.driving.modes
  const alone = driver.overall_without_glass
  const helped = assisted.overall_without_glass
  const surprise = assisted.unaware_people
  return (
    <>
      <dl className="grid sm:grid-cols-2 gap-8">
        {[['Driver alone', alone], ['With the copilot', helped]].map(([label, group]) => {
          const g = group as typeof alone
          return (
            <div key={label as string}>
              <dt className="text-white/80">{label as string}</dt>
              <dd>
                <span className="block text-6xl font-extrabold tracking-tight text-highlight">{Math.round((100 * g.hit.count) / g.runs)}%</span>
                <span className="text-white/80">hit something ({g.hit.count} of {g.runs} drives)</span>
              </dd>
            </div>
          )
        })}
      </dl>
      <p className="mt-8 max-w-2xl text-white/80">
        It is not solved. When people walked on without looking, the copilot still hit someone in {surprise.hit.count} of{' '}
        {surprise.runs} drives, mostly from the side, where the chair has no sensors. It cannot see glass either, and those drives are
        left out of the numbers above.
      </p>
    </>
  )
}

export const StartPage: React.FC = () => (
  <>
    <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-10 pb-20 lg:pt-16 grid lg:grid-cols-12 gap-10 lg:gap-12 items-center">
      <div className="lg:col-span-5 space-y-7 page-in">
        <h1 className="text-5xl sm:text-6xl font-extrabold tracking-tight leading-[1.05]">
          You steer.<br /> It <span className="marker-highlight">helps</span>.
        </h1>
        <p className="text-lg text-muted max-w-xl">
          ChairGuide is a driving copilot for power wheelchairs, built and tested in simulation. It lines up with doorways, keeps
          clear of furniture and stops for people it can see. You can take over at any time.
        </p>
        <div className="flex flex-wrap gap-3">
          <a href={link('drive')} className="inline-flex items-center gap-2 min-h-[52px] px-6 rounded-2xl bg-primary text-white font-semibold hover:bg-[#1f473a] transition-colors group">
            Drive it yourself <ArrowRight aria-hidden="true" className="w-5 h-5 text-highlight transition-transform group-hover:translate-x-1" />
          </a>
          <a href={link('results')} className="inline-flex items-center min-h-[52px] px-6 rounded-2xl bg-white border border-ink/15 font-semibold hover:border-ink/40 transition-colors">
            See the results
          </a>
        </div>
      </div>
      <div className="lg:col-span-7 min-w-0"><Replay /></div>
    </section>

    <section aria-labelledby="try" className="bg-white border-y border-ink/10">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
        <h2 id="try" className="text-3xl font-bold tracking-tight">Three things to try</h2>
        <ul className="mt-8 divide-y divide-ink/10 border-y border-ink/10">
          {TASKS.map((task) => (
            <li key={task.page}>
              <a href={link(task.page)} className="group grid md:grid-cols-12 gap-x-6 gap-y-2 items-center py-6 rounded-lg">
                <span className="md:col-span-3 text-xl font-bold">{task.title}</span>
                <span className="md:col-span-6 text-base text-muted">{task.text}</span>
                <span className="md:col-span-3 md:justify-self-end inline-flex items-center gap-2 text-base font-semibold text-primary">
                  {task.action} <ArrowRight aria-hidden="true" className="w-5 h-5 transition-transform group-hover:translate-x-1" />
                </span>
              </a>
            </li>
          ))}
        </ul>
      </div>
    </section>

    <section aria-labelledby="how" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
      <h2 id="how" className="text-3xl font-bold tracking-tight">Who is in charge?</h2>
      <ol className="mt-8 grid sm:grid-cols-2 lg:grid-cols-4 gap-8">
        {STEPS.map(([title, text]) => (
          <li key={title} className="border-t-2 border-primary pt-4">
            <h3 className="font-bold">{title}</h3>
            <p className="mt-2 text-base text-muted">{text}</p>
          </li>
        ))}
      </ol>
      <p className="mt-8 text-base text-muted max-w-3xl">
        The driving happens on this computer. Cloud AI can turn a spoken request into settings, such as “slow down”, but it never
        moves the chair.
      </p>
    </section>

    <section aria-labelledby="numbers" className="bg-primary text-white">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
        <h2 id="numbers" className="text-3xl font-bold tracking-tight mb-8">Does it help?</h2>
        <Numbers />
        <a href={link('results')} className="mt-8 inline-flex items-center gap-2 min-h-[44px] font-semibold text-highlight underline underline-offset-4">
          All results, including the failures
        </a>
      </div>
    </section>

    <section aria-labelledby="more" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16 grid lg:grid-cols-2 gap-12">
      <div>
        <h2 id="more" className="text-2xl font-bold tracking-tight">More tools</h2>
        <ul className="mt-6 space-y-5">
          {MORE.map((m) => (
            <li key={m.page}>
              <a href={link(m.page)} className="font-semibold underline underline-offset-4 decoration-ink/30 hover:decoration-ink">{m.title}</a>
              <p className="text-base text-muted">{m.text}</p>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h2 className="text-2xl font-bold tracking-tight">What this is not</h2>
        <p className="mt-6 text-base text-muted">
          ChairGuide has never moved a real wheelchair and is not a medical device. The rooms, people and driver are invented, and no
          wheelchair user has tested it yet. Results in simulation do not show that a real chair would be safe.
        </p>
      </div>
    </section>
  </>
)
