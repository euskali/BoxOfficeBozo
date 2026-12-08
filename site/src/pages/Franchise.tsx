import { Link, useParams } from 'react-router'
import { companyYears, FilmLink, FranchiseLink, franchiseNote, num, str } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import { BaselineMark, FlagLegend } from '../components/Flags'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import Pager from '../components/Pager'
import SectionBar from '../components/SectionBar'
import TableBox from '../components/TableBox'
import ViewControls, { ControlsSlot } from '../components/ViewControls'
import { useQuery } from '../db/useQuery'
import { count, longDay, MEASURE_LONG, MEASURE_NAMES, measureValue, ordinal } from '../lib/format'
import { useAsOf, useCpiDollars, useView } from '../lib/view'
import { franchise, franchiseFilms, franchiseRank } from '../queries'

const PAGE_SIZE = 100

export default function Franchise() {
  const { franchiseId = '' } = useParams()
  const { params, measure, cpiBasis, link } = useView()
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)
  const { asOf, latest, error: latestError } = useAsOf()
  const cpi = useCpiDollars(cpiBasis, asOf)
  const franchiseQ = useQuery(franchise({ franchiseId }))
  const c = franchiseQ.rows?.find((r) => r.franchise_id === franchiseId)
  const namesakes = franchiseQ.rows?.filter((r) => r.franchise_id !== franchiseId) ?? []
  const also = str(c?.also)?.split(' ') ?? []
  const years = c ? companyYears(c) : null
  const rankQ = useQuery(asOf && c ? franchiseRank({ franchiseId, asOf, measure }) : null)
  const films = useQuery(
    asOf && c ? franchiseFilms({ franchiseId, asOf, measure, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }) : null,
  )
  const error = franchiseQ.error ?? latestError ?? rankQ.error ?? films.error
  const name = c ? String(c.name ?? franchiseId) : null
  const notFound = franchiseQ.rows !== undefined && !c
  const r = rankQ.rows?.[0]
  const matching = num(films.rows?.[0]?.matching) ?? 0
  const inIt = num(c?.films) ?? 0
  const listLink = `/franchises${link({ page: null })}`

  return (
    <>
      <PageHead
        section="Franchise"
        crumbs={[{ label: 'Franchises', to: '/franchises' }, { label: name ?? franchiseId }]}
        title={name ?? (notFound ? 'Franchise not found' : 'Franchise')}
        docTitle={name}
        docTitlePending={!c && !notFound && !error}
      >
        <p>
          This franchise&rsquo;s total as of the date you pick, and where it ranked among all franchises that day.
          It adds up the films Wikidata puts in it, each in full. A franchise is ranked from its second film on.
        </p>
      </PageHead>

      {error && <ErrorBox error={error} />}
      {notFound && (
        <p>
          We have no franchise with the ID <code>{franchiseId}</code>. Try the{' '}
          <Link to="/franchises">list of franchises</Link>.
        </p>
      )}
      {!c && !notFound && !error && <LoadingBox what="this franchise" minHeight={300} />}

      {c && (
        <>
          <p className="text-small">
            <a href={`https://www.wikidata.org/wiki/${franchiseId}`}>Wikidata {franchiseId}</a>
            {also.map((q) => (
              <span key={q}>
                {' and '}
                <a href={`https://www.wikidata.org/wiki/${q}`}>{q}</a>
              </span>
            ))}
            {' · '}
            {inIt} film{inIt === 1 ? '' : 's'} here{years && (years.includes('–') ? `, from ${years.replace('–', ' to ')}` : `, in ${years}`)}
            {str(c.name) === null && ' · Wikidata has no English name for it'}
          </p>
          {namesakes.length > 0 && (
            <p className="text-small">
              Not to be mixed up with{' '}
              {namesakes.map((n, i) => (
                <span key={String(n.franchise_id)}>
                  {i > 0 && (i === namesakes.length - 1 ? ' or ' : ', ')}
                  <FranchiseLink id={n.franchise_id} name={n.name} note={franchiseNote(n)} />
                </span>
              ))}
              : Wikidata has {namesakes.length === 1 ? 'another franchise' : 'other franchises'} by this name.
            </p>
          )}

          {asOf && latest ? <ViewControls asOf={asOf} latest={latest} cpi={cpi} /> : <ControlsSlot />}

          <h2 className="sub-bar">Total{asOf ? ` on ${longDay(asOf)}` : ''}</h2>
          <TableBox label="Total">
            <table className="grid-table w-full">
              <caption className="sr-only">The franchise&rsquo;s total by {MEASURE_LONG[measure]}</caption>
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
                        <b>{ordinal(num(r.rank) ?? 0)}</b> of {count(num(r.peers) ?? 0)} franchises on{' '}
                        {longDay(asOf)} <Link to={listLink}>(list)</Link>
                      </>
                    ) : (
                      'not yet two films on the charts'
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
                      The franchise&rsquo;s films by {MEASURE_LONG[measure]} on {asOf ? longDay(asOf) : 'the date'}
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
                        <th scope="col" className="num">
                          {MEASURE_NAMES[measure]}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {films.rows.map((f) => (
                        <tr key={String(f.title_id)}>
                          <td className="num">{num(f.rank)}</td>
                          <th scope="row">
                            <FilmLink id={f.title_id} title={f.title} />
                            <BaselineMark baseline={f.baseline} rental={f.baseline_is_rental} />
                          </th>
                          <td className="num">{num(f.year) ?? '–'}</td>
                          <td className="num">{measureValue(measure, num(f.value), cpi.factor)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </TableBox>
                <Pager page={page} pageSize={PAGE_SIZE} total={matching} href={(p) => link({ page: p === 1 ? null : p })} />
                <FlagLegend
                  baseline={films.rows.some((f) => f.baseline === true && f.baseline_is_rental !== true)}
                  rental={films.rows.some((f) => f.baseline === true && f.baseline_is_rental === true)}
                />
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
