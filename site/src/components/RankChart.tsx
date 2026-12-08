import { useEffect, useRef } from 'react'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import { FIRST_DAY, sundayOnOrBefore } from '../lib/dates'
import { dayToDate, shortDay } from '../lib/format'

export interface RankPoint {
  day: string
  rank: number | null
}

const HEIGHT = 260
const LINE = '#003366'
const MARK = '#cc0000'
const INK = '#000000'
const GRID = '#cccccc'
const FONT = '11px Verdana, Tahoma, Geneva, sans-serif'

const toSec = (day: string) => dayToDate(day).getTime() / 1000
const toDay = (sec: number) => new Date(sec * 1000).toISOString().slice(0, 10)

/**
 * A film's all-time rank over time, as a plain step chart: white background, gray grid, one navy
 * line, rank 1 at the top on a log scale; its rank by film rentals before 1982 (`early`) is the
 * same line dashed, up to 1 Jan 1982. Hovering shows a yellow tip; clicking picks that date.
 * It's a picture of the data the page also gives as a table, so it's hidden from screen readers.
 */
export default function RankChart({
  points,
  early = [],
  end,
  selected,
  onPick,
}: {
  points: RankPoint[]
  /** The rank by film rentals before 1982 (film_rental_timeline.sql), drawn dashed. */
  early?: RankPoint[]
  /** Extend the last step to this day (the latest in the data). */
  end: string
  selected: string
  onPick: (day: string) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const tip = useRef<HTMLDivElement>(null)
  const pickRef = useRef(onPick)
  pickRef.current = onPick

  useEffect(() => {
    const el = box.current
    const tipEl = tip.current
    if (!el || !tipEl || points.length + early.length === 0) return
    // one x axis for both lines: the rentals' steps up to 1 Jan 1982 (dashed), then the charts'
    const before = early.filter((p) => p.day < FIRST_DAY)
    const xs: number[] = []
    const dashed: (number | null)[] = []
    const ys: (number | null)[] = []
    for (const p of before) {
      xs.push(toSec(p.day))
      dashed.push(p.rank)
      ys.push(null)
    }
    const lastEarly = before[before.length - 1]
    const startsAtFirstDay = points[0]?.day === FIRST_DAY
    if (lastEarly && !startsAtFirstDay) {
      xs.push(toSec(FIRST_DAY))
      dashed.push(lastEarly.rank)
      ys.push(null)
    }
    points.forEach((p, i) => {
      xs.push(toSec(p.day))
      dashed.push(i === 0 && startsAtFirstDay && lastEarly ? lastEarly.rank : null)
      ys.push(p.rank)
    })
    const last = points[points.length - 1]
    if (last && end > last.day) {
      xs.push(toSec(end))
      dashed.push(null)
      ys.push(last.rank)
    }
    const firstDaySec = toSec(FIRST_DAY)
    const ranks = [...ys, ...dashed].filter((r): r is number => r !== null)
    const worst = Math.max(10, ...ranks)
    const selectedSec = toSec(selected)

    const indexAt = (sec: number) => {
      let i = -1
      for (let k = 0; k < xs.length && xs[k]! <= sec; k++) i = k
      return i
    }

    const axis: uPlot.Axis = {
      stroke: INK,
      font: FONT,
      grid: { stroke: GRID, width: 1 },
      ticks: { stroke: GRID, width: 1 },
    }

    const opts: uPlot.Options = {
      width: el.clientWidth,
      height: HEIGHT,
      scales: {
        x: { time: true },
        y: { distr: 3, log: 10, dir: -1, range: [1, worst * 1.3] },
      },
      axes: [axis, { ...axis, size: 56, values: (_u, vals) => vals.map((v) => (v == null ? '' : `#${Math.round(v).toLocaleString('en-US')}`)) }],
      series: [
        {},
        {
          stroke: LINE,
          width: 2,
          paths: uPlot.paths.stepped!({ align: 1 }),
          points: { show: false },
          spanGaps: false,
        },
        {
          stroke: LINE,
          width: 2,
          dash: [6, 4],
          paths: uPlot.paths.stepped!({ align: 1 }),
          points: { show: false },
          spanGaps: false,
        },
      ],
      legend: { show: false },
      cursor: { drag: { x: false, y: false }, points: { show: false }, y: false },
      hooks: {
        draw: [
          (u) => {
            const ctx = u.ctx
            const { top, height } = u.bbox
            ctx.save()
            // square markers where the rank changes (when there aren't too many to see)
            if (points.length + before.length <= 250) {
              ctx.fillStyle = LINE
              const s = 3 * uPlot.pxRatio
              ;[...before, ...points].forEach((p) => {
                if (p.rank === null) return
                const x = u.valToPos(toSec(p.day), 'x', true)
                const y = u.valToPos(p.rank, 'y', true)
                ctx.fillRect(x - s, y - s, 2 * s, 2 * s)
              })
            }
            // the chosen date
            const x = u.valToPos(selectedSec, 'x', true)
            ctx.strokeStyle = MARK
            ctx.lineWidth = uPlot.pxRatio
            ctx.setLineDash([4 * uPlot.pxRatio, 3 * uPlot.pxRatio])
            ctx.beginPath()
            ctx.moveTo(x, top)
            ctx.lineTo(x, top + height)
            ctx.stroke()
            ctx.restore()
          },
        ],
        setCursor: [
          (u) => {
            const left = u.cursor.left ?? -1
            if (left < 0) {
              tipEl.hidden = true
              return
            }
            const sec = u.posToVal(left, 'x')
            const i = indexAt(sec)
            const rentals = sec < firstDaySec
            const rank = i < 0 ? null : rentals ? dashed[i] : ys[i]
            tipEl.textContent = `${shortDay(toDay(sec))}: ${rank == null ? 'no rank' : `#${rank.toLocaleString('en-US')}`}${rentals && rank != null ? ' (rentals)' : ''}`
            tipEl.hidden = false
            const plotLeft = u.over.offsetLeft
            const x = plotLeft + left
            tipEl.style.left = `${Math.min(x + 10, el.clientWidth - tipEl.offsetWidth - 2)}px`
            tipEl.style.top = `${u.over.offsetTop + 6}px`
          },
        ],
      },
    }

    const u = new uPlot(opts, [xs, ys, dashed], el)
    const click = () => {
      const left = u.cursor.left ?? -1
      if (left < 0) return
      // the weekend charts end on Sundays; before 1982 any day will do
      const day = toDay(u.posToVal(left, 'x'))
      pickRef.current(day < FIRST_DAY ? day : sundayOnOrBefore(day))
    }
    u.over.addEventListener('click', click)
    u.over.style.cursor = 'crosshair'
    const ro = new ResizeObserver(() => u.setSize({ width: el.clientWidth, height: HEIGHT }))
    ro.observe(el)
    return () => {
      ro.disconnect()
      u.over.removeEventListener('click', click)
      u.destroy()
    }
  }, [points, early, end, selected])

  return (
    <div className="chart-box" aria-hidden="true">
      <div ref={box} className="relative" />
      <div ref={tip} className="chart-tip" hidden />
    </div>
  )
}
