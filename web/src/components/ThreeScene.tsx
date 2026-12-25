import React, { useMemo } from 'react'
import { Canvas } from '@react-three/fiber'
import { OrbitControls } from '@react-three/drei'
import * as THREE from 'three'
import type { TrajectoryPoint } from '../types'

interface ThreeSceneProps {
  viewMode: 'world' | 'ai'
  doorWidthM: number
  scenarioId: 'doorway_centering' | 'corridor_navigation' | 'table_docking' | 'dynamic_obstacle'
  unassistedPath: TrajectoryPoint[]
  wayloPath: TrajectoryPoint[]
  currentStepIndex: number
  showUnassisted: boolean
  showWaylo: boolean
}

const RoomEnvironment: React.FC<{
  viewMode: 'world' | 'ai'
  doorWidthM: number
  scenarioId: ThreeSceneProps['scenarioId']
  timeS: number
}> = ({ viewMode, doorWidthM, scenarioId, timeS }) => {
  const isAI = viewMode === 'ai'
  const halfDoor = doorWidthM / 2
  const doorY = 4.5
  const wallZ = -doorY

  return (
    <group>
      {/* Floor */}
      <mesh position={[0, -0.01, -4.5]} receiveShadow>
        <planeGeometry args={[14, 16]} />
        <meshStandardMaterial
          color={isAI ? '#0B120E' : '#EAE6DD'}
          roughness={isAI ? 1.0 : 0.8}
          wireframe={isAI}
        />
      </mesh>

      {/* Grid lines */}
      <gridHelper
        args={[16, 32, isAI ? '#1F7A4D' : '#8A9991', isAI ? '#1A3326' : '#D0CBC0']}
        position={[0, 0.005, -4.5]}
      />

      {/* Left Wall Segment */}
      <mesh position={[(-7 - halfDoor) / 2, 0.6, wallZ]} castShadow receiveShadow>
        <boxGeometry args={[7 - halfDoor, 1.2, 0.15]} />
        <meshStandardMaterial
          color={isAI ? '#17352B' : '#FFFFFF'}
          wireframe={isAI}
          roughness={0.6}
        />
      </mesh>

      {/* Right Wall Segment */}
      <mesh position={[(7 + halfDoor) / 2, 0.6, wallZ]} castShadow receiveShadow>
        <boxGeometry args={[7 - halfDoor, 1.2, 0.15]} />
        <meshStandardMaterial
          color={isAI ? '#17352B' : '#FFFFFF'}
          wireframe={isAI}
          roughness={0.6}
        />
      </mesh>

      {/* Door Post Markers (Left & Right) */}
      <mesh position={[-halfDoor, 0.6, wallZ]}>
        <cylinderGeometry args={[0.08, 0.08, 1.25, 16]} />
        <meshStandardMaterial
          color={isAI ? '#E3F26D' : '#17352B'}
          emissive={isAI ? '#E3F26D' : '#000000'}
          emissiveIntensity={isAI ? 0.4 : 0}
        />
      </mesh>
      <mesh position={[halfDoor, 0.6, wallZ]}>
        <cylinderGeometry args={[0.08, 0.08, 1.25, 16]} />
        <meshStandardMaterial
          color={isAI ? '#E3F26D' : '#17352B'}
          emissive={isAI ? '#E3F26D' : '#000000'}
          emissiveIntensity={isAI ? 0.4 : 0}
        />
      </mesh>

      {/* Back Boundary Wall */}
      <mesh position={[0, 0.6, -8.0]}>
        <boxGeometry args={[14, 1.2, 0.15]} />
        <meshStandardMaterial
          color={isAI ? '#17352B' : '#D5D0C5'}
          wireframe={isAI}
        />
      </mesh>

      {scenarioId === 'corridor_navigation' && [-0.76, 0.76].map((x) => (
        <mesh key={x} position={[x, 0.6, -3.0]} castShadow receiveShadow>
          <boxGeometry args={[0.12, 1.2, 3.0]} />
          <meshStandardMaterial color={isAI ? '#17352B' : '#FFFFFF'} wireframe={isAI} />
        </mesh>
      ))}

      {scenarioId === 'table_docking' && (
        <group position={[0, 0, -3.35]}>
          <mesh position={[0, 0.72, 0]} castShadow receiveShadow>
            <boxGeometry args={[1.2, 0.12, 0.2]} />
            <meshStandardMaterial color={isAI ? '#17352B' : '#A47B55'} wireframe={isAI} />
          </mesh>
          {[-0.5, 0.5].map((x) => <mesh key={x} position={[x, 0.35, 0]} castShadow>
            <boxGeometry args={[0.08, 0.7, 0.12]} />
            <meshStandardMaterial color={isAI ? '#17352B' : '#806344'} wireframe={isAI} />
          </mesh>)}
        </group>
      )}

      {scenarioId === 'dynamic_obstacle' && timeS >= 1.5 && (
        <mesh position={[-0.75 + 0.75 * Math.min(1, (timeS - 1.5) / 2) * 2, 0.28, -3.2]} castShadow>
          <sphereGeometry args={[0.24, 20, 14]} />
          <meshStandardMaterial color={isAI ? '#E3F26D' : '#E05A42'} emissive={isAI ? '#68751B' : '#000000'} />
        </mesh>
      )}
    </group>
  )
}

// 3D Path Trail Line
const PathTrail: React.FC<{
  points: TrajectoryPoint[]
  color: string
  dashed?: boolean
}> = ({ points, color, dashed = false }) => {
  const lineObject = useMemo(() => {
    if (!points || points.length < 2) return null
    const pts = points.map((p) => new THREE.Vector3(p.x, 0.06, -p.y))
    const geom = new THREE.BufferGeometry().setFromPoints(pts)
    const mat = dashed
      ? new THREE.LineDashedMaterial({
          color,
          dashSize: 0.2,
          gapSize: 0.15,
          linewidth: 3,
        })
      : new THREE.LineBasicMaterial({ color, linewidth: 3 })
    const line = new THREE.Line(geom, mat)
    if (dashed) line.computeLineDistances()
    return line
  }, [points, color, dashed])

  if (!lineObject) return null

  return <primitive object={lineObject} />
}

// LiDAR Fan Projection
const LidarRays: React.FC<{
  chairPos: [number, number, number]
  headingDeg: number
  viewMode: 'world' | 'ai'
  doorWidthM: number
  scenarioId: ThreeSceneProps['scenarioId']
  timeS: number
}> = ({ chairPos, headingDeg, viewMode, doorWidthM, scenarioId, timeS }) => {
  const segmentsObject = useMemo(() => {
    const pts: THREE.Vector3[] = []
    const baseHeadingRad = (headingDeg * Math.PI) / 180
    const halfDoor = doorWidthM / 2

    // Same scanner as the simulator: 180 degree FOV, mounted 0.40 m ahead of the chair centre.
    // Headings are clockwise from +y (toward the door).
    const currentX = chairPos[0] + 0.4 * Math.sin(baseHeadingRad)
    const currentY = -chairPos[2] + 0.4 * Math.cos(baseHeadingRad)
    for (let i = 0; i <= 60; i += 2) {
      const angleOffset = (-90 + i * 3) * (Math.PI / 180)
      const rayAngle = baseHeadingRad + angleOffset
      const dx = Math.sin(rayAngle)
      const dy = Math.cos(rayAngle)

      let dist = 4.0

      if (dy > 0.05) {
        const tToDoor = (4.5 - currentY) / dy
        if (tToDoor > 0 && tToDoor < dist) {
          const hitX = currentX + tToDoor * dx
          if (Math.abs(hitX) >= halfDoor) {
            dist = tToDoor
          } else {
            const tToBack = (8.0 - currentY) / dy
            dist = Math.min(dist, Math.max(0.5, tToBack))
          }
        }
      }

      const hitVertical = (wallX: number, yMin: number, yMax: number) => {
        if (Math.abs(dx) < 1e-6) return
        const t = (wallX - currentX) / dx
        const y = currentY + t * dy
        if (t > 0 && y >= yMin && y <= yMax) dist = Math.min(dist, t)
      }
      const hitHorizontal = (wallY: number, xMin: number, xMax: number) => {
        if (Math.abs(dy) < 1e-6) return
        const t = (wallY - currentY) / dy
        const x = currentX + t * dx
        if (t > 0 && x >= xMin && x <= xMax) dist = Math.min(dist, t)
      }
      if (scenarioId === 'corridor_navigation') {
        hitVertical(-0.7, 1.5, 4.5)
        hitVertical(0.7, 1.5, 4.5)
      }
      if (scenarioId === 'table_docking') {
        hitHorizontal(3.25, -0.6, 0.6)
        hitHorizontal(3.45, -0.6, 0.6)
        hitVertical(-0.6, 3.25, 3.45)
        hitVertical(0.6, 3.25, 3.45)
      }
      if (scenarioId === 'dynamic_obstacle' && timeS >= 1.5) {
        const obstacleX = -0.75 + 1.5 * Math.min(1, (timeS - 1.5) / 2)
        const relX = currentX - obstacleX
        const relY = currentY - 3.2
        const b = relX * dx + relY * dy
        const c = relX * relX + relY * relY - 0.24 * 0.24
        const discriminant = b * b - c
        if (discriminant >= 0) {
          const t = -b - Math.sqrt(discriminant)
          if (t > 0) dist = Math.min(dist, t)
        }
      }

      const endX = currentX + dist * dx
      const endY = currentY + dist * dy
      pts.push(new THREE.Vector3(currentX, 0.08, -currentY))
      pts.push(new THREE.Vector3(endX, 0.08, -endY))
    }

    const geom = new THREE.BufferGeometry().setFromPoints(pts)
    const mat = new THREE.LineBasicMaterial({
      color: viewMode === 'ai' ? '#E3F26D' : '#1F7A4D',
      transparent: true,
      opacity: viewMode === 'ai' ? 0.75 : 0.35,
    })
    return new THREE.LineSegments(geom, mat)
  }, [chairPos, headingDeg, viewMode, doorWidthM, scenarioId, timeS])

  return <primitive object={segmentsObject} />
}

// Wheelchair 3D Footprint
const WheelchairModel: React.FC<{
  point: TrajectoryPoint
  isWaylo: boolean
  viewMode: 'world' | 'ai'
}> = ({ point, isWaylo, viewMode }) => {
  // phi: clockwise from +y. The model faces -z, which is +y in the simulator.
  const rotY = (point.phi * Math.PI) / 180
  const isAI = viewMode === 'ai'

  return (
    <group position={[point.x, 0.1, -point.y]} rotation={[0, -rotY, 0]}>
      {/* Lower chassis and padded seat */}
      <mesh position={[0, 0.15, 0]} castShadow>
        <boxGeometry args={[0.49, 0.25, 0.85]} />
        <meshStandardMaterial
          color={
            isAI
              ? isWaylo
                ? '#1F7A4D'
                : '#C2410C'
              : isWaylo
              ? '#17352B'
              : '#A33310'
          }
          wireframe={isAI}
          roughness={0.4}
        />
      </mesh>

      <mesh position={[0, 0.30, 0.01]} castShadow>
        <boxGeometry args={[0.52, 0.08, 0.52]} />
        <meshStandardMaterial color={isAI ? '#C7DA70' : '#4E6B5A'} wireframe={isAI} roughness={0.85} />
      </mesh>

      {/* Backrest and head support */}
      <mesh position={[0, 0.54, 0.27]} castShadow>
        <boxGeometry args={[0.55, 0.45, 0.1]} />
        <meshStandardMaterial
          color={isAI ? '#E3F26D' : '#334D41'}
          wireframe={isAI}
        />
      </mesh>
      <mesh position={[0, 0.55, 0.205]} castShadow>
        <boxGeometry args={[0.43, 0.32, 0.055]} />
        <meshStandardMaterial color={isAI ? '#8FA83A' : '#54745E'} wireframe={isAI} roughness={0.9} />
      </mesh>
      <mesh position={[0, 0.84, 0.29]} castShadow>
        <boxGeometry args={[0.30, 0.15, 0.09]} />
        <meshStandardMaterial color={isAI ? '#E3F26D' : '#405E4D'} wireframe={isAI} roughness={0.8} />
      </mesh>

      {/* Armrests with frame supports */}
      {[-1, 1].map((side) => (
        <group key={`armrest-${side}`}>
          <mesh position={[side * 0.30, 0.43, -0.04]} castShadow>
            <boxGeometry args={[0.07, 0.08, 0.55]} />
            <meshStandardMaterial color={isAI ? '#8FA83A' : '#263B30'} wireframe={isAI} />
          </mesh>
          <mesh position={[side * 0.29, 0.31, -0.03]} castShadow>
            <boxGeometry args={[0.035, 0.22, 0.06]} />
            <meshStandardMaterial color={isAI ? '#E3F26D' : '#78867B'} wireframe={isAI} metalness={0.35} />
          </mesh>
        </group>
      ))}

      {/* Rear push handles */}
      {[-1, 1].map((side) => (
        <mesh key={`handle-${side}`} position={[side * 0.21, 0.82, 0.34]} castShadow>
          <cylinderGeometry args={[0.025, 0.025, 0.18, 10]} />
          <meshStandardMaterial color={isAI ? '#E3F26D' : '#263B30'} wireframe={isAI} metalness={0.4} />
        </mesh>
      ))}

      {/* Footrest and front casters */}
      <mesh position={[0, 0.12, -0.49]} castShadow>
        <boxGeometry args={[0.43, 0.045, 0.17]} />
        <meshStandardMaterial color={isAI ? '#8FA83A' : '#66756A'} wireframe={isAI} metalness={0.3} />
      </mesh>
      {[-1, 1].map((side) => (
        <group key={`caster-${side}`} position={[side * 0.23, 0, -0.34]}>
          <mesh position={[0, 0.13, 0]} castShadow>
            <boxGeometry args={[0.035, 0.16, 0.045]} />
            <meshStandardMaterial color={isAI ? '#E3F26D' : '#748078'} wireframe={isAI} metalness={0.35} />
          </mesh>
          <mesh position={[0, 0.065, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
            <cylinderGeometry args={[0.07, 0.07, 0.045, 14]} />
            <meshStandardMaterial color="#202923" roughness={0.95} />
          </mesh>
        </group>
      ))}

      {/* Drive wheels, rims, and hubs */}
      <mesh position={[-0.285, 0.12, 0.1]} rotation={[0, 0, Math.PI / 2]}>
        <cylinderGeometry args={[0.18, 0.18, 0.08, 16]} />
        <meshStandardMaterial color="#14201B" />
      </mesh>
      <mesh position={[0.285, 0.12, 0.1]} rotation={[0, 0, Math.PI / 2]}>
        <cylinderGeometry args={[0.18, 0.18, 0.08, 16]} />
        <meshStandardMaterial color="#14201B" />
      </mesh>
      {[-1, 1].map((side) => (
        <group key={`wheel-detail-${side}`}>
          <mesh position={[side * 0.313, 0.12, 0.1]} rotation={[0, Math.PI / 2, 0]}>
            <torusGeometry args={[0.135, 0.012, 8, 24]} />
            <meshStandardMaterial color={isAI ? '#E3F26D' : '#A8B2A8'} wireframe={isAI} metalness={0.55} />
          </mesh>
          <mesh position={[side * 0.3125, 0.12, 0.1]} rotation={[0, 0, Math.PI / 2]}>
            <cylinderGeometry args={[0.045, 0.045, 0.025, 16]} />
            <meshStandardMaterial color={isAI ? '#E3F26D' : '#89968C'} wireframe={isAI} metalness={0.6} />
          </mesh>
        </group>
      ))}

      {/* Joystick controller on the left armrest */}
      <mesh position={[-0.30, 0.52, -0.25]} castShadow>
        <cylinderGeometry args={[0.012, 0.016, 0.14, 8]} />
        <meshStandardMaterial color={isAI ? '#E3F26D' : '#6D7D71'} wireframe={isAI} metalness={0.35} />
      </mesh>
      <mesh position={[-0.30, 0.60, -0.25]} castShadow>
        <sphereGeometry args={[0.035, 12, 10]} />
        <meshStandardMaterial color={isAI ? '#E3F26D' : '#F26B3A'} emissive={isAI ? '#E3F26D' : '#000000'} emissiveIntensity={isAI ? 0.3 : 0} />
      </mesh>

      {/* Front Heading Pointer */}
      <mesh position={[0, 0.16, -0.45]} rotation={[-Math.PI / 2, 0, 0]}>
        <coneGeometry args={[0.08, 0.2, 12]} />
        <meshStandardMaterial
          color={isWaylo ? '#E3F26D' : '#F26B3A'}
          emissive={isWaylo ? '#E3F26D' : '#F26B3A'}
          emissiveIntensity={0.5}
        />
      </mesh>
    </group>
  )
}

export const ThreeScene: React.FC<ThreeSceneProps> = ({
  viewMode,
  doorWidthM,
  scenarioId,
  unassistedPath = [],
  wayloPath = [],
  currentStepIndex = 0,
  showUnassisted = true,
  showWaylo = true,
}) => {
  const currentWayloPoint =
    wayloPath && wayloPath.length > 0
      ? wayloPath[Math.min(currentStepIndex, wayloPath.length - 1)]
      : { t: 0, x: 0, y: 0, phi: 0, v: 0.8, alpha: 0, risk: 0, clear_left: 0.5, clear_right: 0.5, front_range: 4.5, aeb: false }

  const currentUnassistedPoint =
    unassistedPath && unassistedPath.length > 0
      ? unassistedPath[Math.min(currentStepIndex, unassistedPath.length - 1)]
      : currentWayloPoint

  return (
    <div className="w-full h-full relative">
      <Canvas
        camera={{ position: [0, 8.5, 6.5], fov: 42 }}
        shadows
        role="img" aria-label="3D view of the chair passing the doorway, with and without the copilot"
        className="w-full h-full rounded-2xl"
      >
        <color attach="background" args={[viewMode === 'ai' ? '#090F0C' : '#F8F6F1']} />

        <ambientLight intensity={viewMode === 'ai' ? 0.4 : 0.85} />
        <directionalLight
          position={[6, 12, 4]}
          intensity={viewMode === 'ai' ? 0.3 : 1.2}
          castShadow
          shadow-mapSize-width={1024}
          shadow-mapSize-height={1024}
        />

        <RoomEnvironment viewMode={viewMode} doorWidthM={doorWidthM} scenarioId={scenarioId} timeS={currentWayloPoint.t} />

        {showUnassisted && unassistedPath && unassistedPath.length > 0 && (
          <PathTrail points={unassistedPath} color="#C2410C" dashed={true} />
        )}
        {showWaylo && wayloPath && wayloPath.length > 0 && (
          <PathTrail points={wayloPath} color="#1F7A4D" dashed={false} />
        )}

        {showWaylo && (
          <WheelchairModel
            point={currentWayloPoint}
            isWaylo={true}
            viewMode={viewMode}
          />
        )}
        {showUnassisted && (
          <WheelchairModel
            point={currentUnassistedPoint}
            isWaylo={false}
            viewMode={viewMode}
          />
        )}

        <LidarRays
          chairPos={[currentWayloPoint.x, 0, -currentWayloPoint.y]}
          headingDeg={currentWayloPoint.phi}
          viewMode={viewMode}
          doorWidthM={doorWidthM}
          scenarioId={scenarioId}
          timeS={currentWayloPoint.t}
        />

        <OrbitControls
          enableDamping
          dampingFactor={0.08}
          minDistance={3}
          maxDistance={18}
          maxPolarAngle={Math.PI / 2.1}
          target={[0, 0.4, -4.0]}
        />
      </Canvas>
    </div>
  )
}
