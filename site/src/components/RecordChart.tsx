import { useEffect, useRef } from 'react'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import type { Reign } from '../lib/champions'
import { dayToDate, shortDay } from '../lib/format'
import { short } from '../lib/showdown'
import type { Measure } from '../queries'

const HEIGHT = 300
const INK = '#000000'
const GRID = '#cccccc'
const FONT = '11px Verdana, Tahoma, Geneva, sans-serif'
// the colours the films' stretches take in turn (the Showdown chart's)
const COLORS = ['#cc0000', '#0033cc', '#007a00', '#b35900', '#660099'] as const

const toSec = (day: string) => dayToDate(day).getTime() / 1000

/**
 * The all-time record over time: the #1 film's total on every date, as a plain stepped line on the
 * white chart the other charts use. Each film's stretch on top has its own colour, a square where
 * it took over and its name when there's room. Stretches from a trade paper's lists of rentals,
 * before the weekend charts, are dashed, with a line and a word on each side where the grosses
 * start. Hovering shows who was #1 and the total. It's a picture of the tables under it, so it's
 * hidden from screen readers.
 */
export default function RecordChart({
  reigns,
  end,
  measure,
}: {
  reigns: Reign[]
  /** Carry a reign that's still going on to this day (the latest in the data). */
  end: string | null
  measure: Measure
}) {
  const box = useRef<HTMLDivElement>(null)
  const tip = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const el = box.current
    const tipEl = tip.current
    if (!el || !tipEl || reigns.length === 0) return

    // One x for every point, every reign's end, and the last day.
    const stops = (r: Reign) => (r.until ?? (end && end > r.from ? end : null))
    const xsSet = new Set<number>()
    for (const r of reigns) {
      for (const p of r.points) xsSet.add(toSec(p.day))
      const s = stops(r)
      if (s) xsSet.add(toSec(s))
    }
    const xs = [...xsSet].sort((a, b) => a - b)
    // Each reign is its own series: its totals while it was #1, held to the day it ended.
    const lines = reigns.map((r) => {
      const from = toSec(r.from)
      const stop = stops(r)
      const last = stop ? toSec(stop) : toSec(r.points[r.points.length - 1]!.day)
      let i = 0
      let v: number | null = null
      return xs.map((x) => {
        if (x < from || x > last) return null
        while (i < r.points.length && toSec(r.points[i]!.day) <= x) v = r.points[i++]!.value
        return v
      })
    })
    const top = Math.max(...reigns.flatMap((r) => r.points.map((p) => p.value)))
    const colour = (i: number) => COLORS[i % COLORS.length]!

    const axis: uPlot.Axis = {
      stroke: INK,
      font: FONT,
      grid: { stroke: GRID, width: 1 },
      ticks: { stroke: GRID, width: 1 },
    }
    const opts: uPlot.Options = {
      width: el.clientWidth,
      height: HEIGHT,
      scales: { x: { time: true }, y: { range: [0, top * 1.12] } },
      axes: [axis, { ...axis, size: 64, values: (_u, vals) => vals.map((v) => (v == null ? '' : short(measure, v))) }],
      series: [
        {},
        ...reigns.map((r, i) => ({
          label: r.title,
          stroke: colour(i),
          width: 2,
          paths: uPlot.paths.stepped!({ align: 1 }),
          points: { show: false },
          spanGaps: false,
          ...(r.rental ? { dash: [6 * uPlot.pxRatio, 4 * uPlot.pxRatio] } : {}),
        })),
      ],
      legend: { show: false },
      cursor: { drag: { x: false, y: false }, points: { show: false }, y: false },
      hooks: {
        draw: [
          (u) => {
            const ctx = u.ctx
            const { left, width } = u.bbox
            const s = 3 * uPlot.pxRatio
            const pad = 3 * uPlot.pxRatio
            ctx.save()
            ctx.font = `${11 * uPlot.pxRatio}px Verdana, Tahoma, Geneva, sans-serif`
            ctx.textBaseline = 'bottom'
            ctx.textAlign = 'left'
            // Where the rentals end and the grosses begin: a thin line, a word on each side (the
            // films' names keep clear of the words).
            const reserved: { x0: number; x1: number; y0: number; y1: number }[] = []
            const firstGross = reigns.find((r) => !r.rental)
            if (firstGross && reigns.some((r) => r.rental)) {
              const x = Math.round(u.valToPos(toSec(firstGross.from), 'x', true))
              const { top, height } = u.bbox
              ctx.strokeStyle = INK
              ctx.lineWidth = uPlot.pxRatio
              ctx.beginPath()
              ctx.moveTo(x, top)
              ctx.lineTo(x, top + height)
              ctx.stroke()
              ctx.fillStyle = INK
              const ty = top + 13 * uPlot.pxRatio
              const before = ctx.measureText('Rentals').width
              const after = ctx.measureText('Grosses').width
              ctx.textAlign = 'right'
              ctx.fillText('Rentals', x - pad, ty)
              ctx.textAlign = 'left'
              ctx.fillText('Grosses', x + pad, ty)
              reserved.push({ x0: x - 2 * pad - before, x1: x + 2 * pad + after, y0: ty - 13 * uPlot.pxRatio, y1: ty + 2 })
            }
            // A square where each film took over.
            reigns.forEach((r, i) => {
              const x = u.valToPos(toSec(r.from), 'x', true)
              const y = u.valToPos(r.points[0]!.value, 'y', true)
              ctx.fillStyle = colour(i)
              ctx.fillRect(x - s, y - s, 2 * s, 2 * s)
            })
            // Its name when there's room: over its stretch, else under its square. The longest stays
            // on top are named first; a name that would cover another is left to the tooltip.
            const line = 13 * uPlot.pxRatio
            const length = (r: Reign) => toSec(stops(r) ?? r.points[r.points.length - 1]!.day) - toSec(r.from)
            const order = reigns.map((_, i) => i).sort((a, b) => length(reigns[b]!) - length(reigns[a]!))
            const taken = [...reserved]
            for (const i of order) {
              const r = reigns[i]!
              const x = u.valToPos(toSec(r.from), 'x', true)
              const y = u.valToPos(r.points[0]!.value, 'y', true)
              // the top of its stretch: its line never goes above this
              const peak = u.valToPos(Math.max(...r.points.map((p) => p.value)), 'y', true)
              const w = ctx.measureText(r.title).width
              for (const ty of [peak - pad, y + pad + line]) {
                let tx = x + pad
                if (tx + w > left + width) tx = Math.max(left, x - pad - w)
                const rect = { x0: tx - pad, x1: tx + w + pad, y0: ty - line, y1: ty + 2 }
                if (taken.some((b) => b.x0 < rect.x1 && rect.x0 < b.x1 && b.y0 < rect.y1 && rect.y0 < b.y1)) continue
                taken.push(rect)
                ctx.fillStyle = colour(i)
                ctx.fillText(r.title, tx, ty)
                break
              }
            }
            ctx.restore()
          },
        ],
        setCursor: [
          (u) => {
            const leftPos = u.cursor.left ?? -1
            if (leftPos < 0) {
              tipEl.hidden = true
              return
            }
            const sec = u.posToVal(leftPos, 'x')
            let r: Reign | undefined
            for (const x of reigns) if (toSec(x.from) <= sec) r = x
            const stop = r ? stops(r) : null
            if (!r || (stop && toSec(stop) < sec) || (!stop && toSec(r.points[r.points.length - 1]!.day) < sec)) {
              tipEl.hidden = true
              return
            }
            let p = r.points[0]!
            for (const q of r.points) if (toSec(q.day) <= sec) p = q
            const held = r.held ?? (r.until ? `#1 ${shortDay(r.from)} to ${shortDay(r.until)}` : `#1 since ${shortDay(r.from)}`)
            const value = r.rental
              ? `${short(measure, p.value)} in rentals, on the list of ${shortDay(p.day)}`
              : `${short(measure, p.value)} on ${shortDay(p.day)}`
            tipEl.replaceChildren(
              Object.assign(document.createElement('b'), { textContent: r.title }),
              Object.assign(document.createElement('div'), { textContent: held }),
              Object.assign(document.createElement('div'), { textContent: value }),
            )
            tipEl.hidden = false
            const x = u.over.offsetLeft + leftPos
            tipEl.style.left = `${Math.max(2, Math.min(x + 10, el.clientWidth - tipEl.offsetWidth - 2))}px`
            tipEl.style.top = `${u.over.offsetTop + 22}px`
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
  }, [reigns, end, measure])

  return (
    <div className="chart-box" aria-hidden="true">
      <div ref={box} className="relative" />
      <div ref={tip} className="chart-tip" hidden />
    </div>
  )
}
