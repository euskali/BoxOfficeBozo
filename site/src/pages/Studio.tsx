import { Link, useParams } from 'react-router'
import { FilmLink, num, str } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import Pager from '../components/Pager'
import SectionBar from '../components/SectionBar'
import TableBox from '../components/TableBox'
import ViewControls, { ControlsSlot } from '../components/ViewControls'
import { useQuery } from '../db/useQuery'
import { count, longDay, MEASURE_LONG, MEASURE_NAMES, measureValue, ordinal } from '../lib/format'
import { useAsOf, useCpiDollars, useView } from '../lib/view'
import { studio, studioRank, studioReleases } from '../queries'

const PAGE_SIZE = 100

function years(first: string | null, last: string | null): string {
  if (!first || !last) return '–'
  const a = first.slice(0, 4)
  const b = last.slice(0, 4)
  return a === b ? a : `${a}–${b}`
}

export default function Studio() {
  const { studioId = '' } = useParams()
  const { params, measure, cpiBasis, link } = useView()
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)
  const { asOf, latest, error: latestError } = useAsOf()
  const cpi = useCpiDollars(cpiBasis, asOf)
  const namesQ = useQuery(studio({ studioId }))
  const names = namesQ.rows
  const s = names?.[0]
  const rankQ = useQuery(asOf && s ? studioRank({ studioId, asOf, measure }) : null)
  const films = useQuery(
    asOf && s ? studioReleases({ studioId, asOf, measure, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }) : null,
  )
  const error = namesQ.error ?? latestError ?? rankQ.error ?? films.error
  const name = s ? String(s.studio ?? studioId) : null
  const notFound = names !== undefined && !s
  const r = rankQ.rows?.[0]
  const matching = num(films.rows?.[0]?.matching) ?? 0

  return (
    <>
      <PageHead
        section="Studio"
        crumbs={[{ label: 'Studios', to: '/studios' }, { label: name ?? studioId }]}
        title={name ?? (notFound ? 'Studio not found' : 'Studio')}
        docTitle={name}
        docTitlePending={!s && !notFound && !error}
      >
        <p>
          This studio&rsquo;s total as of the date you pick, and where it ranked among all studios that day. It
          adds up what the films it released made on the weekend charts, under every name it charted as.
        </p>
      </PageHead>

      {error && <ErrorBox error={error} />}
      {notFound && (
        <p>
          We have no studio with the ID <code>{studioId}</code>. Try the <Link to="/studios">list of studios</Link>.
        </p>
      )}
      {!s && !notFound && !error && <LoadingBox what="this studio" minHeight={300} />}

      {s && names && (
        <>
          <h2 className="sub-bar">Charted as</h2>
          <TableBox label="Names">
            <table className="grid-table w-full">
              <caption className="sr-only">The names this studio charted under</caption>
              <thead>
                <tr>
                  <th scope="col">Name on the charts</th>
                  <th scope="col" className="num">
                    Releases
                  </th>
                  <th scope="col">Years</th>
                  <th scope="col">Counted here because</th>
                </tr>
              </thead>
              <tbody>
                {names.map((n) => {
                  const url = str(n.source_url)
                  const source = str(n.source)
                  return (
                    <tr key={String(n.distributor)}>
                      <th scope="row">{String(n.distributor)}</th>
                      <td className="num">{num(n.releases)}</td>
                      <td>{years(str(n.first_weekend), str(n.last_weekend))}</td>
                      <td>{source ? url ? <a href={url}>{source}</a> : source : <span className="text-muted">its own name</span>}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </TableBox>

          {asOf && latest ? <ViewControls asOf={asOf} latest={latest} cpi={cpi} /> : <ControlsSlot />}

          <h2 className="sub-bar">Total{asOf ? ` on ${longDay(asOf)}` : ''}</h2>
          <TableBox label="Total">
            <table className="grid-table w-full">
              <caption className="sr-only">The studio&rsquo;s total by {MEASURE_LONG[measure]}</caption>
              <thead>
                <tr>
                  <th scope="col" className="num">
                    Films
                  </th>
                  <th scope="col" className="num">
                    {MEASURE_NAMES[measure]}
                    {measure === 'cpi' ? ` (${cpi.label})` : ''}
                  </th>
                  <th scope="col">Rank</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td className="num">{!rankQ.rows ? '…' : r ? num(r.films) : 0}</td>
                  <td className="num">{!rankQ.rows ? '…' : r ? measureValue(measure, num(r.value), cpi.factor) : '–'}</td>
                  <td>
                    {!rankQ.rows || !asOf ? (
                      '…'
                    ) : r ? (
                      <>
                        <b>{ordinal(num(r.rank) ?? 0)}</b> of {count(num(r.peers) ?? 0)} studios on {longDay(asOf)}{' '}
                        <Link to={`/studios${link({ page: null })}`}>(list)</Link>
                      </>
                    ) : (
                      'no films on the charts yet'
                    )}
                  </td>
                </tr>
              </tbody>
            </table>
          </TableBox>

          <SectionBar>Films</SectionBar>
          {films.rows ? (
            films.rows.length === 0 ? (
              <p>None of its films had charted by {asOf ? longDay(asOf) : 'that date'}.</p>
            ) : (
              <>
                <Pager page={page} pageSize={PAGE_SIZE} total={matching} href={(p) => link({ page: p === 1 ? null : p })} />
                <TableBox label="Films">
                  <table className="grid-table w-full">
                    <caption className="sr-only">
                      The studio&rsquo;s releases by {MEASURE_LONG[measure]} on {asOf ? longDay(asOf) : 'the date'}
                    </caption>
                    <thead>
                      <tr>
                        <th scope="col" className="num">
                          #
                        </th>
                        <th scope="col">Title</th>
                        <th scope="col" className="num">
                          Year
                        </th>
                        <th scope="col">Charted as</th>
                        <th scope="col" className="num">
                          {MEASURE_NAMES[measure]}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {films.rows.map((f) => (
                        <tr key={String(f.release_id)}>
                          <td className="num">{num(f.rank)}</td>
                          <th scope="row">
                            {f.title_id ? <FilmLink id={f.title_id} title={f.title} /> : String(f.title)}
                            {str(f.label) && <span className="text-muted"> ({str(f.label)})</span>}
                          </th>
                          <td className="num">{num(f.year) ?? '–'}</td>
                          <td>{String(f.distributor)}</td>
                          <td className="num">{measureValue(measure, num(f.value), cpi.factor)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </TableBox>
                <Pager page={page} pageSize={PAGE_SIZE} total={matching} href={(p) => link({ page: p === 1 ? null : p })} />
                <p className="text-small">
                  Each release counts for what it made on these charts: a re-release counts on its own line, and a
                  film that opened before 1982 counts only from then.
                </p>
              </>
            )
          ) : (
            !error && <LoadingBox what="the films" minHeight={240} />
          )}
        </>
      )}
    </>
  )
}
