import React, { useRef, useState } from 'react'
import type { Home, HomeReport, Point } from '../../types'
import { addDoor, addFurniture, addPlace, addWall, alongWall, extent, middle, moveTo, project, remove, snap, wallLength, type Pick, type Tool } from './plan'

const MARGIN = 1.6
const DOOR_COLOUR = { easy: '#1F7A4D', tight: '#B7791F', narrow: '#C2410C', step: '#C2410C' }
const PLACE_COLOUR = { easy: '#1F7A4D', tight: '#B7791F', blocked: '#C2410C' }
const PLACE_MARK = { easy: '✓', tight: '!', blocked: '✕' }

interface PlanEditorProps {
  home: Home
  report: HomeReport | null
  tool: Tool
  furnitureType: string
  selected: Pick | null
  shownPlace: string | null
  chairWidth: number
  onSelect: (pick: Pick | null) => void
  onRemember: () => void // called once before a change, for undo
  onChange: (home: Home) => void
}

const same = (a: Pick | null, b: Pick) => a !== null && JSON.stringify(a) === JSON.stringify(b)

/** The home plan seen from above. Everything here can also be done with the list and number fields beside it. */
export const PlanEditor: React.FC<PlanEditorProps> = ({
  home, report, tool, furnitureType, selected, shownPlace, chairWidth, onSelect, onRemember, onChange,
}) => {
  const svg = useRef<SVGSVGElement>(null)
  const drag = useRef<{ pick: Pick; offset: Point; moved: boolean } | null>(null)
  const [ghost, setGhost] = useState<{ start: Point; end: Point } | null>(null)
  // The view stays still while something is dragged, because only walls set the size
  const [x0, y0, x1, y1] = extent(home)
  const X = (x: number) => x
  const Y = (y: number) => y0 + y1 - y // up on the plan is up on the screen

  const point = (e: React.PointerEvent): Point => {
    const matrix = svg.current?.getScreenCTM?.()
    if (!matrix) return [0, 0]
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse())
    return [p.x, y0 + y1 - p.y]
  }

  const down = (e: React.PointerEvent, pick: Pick | null) => {
    if (e.button !== 0) return
    e.stopPropagation()
    const p = point(e)
    const at: Point = [snap(p[0]), snap(p[1])]
    if (tool === 'wall') {
      svg.current?.setPointerCapture(e.pointerId)
      const start: Point = [snap(p[0], 0.1), snap(p[1], 0.1)]
      setGhost({ start, end: start })
    } else if (tool === 'door') {
      if (pick?.kind !== 'wall') return
      const next = addDoor(home, pick.i, project(home.walls[pick.i], p))
      if (!next) return
      onRemember()
      onChange(next)
      onSelect({ kind: 'door', i: pick.i, d: next.walls[pick.i].doors.length - 1 })
    } else if (tool === 'furniture') {
      onRemember()
      onChange(addFurniture(home, furnitureType, at))
      onSelect({ kind: 'furniture', i: home.furniture.length })
    } else if (tool === 'place') {
      onRemember()
      onChange(addPlace(home, at))
      onSelect({ kind: 'place', i: home.places.length })
    } else {
      onSelect(pick)
      const centre = pick && middle(home, pick)
      if (pick && centre) {
        svg.current?.setPointerCapture(e.pointerId)
        drag.current = { pick, offset: [centre[0] - p[0], centre[1] - p[1]], moved: false }
      }
    }
  }

  const move = (e: React.PointerEvent) => {
    const p = point(e)
    if (ghost) {
      const dx = p[0] - ghost.start[0]
      const dy = p[1] - ghost.start[1]
      const end: Point = Math.abs(dx) > Math.abs(dy) ? [snap(p[0], 0.1), ghost.start[1]] : [ghost.start[0], snap(p[1], 0.1)]
      setGhost({ ...ghost, end })
    } else if (drag.current) {
      const { pick, offset, moved } = drag.current
      const next = moveTo(home, pick, [p[0] + offset[0], p[1] + offset[1]])
      if (JSON.stringify(next) === JSON.stringify(home)) return
      if (!moved) onRemember()
      drag.current.moved = true
      onChange(next)
    }
  }

  const up = () => {
    drag.current = null
    if (!ghost) return
    if (Math.hypot(ghost.end[0] - ghost.start[0], ghost.end[1] - ghost.start[1]) >= 0.3) {
      onRemember()
      onChange(addWall(home, ghost.start, ghost.end))
      onSelect({ kind: 'wall', i: home.walls.length })
    }
    setGhost(null)
  }

  const key = (e: React.KeyboardEvent) => {
    if (!selected) return
    const steps: Record<string, Point> = { ArrowLeft: [-0.05, 0], ArrowRight: [0.05, 0], ArrowUp: [0, 0.05], ArrowDown: [0, -0.05] }
    const centre = middle(home, selected)
    if (steps[e.key] && centre) {
      e.preventDefault()
      onRemember()
      onChange(moveTo(home, selected, [centre[0] + steps[e.key][0], centre[1] + steps[e.key][1]]))
    } else if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault()
      onRemember()
      onChange(remove(home, selected))
      onSelect(null)
    }
  }

  const route = report?.places.find((p) => p.name === shownPlace)?.route ?? []
  const doorResult = (name: string) => report?.doors.find((d) => d.name === name)?.result
  const outline = (on: boolean) => (on ? { stroke: '#2563EB', strokeWidth: 0.05 } : {})
  const label = { fontSize: 0.2, textAnchor: 'middle' as const, dominantBaseline: 'middle' as const, pointerEvents: 'none' as const }

  return (
    <svg
      ref={svg} role="group" aria-label="Home plan. Select an item, then use the arrow keys to move it or Delete to remove it."
      tabIndex={0} onKeyDown={key}
      viewBox={`${x0 - MARGIN} ${y0 - MARGIN} ${x1 - x0 + 2 * MARGIN} ${y1 - y0 + 2 * MARGIN}`}
      className={`w-full max-h-[640px] rounded-2xl bg-[#F8F6F1] touch-none select-none ${tool === 'select' ? '' : 'cursor-crosshair'}`}
      onPointerDown={(e) => down(e, null)} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
    >
      <defs>
        <pattern id="metre" x={x0} y={y0} width={1} height={1} patternUnits="userSpaceOnUse">
          <path d="M1 0H0V1" fill="none" stroke="#14201B" strokeOpacity={0.12} strokeWidth={0.015} />
        </pattern>
      </defs>
      <rect x={x0 - MARGIN} y={y0 - MARGIN} width={x1 - x0 + 2 * MARGIN} height={y1 - y0 + 2 * MARGIN} fill="url(#metre)" />

      {route.length > 1 && (
        <g pointerEvents="none">
          <polyline
            points={route.map(([x, y]) => `${X(x)},${Y(y)}`).join(' ')} fill="none" stroke="#2563EB" strokeOpacity={0.18}
            strokeWidth={chairWidth} strokeLinejoin="round" strokeLinecap="round"
          />
          <polyline points={route.map(([x, y]) => `${X(x)},${Y(y)}`).join(' ')} fill="none" stroke="#2563EB" strokeWidth={0.05} strokeDasharray="0.15 0.1" />
        </g>
      )}

      {home.furniture.map((f, i) => {
        const pick: Pick = { kind: 'furniture', i }
        return (
          <g key={i} onPointerDown={(e) => down(e, pick)} className={tool === 'select' ? 'cursor-move' : ''}>
            <rect
              x={X(f.center[0] - f.size[0] / 2)} y={Y(f.center[1] + f.size[1] / 2)} width={f.size[0]} height={f.size[1]} rx={0.04}
              fill={f.movable ? '#D9B48F' : '#A9B4AD'} {...outline(same(selected, pick))}
            />
            <text // along the longer side, so narrow pieces stay readable
              {...label} fontSize={Math.max(0.12, Math.min(0.2, (1.7 * Math.max(...f.size)) / f.name.length))} fill="#14201B"
              transform={`translate(${X(f.center[0])} ${Y(f.center[1])})${f.size[1] > f.size[0] ? ' rotate(-90)' : ''}`}
            >
              {f.name}
            </text>
          </g>
        )
      })}

      {home.walls.map((w, i) => {
        const pick: Pick = { kind: 'wall', i }
        const on = same(selected, pick)
        return (
          <g key={i}>
            <line
              x1={X(w.start[0])} y1={Y(w.start[1])} x2={X(w.end[0])} y2={Y(w.end[1])} stroke={on ? '#2563EB' : '#17352B'} strokeWidth={0.1}
              onPointerDown={(e) => down(e, pick)}
            />
            <line // a wider invisible line, easier to hit
              x1={X(w.start[0])} y1={Y(w.start[1])} x2={X(w.end[0])} y2={Y(w.end[1])} stroke="transparent" strokeWidth={0.35}
              onPointerDown={(e) => down(e, pick)} className="cursor-pointer"
            />
          </g>
        )
      })}
      {home.walls.flatMap((w, i) => w.doors.map((door, d) => {
        const pick: Pick = { kind: 'door', i, d }
        const a = alongWall(w, door.at)
        const b = alongWall(w, Math.min(door.at + door.width, wallLength(w)))
        const result = doorResult(door.name)
        const upright = a[0] === b[0]
        return (
          <g key={`${i}-${d}`} onPointerDown={(e) => down(e, pick)} className={tool === 'select' ? 'cursor-move' : ''}>
            <line x1={X(a[0])} y1={Y(a[1])} x2={X(b[0])} y2={Y(b[1])} stroke="#F8F6F1" strokeWidth={0.14} />
            <line
              x1={X(a[0])} y1={Y(a[1])} x2={X(b[0])} y2={Y(b[1])} strokeWidth={same(selected, pick) ? 0.12 : 0.05}
              stroke={result ? DOOR_COLOUR[result] : '#5B6B63'} strokeDasharray={door.step_m > 0 ? '0.08 0.05' : undefined}
            />
            <text
              {...label} x={X((a[0] + b[0]) / 2) + (upright ? 0.28 : 0)} y={Y((a[1] + b[1]) / 2) + (upright ? 0 : 0.2)} fontSize={0.17}
              fill={result ? DOOR_COLOUR[result] : '#5B6B63'}
            >
              {Math.round(door.width * 100)}{result === 'narrow' || result === 'step' ? ' ✕' : ''}
            </text>
          </g>
        )
      }))}

      {home.places.map((p, i) => {
        const pick: Pick = { kind: 'place', i }
        const result = report?.places.find((r) => r.name === p.name)?.result
        return (
          <g key={i} onPointerDown={(e) => down(e, pick)} className={tool === 'select' ? 'cursor-move' : ''}>
            <circle cx={X(p.at[0])} cy={Y(p.at[1])} r={0.2} fill={result ? PLACE_COLOUR[result] : '#5B6B63'} {...outline(same(selected, pick))} />
            <text {...label} x={X(p.at[0])} y={Y(p.at[1])} fill="#fff" fontWeight={700}>{result ? PLACE_MARK[result] : '?'}</text>
            <text {...label} x={X(p.at[0])} y={Y(p.at[1]) + 0.34} fill="#14201B" fontSize={0.18}>{p.name}</text>
          </g>
        )
      })}
      <g onPointerDown={(e) => down(e, { kind: 'start' })} className={tool === 'select' ? 'cursor-move' : ''}>
        <circle cx={X(home.start[0])} cy={Y(home.start[1])} r={0.2} fill="#2563EB" {...outline(same(selected, { kind: 'start' }))} />
        <text {...label} x={X(home.start[0])} y={Y(home.start[1]) + 0.34} fill="#14201B" fontSize={0.18}>start</text>
      </g>
      {ghost && (
        <g pointerEvents="none">
          <line x1={X(ghost.start[0])} y1={Y(ghost.start[1])} x2={X(ghost.end[0])} y2={Y(ghost.end[1])} stroke="#2563EB" strokeWidth={0.1} />
          <text {...label} x={X(ghost.end[0])} y={Y(ghost.end[1]) - 0.2} fill="#2563EB">
            {Math.hypot(ghost.end[0] - ghost.start[0], ghost.end[1] - ghost.start[1]).toFixed(1)} m
          </text>
        </g>
      )}
    </svg>
  )
}
