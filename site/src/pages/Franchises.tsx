import { FranchiseLink, franchiseNote, num } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import Pager from '../components/Pager'
import TableBox from '../components/TableBox'
import ViewControls, { ControlsSlot } from '../components/ViewControls'
import { useQuery } from '../db/useQuery'
import { longDay, MEASURE_LONG, MEASURE_NAMES, measureValue } from '../lib/format'
import { useAsOf, useCpiDollars, useView } from '../lib/view'
import { franchiseTotals } from '../queries'

const PAGE_SIZE = 100

export default function Franchises() {
  const { params, measure, cpiBasis, link } = useView()
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)
  const { asOf, latest, error: latestError } = useAsOf()
  const cpi = useCpiDollars(cpiBasis, asOf)
  const q = useQuery(asOf ? franchiseTotals({ asOf, measure, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }) : null)
  const rows = q.rows
  const error = q.error ?? latestError
  const total = num(rows?.[0]?.peers) ?? 0

  return (
    <>
      <PageHead section="Franchises" crumbs={[{ label: 'Franchises' }]} title="Top franchises, as of any date">
        <p>
          Totals for film series and franchises, as of the date selected. They come from Wikidata: the series a
          film is part of, and every franchise that series belongs to. A film counts in full for each one, so
          Avengers: Endgame counts for the Avengers films and for the Marvel Cinematic Universe. A franchise is
          listed from its second film on.
        </p>
      </PageHead>

      {!(asOf && latest) && !error && <ControlsSlot />}
      {asOf && latest && <ViewControls asOf={asOf} latest={latest} cpi={cpi} />}

      {error && <ErrorBox error={error} />}
      {!rows && !error && <LoadingBox what="the top franchises" minHeight={600} />}

      {rows && asOf && (
        <>
          <h2 className="sub-bar">
            Top franchises by {MEASURE_LONG[measure]}, as of {longDay(asOf)}
            {q.stale && <span className="font-normal"> (updating…)</span>}
          </h2>
          {rows.length === 0 ? (
            <p>No franchise had two films on the charts by this date.</p>
          ) : (
            <>
              <Pager page={page} pageSize={PAGE_SIZE} total={total} href={(p) => link({ page: p === 1 ? null : p })} />
              <TableBox label="Top franchises">
                <table className="grid-table w-full">
                  <caption className="sr-only">
                    Top franchises as of {longDay(asOf)}, by {MEASURE_LONG[measure]}
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col" className="num">
                        Rank
                      </th>
                      <th scope="col">Franchise</th>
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
                      <tr key={String(r.franchise_id)}>
                        <td className="num">{num(r.rank)}</td>
                        <th scope="row">
                          <FranchiseLink id={r.franchise_id} name={r.name} note={franchiseNote(r)} />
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
