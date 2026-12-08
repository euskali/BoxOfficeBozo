import { GenreLink, num } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import Pager from '../components/Pager'
import TableBox from '../components/TableBox'
import ViewControls, { ControlsSlot } from '../components/ViewControls'
import { useQuery } from '../db/useQuery'
import { longDay, MEASURE_LONG, MEASURE_NAMES, measureValue } from '../lib/format'
import { GENRE_NOTES } from '../lib/genres'
import { useAsOf, useCpiDollars, useView } from '../lib/view'
import { genreTotals } from '../queries'

const PAGE_SIZE = 100

export default function Genres() {
  const { params, measure, cpiBasis, link } = useView()
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)
  const { asOf, latest, error: latestError } = useAsOf()
  const cpi = useCpiDollars(cpiBasis, asOf)
  const q = useQuery(asOf ? genreTotals({ asOf, measure, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }) : null)
  const rows = q.rows
  const error = q.error ?? latestError
  const total = num(rows?.[0]?.peers) ?? 0

  return (
    <>
      <PageHead section="Genres" crumbs={[{ label: 'Genres' }]} title="Top genres, as of any date">
        <p>
          Totals for each genre, as of the date selected, by Box Office Mojo&rsquo;s genres. A film counts in full
          for each of its genres, and its whole total counts, as on the all-time chart.
        </p>
      </PageHead>

      {!(asOf && latest) && !error && <ControlsSlot />}
      {asOf && latest && <ViewControls asOf={asOf} latest={latest} cpi={cpi} />}

      {error && <ErrorBox error={error} />}
      {!rows && !error && <LoadingBox what="the top genres" minHeight={600} />}

      {rows && asOf && (
        <>
          <h2 className="sub-bar">
            Top genres by {MEASURE_LONG[measure]}, as of {longDay(asOf)}
            {q.stale && <span className="font-normal"> (updating…)</span>}
          </h2>
          {rows.length === 0 ? (
            <p>No genres have a total on this date.</p>
          ) : (
            <>
              <Pager page={page} pageSize={PAGE_SIZE} total={total} href={(p) => link({ page: p === 1 ? null : p })} />
              <TableBox label="Top genres">
                <table className="grid-table w-full">
                  <caption className="sr-only">
                    Top genres as of {longDay(asOf)}, by {MEASURE_LONG[measure]}
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col" className="num">
                        Rank
                      </th>
                      <th scope="col">Genre</th>
                      <th scope="col" className="num">
                        Films
                      </th>
                      <th scope="col" className="num">
                        {MEASURE_NAMES[measure]}
                        {measure === 'cpi' ? ` (${cpi.label})` : ''}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={String(r.genre_id)}>
                        <td className="num">{num(r.rank)}</td>
                        <th scope="row">
                          <GenreLink id={r.genre_id} name={r.name} />
                        </th>
                        <td className="num">{num(r.films)}</td>
                        <td className="num">{measureValue(measure, num(r.value), cpi.factor)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TableBox>
              <Pager page={page} pageSize={PAGE_SIZE} total={total} href={(p) => link({ page: p === 1 ? null : p })} />
            </>
          )}
          <pre className="notes">{GENRE_NOTES}</pre>
        </>
      )}
    </>
  )
}
