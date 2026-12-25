import React, { useState } from 'react'
import type { Home, Point } from '../../types'
import { remove, update, type Pick } from './plan'

const FIELD = 'w-full min-h-[44px] rounded-xl border border-[#14201B]/15 bg-white px-3 text-sm'

/** A number typed in centimetres. It is applied when the text is a valid number, and tidied on leaving the field. */
export const Centimetres: React.FC<{ label: string; metres: number; min?: number; onChange: (metres: number) => void }> = ({
  label, metres, min, onChange,
}) => {
  const shown = String(Math.round(metres * 1000) / 10)
  const [draft, setDraft] = useState<string | null>(null) // what is being typed, or null when not editing
  return (
    <label className="block text-sm font-medium">
      {label} (cm)
      <input
        className={FIELD} inputMode="decimal" value={draft ?? shown}
        onBlur={() => setDraft(null)}
        onChange={(e) => {
          setDraft(e.target.value)
          const value = Number(e.target.value.replace(',', '.'))
          if (e.target.value.trim() && Number.isFinite(value) && value >= (min ?? -Infinity)) onChange(Math.round(value * 10) / 1000)
        }}
      />
    </label>
  )
}

interface ItemPanelProps {
  home: Home
  selected: Pick
  onEdit: (home: Home) => void
  onSelect: (pick: Pick | null) => void
}

export const ItemPanel: React.FC<ItemPanelProps> = ({ home, selected, onEdit, onSelect }) => {
  const set = (change: Record<string, unknown>) => onEdit(update(home, selected, change))
  const position = (at: Point, apply: (at: Point) => void) => (
    <div className="grid grid-cols-2 gap-3">
      <Centimetres label="From the left" metres={at[0]} onChange={(x) => apply([x, at[1]])} />
      <Centimetres label="From the bottom" metres={at[1]} onChange={(y) => apply([at[0], y])} />
    </div>
  )
  const name = (value: string) => (
    <label className="block text-sm font-medium">
      Name
      <input className={FIELD} value={value} maxLength={40} onChange={(e) => set({ name: e.target.value })} />
    </label>
  )

  let fields: React.ReactNode = null
  if (selected.kind === 'start') fields = position(home.start, (at) => set({ at }))
  if (selected.kind === 'place') {
    const p = home.places[selected.i]
    if (!p) return null
    fields = <>{name(p.name)}{position(p.at, (at) => set({ at }))}</>
  }
  if (selected.kind === 'wall') {
    const w = home.walls[selected.i]
    if (!w) return null
    fields = (
      <>
        {name(w.name)}
        <p className="text-sm font-medium">One end</p>
        {position(w.start, (start) => set({ start }))}
        <p className="text-sm font-medium">Other end</p>
        {position(w.end, (end) => set({ end }))}
      </>
    )
  }
  if (selected.kind === 'door') {
    const d = home.walls[selected.i]?.doors[selected.d]
    if (!d) return null
    fields = (
      <>
        {name(d.name)}
        <Centimetres label="Clear width with the door open" metres={d.width} min={1} onChange={(width) => set({ width })} />
        <Centimetres label="Height of the step or threshold" metres={d.step_m} min={0} onChange={(step_m) => set({ step_m })} />
        <Centimetres label="Distance from the wall's first end" metres={d.at} min={0} onChange={(at) => set({ at })} />
      </>
    )
  }
  if (selected.kind === 'furniture') {
    const f = home.furniture[selected.i]
    if (!f) return null
    fields = (
      <>
        {name(f.name)}
        <div className="grid grid-cols-2 gap-3">
          <Centimetres label="Width" metres={f.size[0]} min={5} onChange={(x) => set({ size: [x, f.size[1]] })} />
          <Centimetres label="Depth" metres={f.size[1]} min={5} onChange={(y) => set({ size: [f.size[0], y] })} />
        </div>
        {position(f.center, (center) => set({ center }))}
        <button type="button" onClick={() => set({ size: [f.size[1], f.size[0]] })} className="min-h-[44px] px-4 rounded-xl border border-[#14201B]/20 text-sm font-semibold">
          Turn by 90°
        </button>
        <label className="flex items-center gap-3 text-sm font-medium min-h-[44px]">
          <input type="checkbox" className="w-5 h-5 accent-[#17352B]" checked={f.movable} onChange={(e) => set({ movable: e.target.checked })} />
          Can be moved
        </label>
      </>
    )
  }
  return (
    <div className="space-y-3">
      <h3 className="font-bold">Selected {selected.kind === 'start' ? 'starting point' : selected.kind}</h3>
      {fields}
      {selected.kind !== 'start' && (
        <button
          type="button" className="min-h-[44px] px-4 rounded-xl border border-[#C2410C]/40 text-[#C2410C] text-sm font-semibold"
          onClick={() => {
            onEdit(remove(home, selected))
            onSelect(null)
          }}
        >
          Delete {selected.kind}
        </button>
      )}
    </div>
  )
}
