import { Fragment } from 'react'
import { Link } from 'react-router'
import { CompanyLink, companyNote, num, StudioLink } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import Pager from '../components/Pager'
import TableBox from '../components/TableBox'
import ViewControls, { ControlsSlot } from '../components/ViewControls'
import { useQuery } from '../db/useQuery'
import { longDay, MEASURE_LONG, MEASURE_NAMES, measureValue } from '../lib/format'
import { useAsOf, useCpiDollars, useView } from '../lib/view'
import { companyTotals, studioTotals } from '../queries'

const PAGE_SIZE = 100
type Kind = 'distributor' | 'production'
const KINDS: { kind: Kind; label: string }[] = [
  { kind: 'distributor', label: 'Distributors' },
  { kind: 'production', label: 'Production companies' },
]

export default function Studios() {
  const { params, measure, cpiBasis, link } = useView()
  const kind: Kind = params.get('show') === 'production' ? 'production' : 'distributor'
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)
  const { asOf, latest, error: latestError } = useAsOf()
  const cpi = useCpiDollars(cpiBasis, asOf)
  const paging = { measure, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }
  const q = useQuery(asOf ? (kind === 'production' ? companyTotals({ asOf, ...paging }) : studioTotals({ asOf, ...paging })) : null)
  const rows = q.rows
  const error = q.error ?? latestError
  const total = num(rows?.[0]?.peers) ?? 0
  const label = kind === 'production' ? 'production companies' : 'distributors'

  return (
    <>
      <PageHead section="Studios" crumbs={[{ label: 'Studios' }]} title="Top studios, as of any date">
        <p>
          Totals for the companies behind the films, as of the date selected.{' '}
          {kind === 'production' ? (
            <>
              Production companies come from Wikidata. A film counts in full for each company that made it, so
              a co-production adds to all of them, and its whole total counts, as on the all-time chart.
            </>
          ) : (
            <>
              A film counts for the distributor the weekend charts name. A company that changed its name counts
              as one company (Buena Vista is Walt Disney Studios Motion Pictures), but one that bought another
              doesn&rsquo;t take over its films (20th Century Studios isn&rsquo;t counted with Disney). The charts
              start in 1982, so an older film counts only for what it made after that.
            </>
          )}
        </p>
      </PageHead>

      {!(asOf && latest) && !error && <ControlsSlot height={128} />}
      {asOf && latest && (
        <ViewControls asOf={asOf} latest={latest} cpi={cpi}>
          <nav aria-label="Kind of company" className="mt-1">
            <span className="font-bold">Show:</span>{' '}
            {KINDS.map((k, i) => (
              <Fragment key={k.kind}>
                {i > 0 && <span aria-hidden="true"> | </span>}
                {k.kind === kind ? (
                  <b aria-current="true" className="current-choice">
                    {k.label}
                  </b>
                ) : (
                  <Link to={link({ show: k.kind === 'distributor' ? null : k.kind, page: null })}>{k.label}</Link>
                )}
              </Fragment>
            ))}
          </nav>
        </ViewControls>
      )}

      {error && <ErrorBox error={error} />}
      {!rows && !error && <LoadingBox what={`the top ${label}`} minHeight={600} />}

      {rows && asOf && (
        <>
          <h2 className="sub-bar">
            Top {label} by {MEASURE_LONG[measure]}, as of {longDay(asOf)}
            {q.stale && <span className="font-normal"> (updating…)</span>}
          </h2>
          {rows.length === 0 ? (
            <p>No {label} have a total on this date.</p>
          ) : (
            <>
              <Pager page={page} pageSize={PAGE_SIZE} total={total} href={(p) => link({ page: p === 1 ? null : p })} />
              <TableBox label={`Top ${label}`}>
                <table className="grid-table w-full">
                  <caption className="sr-only">
                    Top {label} as of {longDay(asOf)}, by {MEASURE_LONG[measure]}
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col" className="num">
                        Rank
                      </th>
                      <th scope="col">{kind === 'production' ? 'Company' : 'Studio'}</th>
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
                      // While the other list loads, its rows stay up (stale): each row says which it is.
                      <tr key={String(r.company_id ?? r.studio_id)}>
                        <td className="num">{num(r.rank)}</td>
                        <th scope="row">
                          {r.company_id !== undefined ? (
                            <CompanyLink id={r.company_id} name={r.name} note={companyNote(r)} />
                          ) : (
                            <StudioLink id={r.studio_id} name={r.studio} />
                          )}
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
        </>
      )}
    </>
  )
}
