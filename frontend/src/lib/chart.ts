export interface Point {
  x: number
  y: number
}

/** SVG path for values in [-1, 1] spread across the width, y=1 at the top. */
export function sentimentLinePath(
  values: (number | null)[],
  width: number,
  height: number,
  padding = 10,
): string {
  const points = values
    .map((value, index) => ({ value, index }))
    .filter((item): item is { value: number; index: number } => item.value !== null && !Number.isNaN(item.value))
  if (points.length === 0) return ''
  const innerW = Math.max(1, width - padding * 2)
  const innerH = Math.max(1, height - padding * 2)
  const x = (index: number) => (values.length === 1 ? width / 2 : padding + (index * innerW) / (values.length - 1))
  const y = (value: number) => padding + ((1 - clamp(value)) / 2) * innerH
  return points
    .map((point, i) => `${i === 0 ? 'M' : 'L'}${x(point.index).toFixed(1)},${y(point.value).toFixed(1)}`)
    .join(' ')
}

export function linePoints(
  values: (number | null)[],
  width: number,
  height: number,
  padding = 10,
): Point[] {
  const innerW = Math.max(1, width - padding * 2)
  const innerH = Math.max(1, height - padding * 2)
  const out: Point[] = []
  values.forEach((value, index) => {
    if (value === null || Number.isNaN(value)) return
    const x = values.length === 1 ? width / 2 : padding + (index * innerW) / (values.length - 1)
    const y = padding + ((1 - clamp(value)) / 2) * innerH
    out.push({ x, y })
  })
  return out
}

export interface Bar {
  x: number
  y: number
  width: number
  height: number
  index: number
}

export function bars(values: number[], width: number, height: number, gap = 4, padding = 4): Bar[] {
  if (values.length === 0) return []
  const max = Math.max(1, ...values)
  const innerW = Math.max(1, width - padding * 2)
  const innerH = Math.max(1, height - padding * 2)
  const barWidth = Math.max(1, (innerW - gap * (values.length - 1)) / values.length)
  return values.map((value, index) => {
    const h = (Math.max(0, value) / max) * innerH
    return {
      x: padding + index * (barWidth + gap),
      y: padding + innerH - h,
      width: barWidth,
      height: h,
      index,
    }
  })
}

function clamp(value: number): number {
  return Math.max(-1, Math.min(1, value))
}
