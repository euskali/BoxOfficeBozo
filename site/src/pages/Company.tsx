import { Link, useParams } from 'react-router'
import { CompanyLink, companyNote, companyYears, FilmLink, num, str } from '../components/Cells'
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
import { company, companyFilms, companyRank } from '../queries'

const PAGE_SIZE = 100

export default function Company() {
  const { companyId = '' } = useParams()
  const { params, measure, cpiBasis, link } = useView()
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)
  const { asOf, latest, error: latestError } = useAsOf()
  const cpi = useCpiDollars(cpiBasis, asOf)
  const companyQ = useQuery(company({ companyId }))
  const c = companyQ.rows?.find((r) => r.company_id === companyId)
  const namesakes = companyQ.rows?.filter((r) => r.company_id !== companyId) ?? []
  const years = c ? companyYears(c) : null
  const rankQ = useQuery(asOf && c ? companyRank({ companyId, asOf, measure }) : null)
  const films = useQuery(
    asOf && c ? companyFilms({ companyId, asOf, measure, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }) : null,
  )
  const error = companyQ.error ?? latestError ?? rankQ.error ?? films.error
  const name = c ? String(c.name ?? companyId) : null
  const notFound = companyQ.rows !== undefined && !c
  const r = rankQ.rows?.[0]
  const matching = num(films.rows?.[0]?.matching) ?? 0
  const credited = num(c?.films) ?? 0
  const listLink = `/studios${link({ show: 'production', page: null })}`

  return (
    <>
      <PageHead
        section="Production company"
        crumbs={[{ label: 'Studios', to: '/studios?show=production' }, { label: name ?? companyId }]}
        title={name ?? (notFound ? 'Company not found' : 'Production company')}
        docTitle={name}
        docTitlePending={!c && !notFound && !error}
      >
        <p>
          This production company&rsquo;s total as of the date you pick, and where it ranked among all production
          companies that day. It adds up the films Wikidata says it made. A co-production counts in full for each
          of its companies.
        </p>
      </PageHead>

      {error && <ErrorBox error={error} />}
      {notFound && (
        <p>
          We have no production company with the ID <code>{companyId}</code>. Try the{' '}
          <Link to="/studios?show=production">list of production companies</Link>.
        </p>
      )}
      {!c && !notFound && !error && <LoadingBox what="this company" minHeight={300} />}

      {c && (
        <>
          <p className="text-small">
            <a href={`https://www.wikidata.org/wiki/${companyId}`}>Wikidata {companyId}</a>
            {' · '}
            credited on {credited} film{credited === 1 ? '' : 's'} here{years && (years.includes('–') ? `, from ${years.replace('–', ' to ')}` : `, in ${years}`)}
            {str(c.name) === null && ' · Wikidata has no English name for it'}
          </p>
          {namesakes.length > 0 && (
            <p className="text-small">
              Not to be mixed up with{' '}
              {namesakes.map((n, i) => (
                <span key={String(n.company_id)}>
                  {i > 0 && (i === namesakes.length - 1 ? ' or ' : ', ')}
                  <CompanyLink id={n.company_id} name={n.name} note={companyNote(n)} />
                </span>
              ))}
              : Wikidata has {namesakes.length === 1 ? 'another company' : 'other companies'} by this name.
            </p>
          )}

          {asOf && latest ? <ViewControls asOf={asOf} latest={latest} cpi={cpi} /> : <ControlsSlot />}

          <h2 className="sub-bar">Total{asOf ? ` on ${longDay(asOf)}` : ''}</h2>
          <TableBox label="Total">
            <table className="grid-table w-full">
              <caption className="sr-only">The company&rsquo;s total by {MEASURE_LONG[measure]}</caption>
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
                        <b>{ordinal(num(r.rank) ?? 0)}</b> of {count(num(r.peers) ?? 0)} production companies on{' '}
                        {longDay(asOf)} <Link to={listLink}>(list)</Link>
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
                      The company&rsquo;s films by {MEASURE_LONG[measure]} on {asOf ? longDay(asOf) : 'the date'}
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
