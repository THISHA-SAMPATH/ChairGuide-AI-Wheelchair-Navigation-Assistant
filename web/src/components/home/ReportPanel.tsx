import React from 'react'
import type { FitLevel, Home, HomeReport } from '../../types'
import { describeChange } from './plan'

const LEVEL: Record<FitLevel, { mark: string; text: string; colour: string }> = {
  easy: { mark: '✓', text: 'Easy to reach, driving forwards', colour: 'text-[#1F7A4D]' },
  tight: { mark: '!', text: 'Reachable, but tight or only by backing up', colour: 'text-[#8A5A12]' },
  blocked: { mark: '✕', text: 'Cannot be reached', colour: 'text-[#C2410C]' },
}
const DOOR = { easy: 'Easy', tight: 'Tight', narrow: 'Too narrow', step: 'Step too high' }
const BUTTON = 'min-h-[44px] px-4 rounded-xl text-sm font-semibold print:hidden disabled:opacity-60'

interface ReportPanelProps {
  report: HomeReport
  shownPlace: string | null
  searching: boolean
  onShow: (place: string | null) => void
  onSuggest: () => void
  onApply: (home: Home) => void
  onDrive: (place: string) => void
}

export const ReportPanel: React.FC<ReportPanelProps> = ({ report, shownPlace, searching, onShow, onSuggest, onApply, onDrive }) => {
  const { changes, guidance } = report
  const problems = report.places.filter((p) => p.result !== 'easy').length
  return (
    <div className="space-y-8">
      {!report.start_free && (
        <p role="alert" className="font-bold text-[#C2410C]">The chair does not fit at the starting point. Move the blue dot to open floor.</p>
      )}
      <div>
        <h2 className="text-xl font-bold mb-3">Places</h2>
        <ul className="divide-y divide-[#14201B]/10">
          {report.places.map((p) => (
            <li key={p.name} className="py-3 flex flex-wrap items-center gap-3">
              <div className="flex-1 min-w-[12rem]">
                <p className="font-semibold">{p.name}</p>
                <p className={`text-sm ${LEVEL[p.result].colour}`}>
                  <b aria-hidden>{LEVEL[p.result].mark}</b> {LEVEL[p.result].text}
                  {p.result !== 'blocked' && (p.can_turn_round ? ', with room to turn round' : '. No room to turn round, so the chair must back out')}
                </p>
              </div>
              {p.result !== 'blocked' && (
                <button
                  onClick={() => onShow(shownPlace === p.name ? null : p.name)} aria-pressed={shownPlace === p.name}
                  className={`${BUTTON} border border-[#14201B]/20`}
                >
                  {shownPlace === p.name ? 'Hide route' : 'Show route'}
                </button>
              )}
              <button onClick={() => onDrive(p.name)} className={`${BUTTON} border border-[#14201B]/20`}>Drive there in 3D</button>
            </li>
          ))}
        </ul>
      </div>

      {report.doors.length > 0 && (
        <div>
          <h2 className="text-xl font-bold mb-3">Doors</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-[#5B6B63]">
                  <th className="py-2 pr-4 font-medium">Door</th><th className="py-2 pr-4 font-medium">Clear width</th>
                  <th className="py-2 pr-4 font-medium">Step</th><th className="py-2 pr-4 font-medium">This chair</th>
                  <th className="py-2 font-medium">{guidance.region === 'GLOBAL' ? 'ISO' : guidance.region} guidance ({(guidance.door_width_m * 100).toFixed(0)} cm)</th>
                </tr>
              </thead>
              <tbody>
                {report.doors.map((d) => (
                  <tr key={d.name} className="border-t border-[#14201B]/10">
                    <td className="py-2 pr-4 font-medium">{d.name}</td>
                    <td className="py-2 pr-4 font-mono">{(d.width_m * 100).toFixed(0)} cm</td>
                    <td className="py-2 pr-4 font-mono">{d.step_m ? `${Math.round(d.step_m * 1000) / 10} cm` : 'none'}</td>
                    <td className={`py-2 pr-4 font-semibold ${LEVEL[d.result === 'narrow' || d.result === 'step' ? 'blocked' : d.result].colour}`}>{DOOR[d.result]}</td>
                    <td className="py-2">{d.meets_guidance ? 'Meets it' : 'Narrower'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {report.start_free && (
        <div className="space-y-4">
          <h2 className="text-xl font-bold">What could change</h2>
          {!changes && (problems === 0 ? <p>Nothing needed. Every place is easy to reach.</p> : (
            <button onClick={onSuggest} disabled={searching} className={`${BUTTON} bg-[#17352B] text-white`}>
              {searching ? 'Trying changes… up to 20 s' : 'Find changes that help'}
            </button>
          ))}
          {changes && (
            <>
              {changes.needed.length > 0 && (
                <div>
                  <h3 className="font-semibold">Needed to reach more places</h3>
                  <ul className="list-disc pl-5 text-sm space-y-1 mt-2">{changes.needed.map((c) => <li key={c.item + c.kind}>{describeChange(c)}</li>)}</ul>
                </div>
              )}
              {changes.comfort.length > 0 && (
                <div>
                  <h3 className="font-semibold">For more room</h3>
                  <ul className="list-disc pl-5 text-sm space-y-1 mt-2">{changes.comfort.map((c) => <li key={c.item + c.kind}>{describeChange(c)}</li>)}</ul>
                </div>
              )}
              {changes.never.length > 0 && (
                <p className="text-sm text-[#C2410C]">
                  No change this checker can try opens up: {changes.never.join(', ')}. That may need a different layout or a smaller chair.
                </p>
              )}
              {changes.needed.length + changes.comfort.length === 0 && changes.never.length === 0 && (
                <p className="text-sm">Every place can be reached. No single door, step or furniture change makes the tight ones easier.</p>
              )}
              {changes.needed.length + changes.comfort.length > 0 && (
                <>
                  <p className="text-sm">
                    Checked again with everything above done:{' '}
                    {Object.entries(changes.after.all).map(([name, level]) => `${name} – ${LEVEL[level].text.toLowerCase()}`).join('; ')}.
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {changes.needed.length > 0 && changes.comfort.length > 0 && (
                      <button onClick={() => onApply(changes.home_after_needed)} className={`${BUTTON} border border-[#14201B]/20`}>Put only the needed changes in the plan</button>
                    )}
                    <button onClick={() => onApply(changes.home_after_all)} className={`${BUTTON} bg-[#17352B] text-white`}>Put these changes in the plan</button>
                  </div>
                </>
              )}
            </>
          )}
        </div>
      )}

      <p className="text-xs text-[#5B6B63]">
        This is geometry on the measurements you typed, not a professional assessment. It does not know about door swings, knee
        room under tables, transfers, or which walls hold up the building. Speak to an occupational therapist, and to a builder
        before changing a wall. Guidance shown: {guidance.standard}. It is mostly written for public buildings.
      </p>
    </div>
  )
}
