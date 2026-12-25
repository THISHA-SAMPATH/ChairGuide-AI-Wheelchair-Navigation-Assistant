import React, { useEffect, useState } from 'react'

const FRAME_MS = 40 // the API returns 25 frames per simulated second

export interface Playback {
  index: number
  last: number
  running: boolean
  restart: () => void
  toggle: () => void
  seek: (index: number) => void
}

/** Plays through `count` recorded frames in real time. */
export function usePlayback(count: number): Playback {
  const [position, setPosition] = useState(0)
  const [playing, setPlaying] = useState(false)
  const last = Math.max(0, count - 1)
  const index = Math.min(position, last)
  const running = playing && index < last

  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => setPosition((i) => i + 1), FRAME_MS)
    return () => clearInterval(timer)
  }, [running])

  const restart = () => {
    setPosition(0)
    setPlaying(true)
  }
  return {
    index,
    last,
    running,
    restart,
    toggle: () => (running ? setPlaying(false) : index >= last ? restart() : setPlaying(true)),
    seek: (i) => {
      setPlaying(false)
      setPosition(i)
    },
  }
}

export const PlaybackBar: React.FC<{ playback: Playback; frame: { t: number; v: number } }> = ({ playback, frame }) => (
  <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
    <button onClick={playback.toggle} className="min-h-[44px] px-4 rounded-xl bg-[#17352B] text-white text-sm font-semibold">
      {playback.running ? 'Pause' : 'Play'}
    </button>
    <input
      type="range" aria-label="Playback position" min={0} max={playback.last} value={playback.index}
      onChange={(e) => playback.seek(Number(e.target.value))}
      className="flex-1 min-w-[120px] accent-[#17352B]"
    />
    <span className="font-mono text-sm whitespace-nowrap">
      {frame.t.toFixed(1)} s · {frame.v.toFixed(2)} m/s
    </span>
  </div>
)
