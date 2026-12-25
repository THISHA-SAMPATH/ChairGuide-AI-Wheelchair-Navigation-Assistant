import React from 'react'
import type { DriveMode, WorldFrame } from '../types'

const MEANING: Record<string, string> = {
  'following driver': 'The driver is doing fine. The copilot only watches.',
  helping: 'The copilot is steering more than the driver.',
  'steering clear': 'The safety check changed the command to avoid touching something.',
  'waiting for a person': 'Stopped until the person has passed.',
  'stopped for an obstacle': 'The safety check stopped the chair.',
  'no safe route': 'The copilot sees no way through that is wide enough.',
  'please back up': 'The chair is asking the driver to back up. Its back sensors miss low and high things, so look behind.',
  reversing: 'The driver is backing up slowly. The copilot does not steer.',
  override: 'The driver has taken over. The safety check still watches.',
  'override creep': 'The driver is pushing past the safety check, at a slow crawl only.',
  'sensor fault': 'The LiDAR readings are bad or too old, so the chair stopped.',
  'drive fault': 'The chair is not moving as it was told, so the brakes are on. Let go of the joystick for a second to try again.',
  arrived: 'At the destination.',
  ready: 'Waiting for you to drive.',
  'stopped by you': 'You stopped the chair. Press Resume to drive again.',
  starting: 'Waiting for the first sensor readings.',
  'driver only': 'Nothing is helping the driver.',
}

/** Who is in control at this moment of the playback. */
export const ControlPanel: React.FC<{ frame: WorldFrame; mode: DriveMode }> = ({ frame, mode }) => {
  if (mode === 'route' || !frame.status) return null
  const share = Math.round((frame.alpha ?? 0) * 100)
  return (
    <div className="rounded-2xl bg-[#F4F2EC] p-4 space-y-2 text-sm">
      <div className="flex justify-between gap-3 font-semibold">
        <span>Now: {frame.status}</span>
        <span className="font-mono">copilot {share}%</span>
      </div>
      <div
        role="meter" aria-label="Copilot share of control" aria-valuemin={0} aria-valuemax={100} aria-valuenow={share}
        className="h-2 rounded-full bg-[#14201B]/10 overflow-hidden"
      >
        <div className="h-full bg-[#1F7A4D]" style={{ width: `${share}%` }} />
      </div>
      <p className="text-[#5B6B63]">{MEANING[frame.status] ?? ''}</p>
    </div>
  )
}
