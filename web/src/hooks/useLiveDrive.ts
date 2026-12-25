import { useCallback, useEffect, useRef, useState } from 'react'
import { liveUrl } from '../api/client'
import type { ChairSize, Home, LiveSettings, LiveState, PhysicsSpec, SensorReading, WorldFrame } from '../types'

export interface Joystick {
  forward: number // -1 to 1
  turn: number // -1 to 1, positive turns right
  override: boolean
}

export const CENTRED: Joystick = { forward: 0, turn: 0, override: false }
const SEND_EVERY_MS = 50
const TRAIL_STEP_M = 0.05

export interface LiveView {
  state: LiveState
  spec: PhysicsSpec
  reading: SensorReading | null
  trail: WorldFrame[]
}

/** A live session with the simulator. While it is open, the joystick given to `start` is read 20 times a second. */
export function useLiveDrive() {
  const [view, setView] = useState<LiveView | null>(null)
  const [status, setStatus] = useState<'idle' | 'connecting' | 'driving'>('idle')
  const [error, setError] = useState<string | null>(null)
  const socket = useRef<WebSocket | null>(null)

  const end = useCallback(() => {
    const open = socket.current
    socket.current = null
    open?.close()
    setStatus('idle')
  }, [])
  useEffect(() => end, [end])

  const start = (options: { world_id?: string; home?: Home; place?: string; chair: ChairSize; seed: number; assist: boolean }, readJoystick: () => Joystick) => {
    end()
    setError(null)
    setView(null)
    setStatus('connecting')
    const ws = new WebSocket(liveUrl())
    socket.current = ws
    let timer: ReturnType<typeof setInterval> | undefined
    let failed = false
    ws.onopen = () => ws.send(JSON.stringify(options))
    ws.onmessage = (event) => {
      if (socket.current !== ws) return
      const message = JSON.parse(event.data)
      if (message.error) {
        failed = true
        setError(message.error)
        return
      }
      const { spec, reading, ...state } = message as LiveState & { spec?: PhysicsSpec; reading?: SensorReading | null }
      if (spec) {
        setStatus('driving')
        setView({ spec, state, reading: reading ?? null, trail: [state.frame] })
        timer = setInterval(() => ws.send(JSON.stringify({ joystick: readJoystick() })), SEND_EVERY_MS)
        return
      }
      setView((old) => {
        if (!old) return old
        const last = old.trail[old.trail.length - 1]
        const moved = Math.hypot(state.frame.x - last.x, state.frame.y - last.y) > TRAIL_STEP_M
        return {
          spec: old.spec, state, reading: reading ?? old.reading,
          trail: moved ? [...old.trail.slice(-600), state.frame] : old.trail,
        }
      })
    }
    ws.onclose = () => {
      clearInterval(timer)
      if (socket.current !== ws) return // ended on purpose
      socket.current = null
      setStatus('idle')
      if (!failed) setError('Lost the connection to the simulator. Check that the server is running on this computer.')
    }
  }

  const send = (message: { settings?: LiveSettings; stop?: boolean; goal?: [number, number] }) => {
    if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify(message))
  }

  const clear = () => {
    setView(null)
    setError(null)
  }

  return { view, status, error, start, end, send, clear }
}
