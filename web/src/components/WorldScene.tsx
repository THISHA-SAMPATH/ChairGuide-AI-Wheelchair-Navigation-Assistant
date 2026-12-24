import React from 'react'
import { Canvas } from '@react-three/fiber'
import { Line, OrbitControls } from '@react-three/drei'
import type { Point, PhysicsSpec, SensorReading, World, WorldFrame } from '../types'
import { Chair } from './PhysicsScene'

interface WorldSceneProps {
  world: World
  spec: PhysicsSpec | null
  frames: WorldFrame[]
  frame: WorldFrame | null
  reading: SensorReading | null
}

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

export const WorldScene: React.FC<WorldSceneProps> = ({ world, spec, frames, frame, reading }) => {
  const [x0, y0, x1, y1] = world.bounds
  const cx = (x0 + x1) / 2
  const cy = (y0 + y1) / 2
  const span = Math.max(x1 - x0, y1 - y0)
  const path = frames.map((f) => [f.x, f.z + 0.02, -f.y] as [number, number, number])

  return (
    <Canvas
      key={world.id}
      camera={{ position: [cx + span * 0.35, span * 1.05, -cy + span * 0.85], fov: 42 }}
      shadows
      className="w-full h-full rounded-2xl"
    >
      <color attach="background" args={['#F8F6F1']} />
      <ambientLight intensity={0.9} />
      <directionalLight position={[cx + 4, 9, -cy + 4]} target-position={[cx, 0, -cy]} intensity={1.3} castShadow>
        <orthographicCamera attach="shadow-camera" args={[-span, span, span, -span, 0.1, 40]} />
      </directionalLight>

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
      {frame && reading?.lidar.map(([x, y], i) => (
        <mesh key={i} position={[x, frame.z + 0.45, -y]}>
          <sphereGeometry args={[0.035, 6, 6]} />
          <meshBasicMaterial color="#D9480F" />
        </mesh>
      ))}
      {path.length > 1 && <Line points={path} color="#1F7A4D" lineWidth={3} />}
      {spec && frame && <Chair spec={spec} frame={frame} />}
      <OrbitControls target={[cx, 0.2, -cy]} minDistance={2} maxDistance={22} maxPolarAngle={Math.PI / 2.1} />
    </Canvas>
  )
}
