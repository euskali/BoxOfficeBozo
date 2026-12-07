import { num, StudioLink } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import Pager from '../components/Pager'
import TableBox from '../components/TableBox'
import ViewControls, { ControlsSlot } from '../components/ViewControls'
import { useQuery } from '../db/useQuery'
import { longDay, MEASURE_LONG, MEASURE_NAMES, measureValue } from '../lib/format'
import { useAsOf, useCpiDollars, useView } from '../lib/view'
import { studioTotals } from '../queries'

const PAGE_SIZE = 100

export default function Studios() {
  const { params, measure, cpiBasis, link } = useView()
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)
  const { asOf, latest, error: latestError } = useAsOf()
  const cpi = useCpiDollars(cpiBasis, asOf)
  const q = useQuery(asOf ? studioTotals({ asOf, measure, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }) : null)
  const rows = q.rows
  const error = q.error ?? latestError
  const total = num(rows?.[0]?.peers) ?? 0

  return (
    <>
      <PageHead section="Studios" crumbs={[{ label: 'Studios' }]} title="Top studios, as of any date">
        <p>
          Totals for the companies that released the films, as of the date selected. A film counts for the
          distributor the weekend charts name. A company that changed its name counts as one company (Buena Vista
          is Walt Disney Studios Motion Pictures), but one that bought another doesn&rsquo;t take over its films
          (20th Century Studios isn&rsquo;t counted with Disney). The charts start in 1982, so an older film counts
          only for what it made after that.
        </p>
      </PageHead>

      {asOf && latest ? <ViewControls asOf={asOf} latest={latest} cpi={cpi} /> : !error && <ControlsSlot />}

      {error && <ErrorBox error={error} />}
      {!rows && !error && <LoadingBox what="the top studios" minHeight={600} />}

      {rows && asOf && (
        <>
          <h2 className="sub-bar">
            Top studios by {MEASURE_LONG[measure]}, as of {longDay(asOf)}
            {q.stale && <span className="font-normal"> (updating…)</span>}
          </h2>
          {rows.length === 0 ? (
            <p>No studios have a total on this date.</p>
          ) : (
            <>
              <Pager page={page} pageSize={PAGE_SIZE} total={total} href={(p) => link({ page: p === 1 ? null : p })} />
              <TableBox label="Top studios">
                <table className="grid-table w-full">
                  <caption className="sr-only">
                    Top studios as of {longDay(asOf)}, by {MEASURE_LONG[measure]}
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col" className="num">
                        Rank
                      </th>
                      <th scope="col">Studio</th>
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
                      <tr key={String(r.studio_id)}>
                        <td className="num">{num(r.rank)}</td>
                        <th scope="row">
                          <StudioLink id={r.studio_id} name={r.studio} />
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
