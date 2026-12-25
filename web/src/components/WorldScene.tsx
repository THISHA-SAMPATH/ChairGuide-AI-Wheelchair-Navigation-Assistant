import React from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import { Line, OrbitControls } from '@react-three/drei'
import type { Point, PhysicsSpec, SensorReading, World, WorldFrame } from '../types'
import { Chair } from './PhysicsScene'

interface WorldSceneProps {
  world: World
  spec: PhysicsSpec | null
  frames: WorldFrame[]
  frame: WorldFrame | null
  reading: Pick<SensorReading, 'lidar' | 'sides' | 'plan' | 'people'> | null
  goal?: Point
  chase?: boolean // look over the driver's shoulder
  onPickFloor?: (point: Point) => void
}

/** Height of a raised floor, such as a porch, at a point. */
const floorHeight = (world: World, [x, y]: Point) =>
  Math.max(0, ...world.boxes
    .filter((b) => b.drivable && Math.abs(x - b.center[0]) <= b.size[0] / 2 && Math.abs(y - b.center[1]) <= b.size[1] / 2)
    .map((b) => b.base + b.size[2]))

const WALL_VIEW_HEIGHT = 0.9 // walls are 2.4 m in the physics; drawn low so you can see inside

// Simulator (x, y, z) maps to scene (x, z, -y).
const WallPart: React.FC<{ a: Point; b: Point }> = ({ a, b }) => (
  <mesh
    position={[(a[0] + b[0]) / 2, WALL_VIEW_HEIGHT / 2, -(a[1] + b[1]) / 2]}
    rotation={[0, Math.atan2(b[1] - a[1], b[0] - a[0]), 0]}
    castShadow receiveShadow
  >
    <boxGeometry args={[Math.hypot(b[0] - a[0], b[1] - a[1]), WALL_VIEW_HEIGHT, 0.1]} />
    <meshStandardMaterial color="#C9D3CC" roughness={0.8} />
  </mesh>
)

/** Smoothly follows the chair from behind. */
const ChaseCamera: React.FC<{ frame: WorldFrame }> = ({ frame }) => {
  useFrame(({ camera }, seconds) => {
    const ahead = [Math.sin(frame.heading_rad), Math.cos(frame.heading_rad)]
    const k = 1 - Math.exp(-4 * seconds)
    const target = [frame.x - 2.2 * ahead[0], frame.z + 2.3, -(frame.y - 2.2 * ahead[1])]
    camera.position.set(
      camera.position.x + k * (target[0] - camera.position.x),
      camera.position.y + k * (target[1] - camera.position.y),
      camera.position.z + k * (target[2] - camera.position.z),
    )
    camera.lookAt(frame.x + 0.8 * ahead[0], frame.z + 0.6, -(frame.y + 0.8 * ahead[1]))
  })
  return null
}

export const WorldScene: React.FC<WorldSceneProps> = ({ world, spec, frames, frame, reading, goal, chase, onPickFloor }) => {
  const [x0, y0, x1, y1] = world.bounds
  const cx = (x0 + x1) / 2
  const cy = (y0 + y1) / 2
  const span = Math.max(x1 - x0, y1 - y0)
  const path = frames.map((f) => [f.x, f.z + 0.02, -f.y] as [number, number, number])

  return (
    <Canvas
      key={`${world.id}${chase ? ' chase' : ''}`}
      camera={{ position: [cx + span * 0.35, span * 1.05, -cy + span * 0.85], fov: 42 }}
      shadows
      frameloop={chase ? 'always' : 'demand'} // redraw only when something changes, to spare the battery
      role="img" aria-label={`3D view of ${world.label}. ${frame ? `The chair is at ${frame.x.toFixed(1)}, ${frame.y.toFixed(1)} metres.` : ''}`}
      className="w-full h-full rounded-2xl"
    >
      <color attach="background" args={['#F8F6F1']} />
      <ambientLight intensity={0.9} />
      <directionalLight position={[cx + 4, 9, -cy + 4]} target-position={[cx, 0, -cy]} intensity={1.3} castShadow>
        <orthographicCamera attach="shadow-camera" args={[-span, span, span, -span, 0.1, 40]} />
      </directionalLight>

      {goal && (
        <mesh position={[goal[0], 0.03 + floorHeight(world, goal), -goal[1]]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[0.18, 0.3, 40]} />
          <meshBasicMaterial color="#1F7A4D" />
        </mesh>
      )}
      <group onClick={onPickFloor && ((e) => {
        e.stopPropagation()
        onPickFloor([e.point.x, -e.point.z])
      })}>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[cx, -0.005, -cy]} receiveShadow>
        <planeGeometry args={[x1 - x0 + 1, y1 - y0 + 1]} />
        <meshStandardMaterial color="#EAE6DD" roughness={0.9} />
      </mesh>
      {world.wall_parts.map(([a, b], i) => <WallPart key={i} a={a} b={b} />)}
      {world.boxes.map((b) => (
        <mesh key={b.name} position={[b.center[0], b.base + b.size[2] / 2, -b.center[1]]} castShadow receiveShadow>
          <boxGeometry args={[b.size[0], b.size[2], b.size[1]]} />
          <meshStandardMaterial
            color={b.glass ? '#8FC7D9' : b.drivable ? '#DAD3C3' : '#A47B55'}
            roughness={b.glass ? 0.1 : 0.85} transparent={b.glass} opacity={b.glass ? 0.4 : 1}
          />
        </mesh>
      ))}
      {world.ramps.map((r) => {
        const run = Math.hypot(r.end[0] - r.start[0], r.end[1] - r.start[1])
        return (
          <group
            key={r.name}
            position={[(r.start[0] + r.end[0]) / 2, r.rise / 2, -(r.start[1] + r.end[1]) / 2]}
            rotation={[0, Math.atan2(r.end[1] - r.start[1], r.end[0] - r.start[0]), Math.atan2(r.rise, run), 'YXZ']}
          >
            <mesh position={[0, -0.05, 0]} castShadow receiveShadow>
              <boxGeometry args={[Math.hypot(run, r.rise), 0.1, r.width]} />
              <meshStandardMaterial color="#B9C7A0" roughness={0.9} />
            </mesh>
          </group>
        )
      })}
      </group>
      {frame?.people.map(([x, y], i) => (
        <group key={world.people[i].name} position={[x, 0, -y]}>
          <mesh position={[0, 0.72, 0]} castShadow>
            <capsuleGeometry args={[0.2, 1.0, 6, 16]} />
            <meshStandardMaterial color="#3E6FA3" roughness={0.8} />
          </mesh>
          <mesh position={[0, 1.56, 0]} castShadow>
            <sphereGeometry args={[0.13, 20, 16]} />
            <meshStandardMaterial color="#8D5A3B" roughness={0.9} />
          </mesh>
        </group>
      ))}
      {frame && reading && [...reading.lidar, ...(reading.sides ?? [])].map(([x, y], i) => (
        <mesh key={i} position={[x, frame.z + 0.45, -y]}>
          <sphereGeometry args={[0.035, 6, 6]} />
          <meshBasicMaterial color="#D9480F" />
        </mesh>
      ))}
      {frame && reading?.plan && reading.plan.length > 1 && (
        <Line points={reading.plan.map(([x, y]) => [x, frame.z + 0.04, -y])} color="#2563EB" lineWidth={4} dashed dashSize={0.12} gapSize={0.08} />
      )}
      {frame && reading?.people?.map(([x, y, vx, vy], i) => (
        <group key={i}>
          <mesh position={[x, 0.03, -y]} rotation={[-Math.PI / 2, 0, 0]}>
            <ringGeometry args={[0.32, 0.4, 32]} />
            <meshBasicMaterial color="#C2410C" />
          </mesh>
          <Line points={[[x, 0.05, -y], [x + vx, 0.05, -(y + vy)]]} color="#C2410C" lineWidth={3} />
        </group>
      ))}
      {path.length > 1 && <Line points={path} color="#1F7A4D" lineWidth={3} />}
      {spec && frame && <Chair spec={spec} frame={frame} />}
      {chase && frame ? <ChaseCamera frame={frame} /> : <OrbitControls target={[cx, 0.2, -cy]} minDistance={2} maxDistance={22} maxPolarAngle={Math.PI / 2.1} />}
    </Canvas>
  )
}
