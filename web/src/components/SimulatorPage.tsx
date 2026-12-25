import React, { useState } from 'react'
import { DriveLab } from './DriveLab'
import { HomeLab } from './home/HomeLab'
import { PhysicsLab } from './PhysicsLab'
import { WorldsLab } from './WorldsLab'

const VIEWS = [
  { id: 'worlds', label: 'Worlds' },
  { id: 'drive', label: 'Drive it yourself' },
  { id: 'home', label: 'Check your home' },
  { id: 'physics', label: 'Physics check' },
] as const

export const SimulatorPage: React.FC = () => {
  const [view, setView] = useState<(typeof VIEWS)[number]['id']>('worlds')
  return (
    <div className="py-10 px-4 sm:px-6 lg:px-8 max-w-7xl mx-auto space-y-8">
      <div className="inline-flex flex-wrap print:hidden gap-1 p-1 rounded-2xl bg-[#14201B]/5 border border-[#14201B]/10">
        {VIEWS.map((v) => (
          <button
            key={v.id} onClick={() => setView(v.id)} aria-pressed={view === v.id}
            className={`px-4 min-h-[44px] rounded-xl text-sm font-semibold ${view === v.id ? 'bg-[#17352B] text-white' : 'text-[#5B6B63]'}`}
          >
            {v.label}
          </button>
        ))}
      </div>
      {view === 'worlds' ? <WorldsLab /> : view === 'drive' ? <DriveLab /> : view === 'home' ? <HomeLab /> : <PhysicsLab />}
    </div>
  )
}
