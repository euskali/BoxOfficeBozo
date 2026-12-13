import { Link } from 'react-router'
import { useView } from '../lib/view'

/** ?rentals=out: the leaderboard leaves out the films whose totals include pre-1982 film rentals. */
export function rentalsOut(params: URLSearchParams): boolean {
  return params.get('rentals') === 'out'
}

/**
 * Film rentals: Count them | Leave them out. Counting them is the default and stays out of the
 * URL; leaving them out is ?rentals=out, so the view has a permalink.
 */
export default function RentalsSwitch({ out }: { out: boolean }) {
  const { link } = useView()
  return (
    <nav aria-label="Film rentals" className="mt-2">
      <span className="font-bold">Film rentals:</span>{' '}
      {out ? (
        <Link to={link({ rentals: null, page: null })}>Count them</Link>
      ) : (
        <b aria-current="true" className="current-choice">
          Count them
        </b>
      )}
      <span aria-hidden="true"> | </span>
      {out ? (
        <b aria-current="true" className="current-choice">
          Leave them out
        </b>
      ) : (
        <Link to={link({ rentals: 'out', page: null })}>Leave them out</Link>
      )}{' '}
      <span className="text-muted">(totals that include film rentals from before 1982, marked ‡)</span>
    </nav>
  )
}
