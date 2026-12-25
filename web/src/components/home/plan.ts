import type { Home, HomeChange, HomeDoor, HomeWall, Point } from '../../types'

/** What is selected in the editor. Doors are found by their wall and position in it. */
export type Pick =
  | { kind: 'start' }
  | { kind: 'wall' | 'furniture' | 'place'; i: number }
  | { kind: 'door'; i: number; d: number }

export type Tool = 'select' | 'wall' | 'door' | 'furniture' | 'place'

export const snap = (value: number, step = 0.05) => Math.round(Math.round(value / step) * step * 1000) / 1000
export const wallLength = (w: HomeWall) => Math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1])
export const alongWall = (w: HomeWall, d: number): Point => {
  const f = d / (wallLength(w) || 1)
  return [w.start[0] + f * (w.end[0] - w.start[0]), w.start[1] + f * (w.end[1] - w.start[1])]
}

export function extent(home: Home): [number, number, number, number] {
  const xs = home.walls.flatMap((w) => [w.start[0], w.end[0]])
  const ys = home.walls.flatMap((w) => [w.start[1], w.end[1]])
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]
}

export function freshName(home: Home, base: string): string {
  const taken = new Set([
    ...home.walls.map((w) => w.name), ...home.walls.flatMap((w) => w.doors.map((d) => d.name)),
    ...home.furniture.map((f) => f.name), ...home.places.map((p) => p.name),
  ])
  if (!taken.has(base)) return base
  let n = 2
  while (taken.has(`${base} ${n}`)) n += 1
  return `${base} ${n}`
}

export const FURNITURE: Record<string, { size: Point; height: number; movable: boolean }> = {
  sofa: { size: [2, 0.9], height: 0.8, movable: true },
  table: { size: [1.2, 0.8], height: 0.75, movable: true },
  chair: { size: [0.5, 0.5], height: 0.9, movable: true },
  bed: { size: [1.6, 2], height: 0.55, movable: true },
  wardrobe: { size: [1.2, 0.6], height: 2, movable: true },
  toilet: { size: [0.45, 0.6], height: 0.45, movable: false },
  basin: { size: [0.55, 0.45], height: 0.85, movable: false },
  'kitchen units': { size: [1.8, 0.6], height: 0.9, movable: false },
  other: { size: [0.6, 0.6], height: 0.8, movable: true },
}

export const addFurniture = (home: Home, type: string, at: Point): Home => ({
  ...home,
  furniture: [...home.furniture, { name: freshName(home, type === 'other' ? 'item' : type), center: at, ...FURNITURE[type] }],
})

export const addPlace = (home: Home, at: Point): Home => ({
  ...home, places: [...home.places, { name: freshName(home, 'place'), at }],
})

export const addWall = (home: Home, start: Point, end: Point): Home => ({
  ...home, walls: [...home.walls, { name: freshName(home, 'wall'), start, end, doors: [] }],
})

/** Adds an 80 cm door around a point on a wall, or returns null if there is no room for one. */
export function addDoor(home: Home, i: number, around: number, width = 0.8): Home | null {
  const wall = home.walls[i]
  const at = snap(Math.max(0, Math.min(wallLength(wall) - width, around - width / 2)))
  const door: HomeDoor = { name: freshName(home, 'door'), at, width, step_m: 0 }
  const clash = wall.doors.some((d) => at < d.at + d.width && d.at < at + width)
  if (clash || at < 0 || at + width > wallLength(wall) + 1e-6) return null
  return { ...home, walls: home.walls.map((w, k) => (k === i ? { ...w, doors: [...w.doors, door] } : w)) }
}

const replaceAt = <T,>(list: T[], i: number, change: Partial<T>) => list.map((x, k) => (k === i ? { ...x, ...change } : x))

/** A copy of the plan with some fields of one item changed. */
export function update(home: Home, pick: Pick, change: Record<string, unknown>): Home {
  switch (pick.kind) {
    case 'start':
      return { ...home, start: (change.at as Point) ?? home.start }
    case 'wall':
      return { ...home, walls: replaceAt(home.walls, pick.i, change) }
    case 'furniture':
      return { ...home, furniture: replaceAt(home.furniture, pick.i, change) }
    case 'place':
      return { ...home, places: replaceAt(home.places, pick.i, change) }
    case 'door':
      return { ...home, walls: replaceAt(home.walls, pick.i, { doors: replaceAt(home.walls[pick.i].doors, pick.d, change) }) }
  }
}

export function remove(home: Home, pick: Pick): Home {
  const without = <T,>(list: T[], i: number) => list.filter((_, k) => k !== i)
  switch (pick.kind) {
    case 'start':
      return home
    case 'wall':
      return { ...home, walls: without(home.walls, pick.i) }
    case 'furniture':
      return { ...home, furniture: without(home.furniture, pick.i) }
    case 'place':
      return { ...home, places: without(home.places, pick.i) }
    case 'door':
      return { ...home, walls: replaceAt(home.walls, pick.i, { doors: without(home.walls[pick.i].doors, pick.d) }) }
  }
}

/** Moves an item so that its middle is at a point. Doors slide along their wall; walls keep their place. */
export function moveTo(home: Home, pick: Pick, to: Point): Home {
  const at: Point = [snap(to[0]), snap(to[1])]
  if (pick.kind === 'furniture') return update(home, pick, { center: at })
  if (pick.kind === 'place' || pick.kind === 'start') return update(home, pick, { at })
  if (pick.kind === 'door') {
    const wall = home.walls[pick.i]
    const door = wall.doors[pick.d]
    return update(home, pick, { at: snap(Math.max(0, Math.min(wallLength(wall) - door.width, project(wall, to) - door.width / 2))) })
  }
  return home
}

/** Distance along a wall of the point nearest to p. */
export function project(w: HomeWall, p: Point): number {
  const n = wallLength(w) || 1
  const d = ((p[0] - w.start[0]) * (w.end[0] - w.start[0]) + (p[1] - w.start[1]) * (w.end[1] - w.start[1])) / n
  return Math.max(0, Math.min(n, d))
}

export function middle(home: Home, pick: Pick): Point | null {
  switch (pick.kind) {
    case 'start':
      return home.start
    case 'furniture':
      return home.furniture[pick.i]?.center ?? null
    case 'place':
      return home.places[pick.i]?.at ?? null
    case 'door': {
      const door = home.walls[pick.i]?.doors[pick.d]
      return door ? alongWall(home.walls[pick.i], door.at + door.width / 2) : null
    }
    default:
      return null
  }
}

const cm = (m: number) => `${Math.round(m * 1000) / 10} cm`

export function describeChange(c: HomeChange): string {
  switch (c.kind) {
    case 'widen':
      return `Widen ${c.item} from ${cm(c.from_m)} to ${cm(c.to_m)}`
    case 'ramp':
      return `Remove the ${cm(c.from_m)} step at ${c.item}, or add a threshold ramp`
    case 'remove':
      return `Take out ${c.item}, or find it another place`
    case 'move': {
      const parts = [
        c.right_m && `${cm(Math.abs(c.right_m))} ${c.right_m > 0 ? 'right' : 'left'}`,
        c.up_m && `${cm(Math.abs(c.up_m))} ${c.up_m > 0 ? 'up' : 'down'}`,
      ].filter(Boolean)
      return `Move ${c.item} ${parts.join(' and ')} on the plan`
    }
  }
}
