import { useId, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { useView } from '../lib/view'

/** A ?from= or ?to= year, or null. */
export function parseYear(s: string | null): number | null {
  if (!s || !/^\d{4}$/.test(s)) return null
  return Number(s)
}

/** Released: from [ ] to [ ] [ Filter ], kept in the URL as ?from= and ?to=. */
export default function YearFilter({ fromYear, toYear }: { fromYear: number | null; toYear: number | null }) {
  const { link } = useView()
  const navigate = useNavigate()
  const fromId = useId()
  const toId = useId()
  function go(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    navigate(link({ from: parseYear(String(f.get('from') ?? '')), to: parseYear(String(f.get('to') ?? '')), page: null }))
  }
  return (
    <form onSubmit={go} className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1">
      <span className="font-bold">Released:</span>
      <label htmlFor={fromId}>from</label>
      <input id={fromId} key={`f${fromYear}`} name="from" type="number" min={1900} max={2100} defaultValue={fromYear ?? ''} className="w-[5.5em]" />
      <label htmlFor={toId}>to</label>
      <input id={toId} key={`t${toYear}`} name="to" type="number" min={1900} max={2100} defaultValue={toYear ?? ''} className="w-[5.5em]" />
      <button type="submit" className="btn-bevel">
        [ Filter ]
      </button>
    </form>
  )
}
