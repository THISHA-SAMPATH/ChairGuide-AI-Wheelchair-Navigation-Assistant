import React, { useRef, useState } from 'react'
import { api } from '../api/client'
import { useSpeech } from '../hooks/useSpeech'
import type { LiveSettings } from '../types'

const EXAMPLES = ['Slow down', 'Give me more room', 'Careful at narrow doors', 'Normal speed', 'Stop']
const DOOR_MODES = ['standard', 'narrow', 'cautious']

interface VoiceSettingsProps {
  settings: LiveSettings
  assist: boolean
  onSettings: (settings: LiveSettings) => void
  onStop: () => void
}

/** Turns a spoken or typed request into settings for the chair. It never moves the chair. */
export const VoiceSettings: React.FC<VoiceSettingsProps> = ({ settings, assist, onSettings, onStop }) => {
  const [text, setText] = useState('')
  const [reply, setReply] = useState<string | null>(null)
  const latest = useRef(0)

  const ask = async (request: string) => {
    if (!request.trim()) return
    const mine = ++latest.current
    setText(request)
    setReply('Working on it…')
    try {
      const answer = await api.sendVoiceCommand(request)
      if (answer.stop_requested) {
        onStop() // applies even if a newer request was made meanwhile
        setReply('Stopped. Press Resume when you are ready.')
        return
      }
      if (mine !== latest.current) return
      if (answer.understood === false) {
        setReply('Sorry, I did not understand that. Nothing was changed.')
        return
      }
      onSettings({
        speed_cap_mps: answer.speed_cap_mps,
        clearance_margin_m: answer.clearance_margin_m,
        door_mode: DOOR_MODES.includes(answer.door_mode) ? answer.door_mode : 'standard',
      })
      setReply('Done. The chair now uses these settings.')
    } catch (err) {
      if (mine === latest.current) setReply(err instanceof Error ? err.message : 'The request failed. Nothing was changed.')
    }
  }
  const speech = useSpeech(ask, setReply)

  return (
    <div className="rounded-3xl bg-white border border-[#14201B]/10 p-6 space-y-4">
      <h2 className="text-lg font-bold">Tell the chair how to drive</h2>
      <form
        className="flex flex-wrap gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          ask(text)
        }}
      >
        <input
          aria-label="Request" value={text} onChange={(e) => setText(e.target.value)} maxLength={200}
          placeholder="For example: slow down"
          className="flex-1 min-w-0 min-h-[44px] rounded-xl border border-[#14201B]/15 px-3 text-sm"
        />
        <button type="submit" className="min-h-[44px] px-4 rounded-xl bg-[#17352B] text-white text-sm font-semibold">Apply</button>
        <button
          type="button" onClick={speech.toggle} aria-pressed={speech.listening}
          className={`min-h-[44px] px-4 rounded-xl border text-sm font-semibold ${speech.listening ? 'bg-[#C2410C] text-white border-[#C2410C]' : 'border-[#14201B]/20'}`}
        >
          {speech.listening ? 'Listening…' : 'Speak'}
        </button>
      </form>
      <div className="flex flex-wrap gap-2">
        {EXAMPLES.map((example) => (
          <button
            key={example} type="button" onClick={() => (example === 'Stop' ? onStop() : ask(example))}
            className="min-h-[44px] px-3 rounded-full bg-[#F4F2EC] text-sm"
          >
            {example}
          </button>
        ))}
      </div>
      {reply && <p role="status" className="text-sm font-medium">{reply}</p>}
      <dl className="grid grid-cols-3 gap-3 text-sm">
        <div><dt className="text-[#5B6B63]">Speed limit</dt><dd className="font-mono">{settings.speed_cap_mps.toFixed(1)} m/s</dd></div>
        <div><dt className="text-[#5B6B63]">Room to keep</dt><dd className="font-mono">{(settings.clearance_margin_m * 100).toFixed(0)} cm</dd></div>
        <div><dt className="text-[#5B6B63]">Narrow doors</dt><dd>{settings.door_mode === 'standard' ? 'normal' : 'extra slow'}</dd></div>
      </dl>
      <p className="text-xs text-[#5B6B63]">
        {assist ? '' : 'Without the copilot, only the speed limit and Stop have an effect. '}
        The simulator never goes above 0.6 m/s. Room to keep is what the copilot aims for, and doorways can be tighter. The
        safety check cannot be changed by voice, and voice is not an emergency stop. Your browser may send speech to its maker
        to turn it into text, and a request may go to Nebius if you have set that up.
      </p>
    </div>
  )
}
