import { useCallback, useEffect, useRef, useState } from 'react'
import { CENTRED, type Joystick } from './useLiveDrive'

const KEYS: Record<string, string> = {
  ArrowUp: 'up', KeyW: 'up', ArrowDown: 'down', KeyS: 'down',
  ArrowLeft: 'left', KeyA: 'left', ArrowRight: 'right', KeyD: 'right', KeyO: 'override',
}
export type Control = 'up' | 'down' | 'left' | 'right' | 'override'
const OPPOSITE: Partial<Record<Control, Control>> = { up: 'down', down: 'up', left: 'right', right: 'left' }

const typing = (target: EventTarget | null) =>
  target instanceof HTMLElement && ['INPUT', 'SELECT', 'TEXTAREA'].includes(target.tagName)

/** Ignores small stick movements, then rescales so motion starts gently. */
const deadzone = (value: number) => (Math.abs(value) < 0.15 ? 0 : (value - Math.sign(value) * 0.15) / 0.85)
const limit = (value: number) => Math.max(-1, Math.min(1, value))

/**
 * Combines the keyboard, on-screen buttons and a gamepad into one joystick.
 * Everything is released when the window loses focus, so a key cannot stay "held".
 * `toggle` is for people who cannot keep a button pressed: one press starts, the next one stops.
 */
export function useJoystick(active: boolean, onStop: () => void) {
  const held = useRef(new Set<string>())
  const [latched, setLatched] = useState<Control[]>([])
  const stopDown = useRef(false)
  const stop = useRef(onStop)
  useEffect(() => {
    stop.current = onStop
  })

  const release = useCallback(() => {
    held.current.clear()
    setLatched([])
  }, [])

  useEffect(() => {
    if (!active) return
    const keys = held.current
    const down = (e: KeyboardEvent) => {
      if (typing(e.target) || e.ctrlKey || e.metaKey || e.altKey) return
      if (e.code === 'KeyX') {
        release()
        stop.current()
      }
      if (!KEYS[e.code]) return
      e.preventDefault() // arrow keys would scroll the page
      keys.add(KEYS[e.code])
    }
    const up = (e: KeyboardEvent) => keys.delete(KEYS[e.code])
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    window.addEventListener('blur', release)
    document.addEventListener('visibilitychange', release)
    return () => {
      release()
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
      window.removeEventListener('blur', release)
      document.removeEventListener('visibilitychange', release)
    }
  }, [active, release])

  const press = useCallback((control: Control, on: boolean) => {
    if (on) held.current.add(control)
    else held.current.delete(control)
  }, [])

  const toggle = useCallback((control: Control) => {
    const keys = held.current
    if (!keys.delete(control)) {
      const opposite = OPPOSITE[control]
      if (opposite) keys.delete(opposite)
      keys.add(control)
    }
    setLatched([...keys] as Control[])
  }, [])

  const read = useCallback((): Joystick => {
    if (document.hidden) return CENTRED
    const on = (name: Control) => (held.current.has(name) ? 1 : 0)
    const pad = navigator.getGamepads?.().find((p) => p?.connected && p.mapping === 'standard') ?? null
    const stopping = pad?.buttons[1]?.pressed ?? false
    if (stopping && !stopDown.current) {
      release()
      stop.current()
    }
    stopDown.current = stopping
    return {
      forward: limit(on('up') - on('down') - deadzone(pad?.axes[1] ?? 0)),
      turn: limit(on('right') - on('left') + deadzone(pad?.axes[0] ?? 0)),
      override: on('override') === 1 || (pad?.buttons[0]?.pressed ?? false),
    }
  }, [release])

  return { press, read, toggle, release, latched }
}
