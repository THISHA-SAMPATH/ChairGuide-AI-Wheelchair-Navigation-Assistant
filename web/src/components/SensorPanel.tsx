import React, { useEffect, useRef } from 'react'
import type { SensorReading, WorldSensors } from '../types'

const cm = (m: number | null) => (m === null ? 'not measured' : `${(m * 100).toFixed(1)} cm`)

const DepthPicture: React.FC<{ depth: string; columns: number; rows: number }> = ({ depth, columns, rows }) => {
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const ctx = canvas.current?.getContext('2d')
    if (!ctx) return
    const bytes = atob(depth)
    const image = ctx.createImageData(columns, rows)
    for (let row = 0; row < rows; row++) {
      for (let col = 0; col < columns; col++) {
        const value = bytes.charCodeAt((rows - 1 - row) * columns + col) // rows arrive bottom first
        const near = 1 - value / 255
        // No reading is black; otherwise near is orange and far is dark green
        const rgb = value === 0 ? [0, 0, 0] : [30 + 212 * near, 60 + 60 * near, 55 + 10 * near]
        image.data.set([...rgb, 255], (row * columns + col) * 4)
      }
    }
    ctx.putImageData(image, 0, 0)
  }, [depth, columns, rows])
  return (
    <canvas
      ref={canvas} width={columns} height={rows} role="img" aria-label="Depth camera view"
      className="w-full rounded-xl" style={{ imageRendering: 'pixelated' }}
    />
  )
}

const Status: React.FC<{ name: string; problems: string[] }> = ({ name, problems }) => (
  <p className="flex justify-between gap-3">
    <span>{name}</span>
    <span className={`font-semibold ${problems.length ? 'text-[#C2410C]' : 'text-[#1F7A4D]'}`}>
      {problems.length ? `Problem: ${problems.join(', ')}` : 'Working'}
    </span>
  </p>
)

export const SensorPanel: React.FC<{ sensors: WorldSensors; reading: SensorReading }> = ({ sensors, reading }) => (
  <div className="grid md:grid-cols-2 gap-6 rounded-3xl bg-white border border-[#14201B]/10 p-6">
    <div className="space-y-3 text-sm">
      <h2 className="text-xl font-bold">What the sensors see</h2>
      <DepthPicture depth={reading.depth} columns={sensors.depth_picture.columns} rows={sensors.depth_picture.rows} />
      <p className="text-xs text-[#5B6B63]">
        Depth camera: orange is near, green is far, black is no reading. LiDAR points are the orange dots in the 3D view.
      </p>
      <Status name="LiDAR" problems={reading.problems.lidar} />
      <Status name="Depth camera" problems={reading.problems.camera} />
      {reading.problems.left && reading.problems.right && (
        <Status name="Side scanners" problems={[...new Set([...reading.problems.left, ...reading.problems.right])]} />
      )}
    </div>
    <div className="space-y-3">
      <h2 className="text-xl font-bold">Door widths over the whole run</h2>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Scrollable table">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-[#14201B]/15 text-[#5B6B63]">
              <th className="py-2 pr-3">Opening</th>
              <th className="py-2 pr-3">True</th>
              <th className="py-2 pr-3">LiDAR</th>
              <th className="py-2">Camera</th>
            </tr>
          </thead>
          <tbody>
            {sensors.doors.map((d) => (
              <tr key={d.name} className="border-b border-[#14201B]/5">
                <td className="py-2 pr-3">{d.name}</td>
                <td className="py-2 pr-3 font-mono">{cm(d.true_width)}</td>
                <td className="py-2 pr-3 font-mono">{cm(d.lidar_width)}</td>
                <td className="py-2 font-mono">{cm(d.camera_width)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-[#5B6B63]">
        "Not measured" means the opening was never in clear view. Both sensors look forward only and see straight through
        glass.
      </p>
    </div>
  </div>
)
