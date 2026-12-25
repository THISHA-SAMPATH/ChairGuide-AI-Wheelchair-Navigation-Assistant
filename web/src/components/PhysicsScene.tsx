import React from 'react'
import { Canvas } from '@react-three/fiber'
import { Line, OrbitControls } from '@react-three/drei'
import type { PhysicsFrame, PhysicsSpec } from '../types'

interface PhysicsSceneProps {
  spec: PhysicsSpec | null
  frames: PhysicsFrame[]
  frame: PhysicsFrame | null
  slopeDeg: number
}

const rad = (deg: number) => (deg * Math.PI) / 180

// Drawn from the same dimensions the physics engine used. Simulator (x, y, z) maps to scene (x, z, -y),
// and clockwise headings become negative rotations about the vertical axis.
export const Chair: React.FC<{ spec: PhysicsSpec; frame: PhysicsFrame }> = ({ spec, frame }) => {
  const frameWidth = spec.track - spec.wheel_width - 0.04
  return (
    <group
      position={[frame.x, frame.z, -frame.y]}
      rotation={[rad(frame.pitch_deg), -frame.heading_rad, 0, 'YXZ']}
    >
      <mesh position={[0, 0.29, 0.03]} castShadow>
        <boxGeometry args={[frameWidth, 0.22, spec.length - 0.24]} />
        <meshStandardMaterial color="#17352B" roughness={0.5} />
      </mesh>
      <mesh position={[0, 0.45, 0.02]} castShadow>
        <boxGeometry args={[frameWidth, 0.08, 0.46]} />
        <meshStandardMaterial color="#4E6B5A" roughness={0.9} />
      </mesh>
      <mesh position={[0, 0.75, 0.27]} castShadow>
        <boxGeometry args={[frameWidth, 0.6, 0.07]} />
        <meshStandardMaterial color="#334D41" roughness={0.9} />
      </mesh>
      {/* Seated user, simplified */}
      <mesh position={[0, 0.76, 0.08]} castShadow>
        <capsuleGeometry args={[0.15, 0.32, 6, 16]} />
        <meshStandardMaterial color="#C98B5E" roughness={0.9} />
      </mesh>
      <mesh position={[0, 1.2, 0.08]} castShadow>
        <sphereGeometry args={[0.11, 20, 16]} />
        <meshStandardMaterial color="#C98B5E" roughness={0.9} />
      </mesh>
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh
            position={[(side * spec.track) / 2, spec.wheel_radius, -spec.axle_offset]}
            rotation={[0, 0, Math.PI / 2]}
            castShadow
          >
            <cylinderGeometry args={[spec.wheel_radius, spec.wheel_radius, spec.wheel_width, 28]} />
            <meshStandardMaterial color="#14201B" roughness={0.9} />
          </mesh>
          <group
            position={[side * spec.caster_x, 0, -spec.caster_y]}
            rotation={[0, -rad(side < 0 ? frame.caster_left_deg : frame.caster_right_deg), 0]}
          >
            <mesh position={[0, 0.17, 0]}>
              <boxGeometry args={[0.03, 0.08, 0.05]} />
              <meshStandardMaterial color="#8A9991" metalness={0.4} />
            </mesh>
            <mesh position={[0, spec.caster_radius, spec.caster_trail]} rotation={[0, 0, Math.PI / 2]} castShadow>
              <cylinderGeometry args={[spec.caster_radius, spec.caster_radius, 0.036, 20]} />
              <meshStandardMaterial color="#F26B3A" roughness={0.8} />
            </mesh>
          </group>
        </group>
      ))}
    </group>
  )
}

export const PhysicsScene: React.FC<PhysicsSceneProps> = ({ spec, frames, frame, slopeDeg }) => (
  <Canvas camera={{ position: [3.6, 2.8, 3.2], fov: 42 }} shadows role="img" aria-label="3D view of the wheelchair and its path" className="w-full h-full rounded-2xl">
    <color attach="background" args={['#F8F6F1']} />
    <ambientLight intensity={0.9} />
    <directionalLight position={[4, 8, 3]} intensity={1.4} castShadow />
    <group rotation={[rad(slopeDeg), 0, 0]}>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.005, 0]} receiveShadow>
        <planeGeometry args={[14, 14]} />
        <meshStandardMaterial color="#EAE6DD" roughness={0.9} />
      </mesh>
      <gridHelper args={[14, 28, '#8A9991', '#D0CBC0']} />
      {frames.length > 1 && (
        <Line points={frames.map((f) => [f.x, 0.01, -f.y] as [number, number, number])} color="#1F7A4D" lineWidth={3} />
      )}
      {spec && frame && <Chair spec={spec} frame={frame} />}
    </group>
    <OrbitControls target={[0.6, 0.4, -1.2]} minDistance={2} maxDistance={14} maxPolarAngle={Math.PI / 2.1} />
  </Canvas>
)
