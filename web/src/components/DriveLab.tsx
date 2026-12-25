import React, { useEffect, useState } from 'react'
import { api } from '../api/client'
import { useJoystick, type Control } from '../hooks/useJoystick'
import { useLiveDrive } from '../hooks/useLiveDrive'
import type { ChairSize, Home, World } from '../types'
import { ControlPanel } from './ControlPanel'
import { VoiceSettings } from './VoiceSettings'
import { WorldScene } from './WorldScene'

const FIELD = 'w-full min-h-[44px] rounded-xl border border-[#14201B]/15 bg-white px-3 text-sm disabled:opacity-60'

/** A button that acts only while it is held, by pointer or by keyboard. */
const HoldButton: React.FC<{
  control: Control; label: string; className?: string; press: (c: Control, on: boolean) => void; children: React.ReactNode
}> = ({ control, label, className = '', press, children }) => (
  <button
    type="button" aria-label={label}
    onPointerDown={(e) => {
      e.currentTarget.setPointerCapture?.(e.pointerId)
      press(control, true)
    }}
    onPointerUp={() => press(control, false)}
    onPointerCancel={() => press(control, false)}
    onLostPointerCapture={() => press(control, false)}
    onKeyDown={(e) => (e.key === ' ' || e.key === 'Enter') && press(control, true)}
    onKeyUp={(e) => (e.key === ' ' || e.key === 'Enter') && press(control, false)}
    onBlur={() => press(control, false)}
    onContextMenu={(e) => e.preventDefault()}
    className={`min-h-[56px] rounded-xl bg-[#F4F2EC] border border-[#14201B]/10 font-bold select-none touch-none active:bg-[#17352B] active:text-white ${className}`}
  >
    {children}
  </button>
)

interface DrivePlan {
  home: Home
  place: string
  world: World
  chair: ChairSize // the 3D chair closest to the one that was checked
  chairWidth: number
}

/** Live driving, in a built-in world or in a home plan. */
export const DriveLab: React.FC<{ plan?: DrivePlan; onBack?: () => void }> = ({ plan, onBack }) => {
  const [worlds, setWorlds] = useState<World[]>([])
  const [worldId, setWorldId] = useState('')
  const [chair, setChair] = useState<ChairSize>(plan?.chair ?? 'standard')
  const [assist, setAssist] = useState(true)
  const [chase, setChase] = useState(false)
  const [picking, setPicking] = useState(false)
  const [seed, setSeed] = useState(42)
  const [loadError, setLoadError] = useState<string | null>(null)

  useEffect(() => {
    if (plan) return
    api.getWorlds().then(
      (list) => {
        setWorlds(list)
        setWorldId(list[0]?.id ?? '')
      },
      (err) => setLoadError(err instanceof Error ? err.message : 'Could not load the worlds'),
    )
  }, [plan])

  const live = useLiveDrive()
  const isDriving = live.status === 'driving'
  const joystick = useJoystick(isDriving, () => live.send({ stop: true }))

  const world = plan?.world ?? worlds.find((w) => w.id === worldId)
  const target = plan?.home.places.find((p) => p.name === plan.place)?.at
  const { view } = live
  const state = view?.state
  const error = loadError ?? live.error

  const start = () => {
    ;(document.activeElement as HTMLElement | null)?.blur() // so the arrow keys drive instead of changing a menu
    live.start({ ...(plan ? { home: plan.home, place: plan.place } : { world_id: worldId }), chair, seed, assist }, joystick.read)
    setSeed(seed + 1)
    setPicking(false)
  }

  return (
    <section className="space-y-8">
      <div className="max-w-3xl">
        {onBack && (
          <button onClick={onBack} className="mb-4 min-h-[44px] px-4 rounded-xl border border-[#14201B]/20 text-sm font-semibold">← Back to the plan</button>
        )}
        <h1 className="text-3xl sm:text-4xl font-extrabold">{plan ? `Drive to: ${plan.place}` : 'Drive it yourself'}</h1>
        <p className="mt-3 text-[#5B6B63]">
          Drive with the arrow keys, a gamepad or the buttons below. Let go and the chair stops. The copilot helps you reach
          the marked destination and never moves the chair on its own. This is a simulation, not training for a real chair.
        </p>
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        <div className="min-w-0 lg:col-span-2 space-y-4">
          <div className="rounded-3xl bg-white border border-[#14201B]/10 p-4 space-y-4">
            <div className="h-[500px]">
              {world && (
                <WorldScene
                  world={world} spec={view?.spec ?? null} frames={view?.trail ?? []} frame={state?.frame ?? null}
                  reading={view?.reading ?? null} goal={state?.goal ?? target ?? world.route[world.route.length - 1]} chase={chase}
                  onPickFloor={isDriving && picking ? (point) => {
                    live.send({ goal: point })
                    setPicking(false)
                  } : undefined}
                />
              )}
            </div>
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <button
                onClick={() => setChase(!chase)} aria-pressed={chase}
                className="min-h-[44px] px-4 rounded-xl border border-[#14201B]/20 font-semibold"
              >
                {chase ? 'See the whole room' : 'Follow the chair'}
              </button>
              {isDriving && assist && (
                <button
                  onClick={() => setPicking(!picking)} aria-pressed={picking}
                  className="min-h-[44px] px-4 rounded-xl border border-[#14201B]/20 font-semibold"
                >
                  {picking ? 'Click the floor…' : 'Choose a destination'}
                </button>
              )}
              {state && (
                <span className="font-mono ml-auto">
                  {state.frame.v.toFixed(2)} m/s · {state.distance_m.toFixed(1)} m · touched {state.touches}
                </span>
              )}
            </div>
            {state && <ControlPanel frame={state.frame} mode={assist ? 'assisted' : 'driver'} />}
            {state?.last_touch && (
              <p className="text-sm text-[#C2410C]">
                Last touch: {state.last_touch.object} at {state.last_touch.speed_mps.toFixed(2)} m/s
              </p>
            )}
            {state?.tipped && <p role="alert" className="text-sm font-bold text-[#C2410C]">The chair tipped over. Start again.</p>}
            {isDriving && (state?.pace ?? 1) < 0.85 && (
              <p className="text-xs text-[#5B6B63]">This computer is busy, so the simulation runs slower than real time.</p>
            )}
          </div>
          {state && isDriving && (
            <VoiceSettings
              settings={state.settings} assist={assist}
              onSettings={(settings) => live.send({ settings })} onStop={() => live.send({ stop: true })}
            />
          )}
        </div>

        <div className="rounded-3xl bg-white border border-[#14201B]/10 p-6 space-y-5 self-start">
          {!plan && <label className="block text-sm font-medium">
            World
            <select
              className={FIELD} value={worldId} disabled={live.status !== 'idle'}
              onChange={(e) => {
                setWorldId(e.target.value)
                live.clear()
              }}
            >
              {worlds.map((w) => <option key={w.id} value={w.id}>{w.label}</option>)}
            </select>
          </label>}
          {plan && <p className="text-sm text-[#5B6B63]">Your plan was checked for a {(plan.chairWidth * 100).toFixed(0)} cm wide chair. The 3D chair below is the closest one.</p>}
          <label className="block text-sm font-medium">
            Wheelchair
            <select
              className={FIELD} value={chair} disabled={live.status !== 'idle'}
              onChange={(e) => setChair(e.target.value as ChairSize)}
            >
              <option value="compact">Compact indoor (58 cm wide)</option>
              <option value="standard">Standard (65 cm wide)</option>
              <option value="wide">Wide heavy-duty (76 cm wide)</option>
            </select>
          </label>
          <label className="flex items-center gap-3 text-sm font-medium min-h-[44px]">
            <input
              type="checkbox" className="w-5 h-5 accent-[#17352B]" checked={assist} disabled={live.status !== 'idle'}
              onChange={(e) => setAssist(e.target.checked)}
            />
            Copilot helps
          </label>

          {live.status === 'idle' ? (
            <button
              onClick={start} disabled={!world}
              className="w-full min-h-[48px] rounded-xl bg-[#17352B] text-white font-semibold disabled:opacity-60"
            >
              Start driving
            </button>
          ) : (
            <button onClick={live.end} className="w-full min-h-[48px] rounded-xl border border-[#14201B]/20 font-semibold">
              {isDriving ? 'End session' : 'Starting…'}
            </button>
          )}
          {error && <p role="alert" className="text-sm text-[#C2410C] break-words">{error}</p>}

          {isDriving && state && (
            <>
              {state.stopped ? (
                <button
                  onClick={() => live.send({ stop: false })}
                  className="w-full min-h-[56px] rounded-xl bg-[#1F7A4D] text-white font-bold"
                >
                  Resume
                </button>
              ) : (
                <button
                  onClick={() => live.send({ stop: true })}
                  className="w-full min-h-[56px] rounded-xl bg-[#C2410C] text-white font-bold"
                >
                  Stop
                </button>
              )}
              <div className="grid grid-cols-3 gap-2">
                <span />
                <HoldButton control="up" label="Forward" press={joystick.press}>↑</HoldButton>
                <span />
                <HoldButton control="left" label="Turn left" press={joystick.press}>←</HoldButton>
                <HoldButton control="down" label="Back up" press={joystick.press}>↓</HoldButton>
                <HoldButton control="right" label="Turn right" press={joystick.press}>→</HoldButton>
              </div>
              {assist && (
                <HoldButton control="override" label="Hold to take over" className="w-full text-sm" press={joystick.press}>
                  Hold to take over
                </HoldButton>
              )}
            </>
          )}
          <ul className="text-xs text-[#5B6B63] space-y-1">
            <li><b>Keyboard:</b> arrows or W A S D to drive, X to stop, hold O to take over from the copilot</li>
            <li><b>Gamepad:</b> left stick to drive, B or ○ to stop, hold A or ✕ to take over</li>
            <li>There is nothing watching behind the chair, so look before you back up.</li>
          </ul>
        </div>
      </div>
    </section>
  )
}
