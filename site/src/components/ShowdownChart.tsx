import { useEffect, useRef } from 'react'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import { COLORS, short, valueAt, type Run } from '../lib/showdown'
import type { Measure } from '../queries'

const HEIGHT = 300
const INK = '#000000'
const GRID = '#cccccc'
const FONT = '11px Verdana, Tahoma, Geneva, sans-serif'

/**
 * Films' running totals by week from their first chart, one stepped line each in its own colour,
 * on the plain white chart RankChart uses. Hovering shows each film's total that week. It's a
 * picture of the table under it, so it's hidden from screen readers.
 */
export default function ShowdownChart({ runs, measure }: { runs: Run[]; measure: Measure }) {
  const box = useRef<HTMLDivElement>(null)
  const tip = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const el = box.current
    const tipEl = tip.current
    if (!el || !tipEl || runs.length === 0) return
    const weeks = [...new Set(runs.flatMap((r) => r.points.map((p) => p.week)))].sort((a, b) => a - b)
    const xs = [0, ...weeks]
    // Each line holds its total between changes and stops at its own last chart.
    const lines = runs.map((r) => {
      const last = r.points[r.points.length - 1]!.week
      return xs.map((w) => (w === 0 ? 0 : w > last ? null : valueAt(r.points, w)))
    })
    const top = Math.max(...runs.flatMap((r) => r.points.map((p) => p.value)))

    const axis: uPlot.Axis = {
      stroke: INK,
      font: FONT,
      grid: { stroke: GRID, width: 1 },
      ticks: { stroke: GRID, width: 1 },
    }
    const opts: uPlot.Options = {
      width: el.clientWidth,
      height: HEIGHT,
      scales: { x: { time: false }, y: { range: [0, top * 1.05] } },
      axes: [
        { ...axis, values: (_u, vals) => vals.map((v) => (v == null ? '' : `wk ${Math.round(v)}`)) },
        { ...axis, size: 64, values: (_u, vals) => vals.map((v) => (v == null ? '' : short(measure, v))) },
      ],
      series: [
        {},
        ...runs.map((r, i) => ({
          label: r.title,
          stroke: COLORS[i % COLORS.length],
          width: 2,
          paths: uPlot.paths.stepped!({ align: 1 }),
          points: { show: false },
          spanGaps: false,
        })),
      ],
      legend: { show: false },
      cursor: { drag: { x: false, y: false }, points: { show: false }, y: false },
      hooks: {
        setCursor: [
          (u) => {
            const left = u.cursor.left ?? -1
            if (left < 0) {
              tipEl.hidden = true
              return
            }
            const week = Math.max(1, Math.floor(u.posToVal(left, 'x')))
            tipEl.replaceChildren(
              Object.assign(document.createElement('b'), { textContent: `Week ${week}` }),
              ...runs.map((r, i) => {
                const line = document.createElement('div')
                const v = valueAt(r.points, week)
                line.style.color = COLORS[i % COLORS.length]!
                line.textContent = `${r.title}: ${v === null ? '–' : short(measure, v)}`
                return line
              }),
            )
            tipEl.hidden = false
            const x = u.over.offsetLeft + left
            tipEl.style.left = `${Math.max(2, Math.min(x + 10, el.clientWidth - tipEl.offsetWidth - 2))}px`
            tipEl.style.top = `${u.over.offsetTop + 6}px`
          },
        ],
      },
    }
    const u = new uPlot(opts, [xs, ...lines], el)
    const ro = new ResizeObserver(() => u.setSize({ width: el.clientWidth, height: HEIGHT }))
    ro.observe(el)
    return () => {
      ro.disconnect()
      u.destroy()
    }
  }, [runs, measure])

  return (
    <div className="chart-box" aria-hidden="true">
      <div ref={box} className="relative" />
      <div ref={tip} className="chart-tip" hidden />
    </div>
  )
}
