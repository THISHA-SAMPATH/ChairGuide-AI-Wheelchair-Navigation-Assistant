import React, { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { ChairMeasures, Home, HomeReport } from '../../types'
import { DriveLab } from '../DriveLab'
import { Centimetres, ItemPanel } from './ItemPanel'
import { addDoor, addFurniture, addPlace, extent, FURNITURE, wallLength, type Pick, type Tool } from './plan'
import { PlanEditor } from './PlanEditor'
import { ReportPanel } from './ReportPanel'

const FIELD = 'w-full min-h-[44px] rounded-xl border border-[#14201B]/15 bg-white px-3 text-sm'
const CARD = 'rounded-3xl bg-white border border-[#14201B]/10 p-6'
const BUTTON = 'min-h-[44px] px-4 rounded-xl border border-[#14201B]/20 text-sm font-semibold disabled:opacity-50'
const SAVED = 'chairguide.home'
const TOOLS: { id: Tool; label: string; help: string }[] = [
  { id: 'select', label: 'Select and move', help: 'Click something to change it, or drag it to move it.' },
  { id: 'wall', label: 'Draw wall', help: 'Drag from one end of the wall to the other. Walls run straight across or up.' },
  { id: 'door', label: 'Add door', help: 'Click a wall where the door should be.' },
  { id: 'furniture', label: 'Add furniture', help: 'Choose a type, then click the floor.' },
  { id: 'place', label: 'Add place', help: 'Click where the chair needs to get to, such as beside the bed.' },
]
const PRESETS: Record<string, ChairMeasures> = {
  standard: { width: 0.65, length: 0.95, drive: 'rear', climb_m: 0.013 },
  compact: { width: 0.58, length: 0.88, drive: 'rear', climb_m: 0.013 },
  wide: { width: 0.76, length: 1.08, drive: 'rear', climb_m: 0.013 },
}
const EMPTY: Home = {
  name: 'My home', start: [2.5, 1], furniture: [], places: [{ name: 'place', at: [2.5, 4] }],
  walls: [
    { name: 'bottom wall', start: [0, 0], end: [5, 0], doors: [] }, { name: 'right wall', start: [5, 0], end: [5, 5], doors: [] },
    { name: 'top wall', start: [0, 5], end: [5, 5], doors: [] }, { name: 'left wall', start: [0, 0], end: [0, 5], doors: [] },
  ],
}
const text = (err: unknown) => (err instanceof Error ? err.message : 'The check failed')

function savedHome(): Home | null {
  try {
    const home = JSON.parse(localStorage.getItem(SAVED) ?? 'null')
    return Array.isArray(home?.walls) && Array.isArray(home?.furniture) && Array.isArray(home?.places) ? home : null
  } catch {
    return null
  }
}

export const HomeLab: React.FC = () => {
  const [home, setHome] = useState<Home | null>(savedHome)
  const [past, setPast] = useState<Home[]>([])
  const [tool, setTool] = useState<Tool>('select')
  const [furnitureType, setFurnitureType] = useState('sofa')
  const [selected, setSelected] = useState<Pick | null>(null)
  const [preset, setPreset] = useState('standard')
  const [chair, setChair] = useState<ChairMeasures>(PRESETS.standard)
  const [region, setRegion] = useState('US')
  const [report, setReport] = useState<HomeReport | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [searching, setSearching] = useState(false)
  const [shownPlace, setShownPlace] = useState<string | null>(null)
  const [driveTo, setDriveTo] = useState<string | null>(null)
  const request = useRef(0)

  const loadSample = () => api.getSampleHome().then(replacePlan, (err) => setError(text(err)))

  useEffect(() => {
    if (!home) loadSample()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Check again shortly after every change
  useEffect(() => {
    if (!home) return
    try {
      localStorage.setItem(SAVED, JSON.stringify(home))
    } catch {
      // storage is full or switched off; the plan still works until the page closes
    }
    const mine = ++request.current
    const timer = setTimeout(() => {
      api.checkHome({ home, chair, region, suggest: false }).then(
        (result) => {
          if (mine !== request.current) return
          setReport(result)
          setError(null)
        },
        (err) => {
          if (mine !== request.current) return
          setReport(null)
          setError(text(err))
        },
      )
    }, 300)
    return () => clearTimeout(timer)
  }, [home, chair, region])

  const remember = () => home && setPast((old) => [...old.slice(-49), home])
  const edit = (next: Home) => {
    remember()
    setHome(next)
  }
  function replacePlan(next: Home) {
    remember()
    setHome(next)
    setSelected(null)
    setShownPlace(null)
  }
  const undo = () => {
    if (!past.length) return
    setHome(past[past.length - 1])
    setPast(past.slice(0, -1))
    setSelected(null)
  }

  const suggest = async () => {
    if (!home) return
    const mine = ++request.current
    setSearching(true)
    try {
      const result = await api.checkHome({ home, chair, region, suggest: true })
      if (mine === request.current) setReport(result)
    } catch (err) {
      if (mine === request.current) setError(text(err))
    } finally {
      setSearching(false)
    }
  }

  const save = () => {
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([JSON.stringify(home, null, 1)], { type: 'application/json' }))
    link.download = 'home-plan.json'
    link.click()
    URL.revokeObjectURL(link.href)
  }
  const open = async (file: File | undefined) => {
    if (!file) return
    try {
      const plan = JSON.parse(await file.text())
      await api.checkHome({ home: plan, chair, region, suggest: false }) // refuses anything that is not a valid plan
      replacePlan(plan)
    } catch (err) {
      setError(err instanceof SyntaxError ? 'That file is not a home plan.' : text(err))
    }
  }

  if (driveTo && home && report) {
    return (
      <DriveLab plan={{ home, place: driveTo, world: report.world, chair: report.drive_chair, chairWidth: chair.width }} onBack={() => setDriveTo(null)} />
    )
  }
  if (!home) return <p role={error ? 'alert' : 'status'}>{error ?? 'Loading…'}</p>

  const [x0, y0, x1, y1] = extent(home)
  const centre: [number, number] = [Math.round(((x0 + x1) / 2) * 10) / 10, Math.round(((y0 + y1) / 2) * 10) / 10]
  const items: { label: string; pick: Pick }[] = [
    { label: 'starting point', pick: { kind: 'start' } },
    ...home.places.map((p, i) => ({ label: p.name, pick: { kind: 'place', i } as Pick })),
    ...home.walls.flatMap((w, i) => w.doors.map((d, k) => ({ label: d.name, pick: { kind: 'door', i, d: k } as Pick }))),
    ...home.furniture.map((f, i) => ({ label: f.name, pick: { kind: 'furniture', i } as Pick })),
    ...home.walls.map((w, i) => ({ label: w.name, pick: { kind: 'wall', i } as Pick })),
  ]
  const key = JSON.stringify(selected)

  return (
    <section className="space-y-8">
      <div className="max-w-3xl">
        <h1 className="text-3xl sm:text-4xl font-extrabold">Check your home</h1>
        <p className="mt-3 text-[#5B6B63]">
          Draw your rooms with their real measurements, then see where a wheelchair fits, what is in the way and which changes
          would help. Your plan is saved only in this browser. It goes to the ChairGuide server for checking and is not stored there.
        </p>
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        <div className="min-w-0 lg:col-span-2 space-y-6">
          <div className={`${CARD} space-y-4`}>
            <div className="flex flex-wrap gap-2 print:hidden">
              {TOOLS.map((t) => (
                <button key={t.id} onClick={() => setTool(t.id)} aria-pressed={tool === t.id} className={`${BUTTON} ${tool === t.id ? 'bg-[#17352B] text-white' : ''}`}>
                  {t.label}
                </button>
              ))}
              <button onClick={undo} disabled={!past.length} className={BUTTON}>Undo</button>
            </div>
            <p className="text-sm text-[#5B6B63] print:hidden">{TOOLS.find((t) => t.id === tool)?.help} One square is 1 m.</p>
            <PlanEditor
              home={home} report={report} tool={tool} furnitureType={furnitureType} selected={selected} shownPlace={shownPlace}
              chairWidth={chair.width} onSelect={setSelected} onRemember={remember} onChange={setHome}
            />
            {error && <p role="alert" className="text-sm text-[#C2410C] break-words">{error}</p>}
          </div>
          {!report && !error && <p role="status" className={CARD}>Checking…</p>}
          {report && (
            <div className={CARD}>
              <ReportPanel
                report={report} shownPlace={shownPlace} searching={searching} onShow={setShownPlace} onSuggest={suggest}
                onApply={replacePlan} onDrive={setDriveTo}
              />
            </div>
          )}
        </div>

        <div className="space-y-6 self-start">
          <div className={`${CARD} space-y-4`}>
            <h2 className="text-lg font-bold">The wheelchair</h2>
            <label className="block text-sm font-medium">
              Size
              <select
                className={FIELD} value={preset}
                onChange={(e) => {
                  setPreset(e.target.value)
                  if (PRESETS[e.target.value]) setChair(PRESETS[e.target.value])
                }}
              >
                <option value="compact">Compact indoor (58 × 88 cm)</option>
                <option value="standard">Standard (65 × 95 cm)</option>
                <option value="wide">Wide heavy-duty (76 × 108 cm)</option>
                <option value="own">My own chair</option>
              </select>
            </label>
            {preset === 'own' && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <Centimetres label="Width" metres={chair.width} min={40} onChange={(width) => setChair({ ...chair, width })} />
                  <Centimetres label="Length" metres={chair.length} min={50} onChange={(length) => setChair({ ...chair, length })} />
                </div>
                <p className="text-xs text-[#5B6B63]">Measure the widest and longest points, including footrests and joystick.</p>
                <label className="block text-sm font-medium">
                  Big drive wheels
                  <select className={FIELD} value={chair.drive} onChange={(e) => setChair({ ...chair, drive: e.target.value as ChairMeasures['drive'] })}>
                    <option value="rear">At the back</option>
                    <option value="middle">In the middle</option>
                  </select>
                </label>
              </>
            )}
            <Centimetres label="Highest step it may cross" metres={chair.climb_m} min={0} onChange={(climb_m) => setChair({ ...chair, climb_m })} />
            <p className="text-xs text-[#5B6B63]">Look this up in the chair's manual. 1.3 cm is a cautious start.</p>
            <label className="block text-sm font-medium">
              Door guidance
              <select className={FIELD} value={region} onChange={(e) => setRegion(e.target.value)}>
                <option value="US">United States</option>
                <option value="UK">United Kingdom</option>
                <option value="EU">European Union</option>
                <option value="AU">Australia</option>
                <option value="CA">Canada</option>
                <option value="GLOBAL">International (ISO)</option>
              </select>
            </label>
          </div>

          <div className={`${CARD} space-y-4 print:hidden`}>
            <h2 className="text-lg font-bold">Things in the plan</h2>
            <label className="block text-sm font-medium">
              Edit
              <select className={FIELD} value={key} onChange={(e) => setSelected(JSON.parse(e.target.value))}>
                <option value="null">Choose something…</option>
                {items.map((item) => <option key={JSON.stringify(item.pick)} value={JSON.stringify(item.pick)}>{item.label}</option>)}
              </select>
            </label>
            {selected && <ItemPanel key={key} home={home} selected={selected} onEdit={edit} onSelect={setSelected} />}
            <label className="block text-sm font-medium">
              Furniture type
              <select className={FIELD} value={furnitureType} onChange={(e) => setFurnitureType(e.target.value)}>
                {Object.keys(FURNITURE).map((type) => <option key={type}>{type}</option>)}
              </select>
            </label>
            <p className="text-xs text-[#5B6B63]">Without a mouse, add things here and set their position in centimetres.</p>
            <div className="flex flex-wrap gap-2">
              <button
                className={BUTTON}
                onClick={() => {
                  edit(addFurniture(home, furnitureType, centre))
                  setSelected({ kind: 'furniture', i: home.furniture.length })
                }}
              >
                Add {furnitureType}
              </button>
              <button
                className={BUTTON}
                onClick={() => {
                  edit(addPlace(home, centre))
                  setSelected({ kind: 'place', i: home.places.length })
                }}
              >
                Add a place
              </button>
              <button
                className={BUTTON}
                onClick={() => {
                  edit({ ...home, walls: [...home.walls, { name: `wall ${home.walls.length + 1}`, start: [x0, centre[1]], end: [x1, centre[1]], doors: [] }] })
                  setSelected({ kind: 'wall', i: home.walls.length })
                }}
              >
                Add a wall
              </button>
              {selected?.kind === 'wall' && home.walls[selected.i] && (
                <button
                  className={BUTTON}
                  onClick={() => {
                    const next = addDoor(home, selected.i, wallLength(home.walls[selected.i]) / 2)
                    if (!next) {
                      setError('There is no room for another door in the middle of that wall.')
                      return
                    }
                    edit(next)
                    setSelected({ kind: 'door', i: selected.i, d: next.walls[selected.i].doors.length - 1 })
                  }}
                >
                  Add a door in this wall
                </button>
              )}
            </div>
          </div>

          <div className={`${CARD} space-y-3 print:hidden`}>
            <h2 className="text-lg font-bold">Your plan</h2>
            <div className="flex flex-wrap gap-2">
              <button className={BUTTON} onClick={save}>Save to a file</button>
              <label className={`${BUTTON} inline-flex items-center cursor-pointer focus-within:outline focus-within:outline-2`}>
                Open a file
                <input
                  type="file" accept=".json,application/json" className="sr-only"
                  onChange={(e) => {
                    open(e.target.files?.[0])
                    e.target.value = ''
                  }}
                />
              </label>
              <button className={BUTTON} onClick={() => window.print()}>Print the report</button>
              <button className={BUTTON} onClick={() => replacePlan(EMPTY)}>Start with an empty room</button>
              <button className={BUTTON} onClick={loadSample}>Load the example flat</button>
            </div>
            <p className="text-xs text-[#5B6B63]">Undo brings back the plan you had before.</p>
          </div>
        </div>
      </div>
    </section>
  )
}
