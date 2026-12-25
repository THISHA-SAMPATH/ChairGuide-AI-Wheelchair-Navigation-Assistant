import React, { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { MonteCarloSummaryResponse } from '../types'
import { CaregiverDashboard } from './CaregiverDashboard'
import { LiveDemo } from './LiveDemo'
import { StandardsSection } from './StandardsSection'
import { StatStrip } from './StatStrip'
import { VoiceSection } from './VoiceSection'

const PARTS = [['demo', 'Doorway simulator'], ['voice', 'Voice settings'], ['ledger', 'Caregiver summary'], ['standards', 'Door-width standards']]
const scrollTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' })

/** The first prototype: a flat doorway simulation with the tools around it. */
export const DoorwayLab: React.FC = () => {
  const [summary, setSummary] = useState<MonteCarloSummaryResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [doorRequest, setDoorRequest] = useState<{ widthM: number } | null>(null)

  useEffect(() => {
    api.getMonteCarloSummary().then(setSummary, (err) => setError(err instanceof Error ? err.message : 'no answer'))
  }, [])

  return (
    <>
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-10 page-in">
        <h1 className="text-3xl sm:text-4xl font-extrabold">Doorway lab</h1>
        <p className="mt-3 max-w-3xl text-muted">
          The first ChairGuide prototype: one doorway, a simple 2D motion model and an earlier controller. The 3D pages replaced it for
          driving, but its tools still work.
        </p>
        <div role="group" aria-label="Jump to" className="mt-5 flex flex-wrap gap-2">
          {PARTS.map(([id, label]) => (
            <button key={id} onClick={() => scrollTo(id)} className="min-h-[44px] px-4 rounded-xl border border-ink/20 text-sm font-semibold hover:border-ink/50">
              {label}
            </button>
          ))}
        </div>
      </div>
      <LiveDemo doorRequest={doorRequest} />
      <StatStrip summary={summary} loading={!summary && !error} error={error} />
      <VoiceSection />
      <CaregiverDashboard />
      <StandardsSection
        onApplyDoorWidth={(widthM) => {
          setDoorRequest({ widthM })
          scrollTo('demo')
        }}
      />
    </>
  )
}
