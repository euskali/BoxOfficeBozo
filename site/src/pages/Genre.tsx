import { Link, useParams } from 'react-router'
import { companyYears, FilmLink, num } from '../components/Cells'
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
import { GENRE_NOTES } from '../lib/genres'
import { useAsOf, useCpiDollars, useView } from '../lib/view'
import { genre, genreFilms, genreRank } from '../queries'

const PAGE_SIZE = 100

export default function Genre() {
  const { genreId = '' } = useParams()
  const { params, measure, cpiBasis, link } = useView()
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)
  const { asOf, latest, error: latestError } = useAsOf()
  const cpi = useCpiDollars(cpiBasis, asOf)
  const genreQ = useQuery(genre({ genreId }))
  const g = genreQ.rows?.[0]
  const rankQ = useQuery(asOf && g ? genreRank({ genreId, asOf, measure }) : null)
  const films = useQuery(
    asOf && g ? genreFilms({ genreId, asOf, measure, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }) : null,
  )
  const error = genreQ.error ?? latestError ?? rankQ.error ?? films.error
  const name = g ? String(g.name ?? genreId) : null
  const years = g ? companyYears(g) : null
  const notFound = genreQ.rows !== undefined && !g
  const r = rankQ.rows?.[0]
  const matching = num(films.rows?.[0]?.matching) ?? 0
  const listLink = `/genres${link({ page: null })}`

  return (
    <>
      <PageHead
        section="Genre"
        crumbs={[{ label: 'Genres', to: '/genres' }, { label: name ?? genreId }]}
        title={name ?? (notFound ? 'Genre not found' : 'Genre')}
        docTitle={name}
        docTitlePending={!g && !notFound && !error}
      >
        <p>
          This genre&rsquo;s total as of the date you pick, where it ranked among all genres that day, and its
          films, biggest first. Genres are Box Office Mojo&rsquo;s, and a film counts in full for each of its genres.
        </p>
      </PageHead>

      {error && <ErrorBox error={error} />}
      {notFound && (
        <p>
          We have no genre with the ID <code>{genreId}</code>. Try the <Link to="/genres">list of genres</Link>.
        </p>
      )}
      {!g && !notFound && !error && <LoadingBox what="this genre" minHeight={300} />}

      {g && (
        <>
          <p className="text-small">
            {count(num(g.films) ?? 0)} film{num(g.films) === 1 ? '' : 's'} here
            {years && (years.includes('–') ? `, from ${years.replace('–', ' to ')}` : `, in ${years}`)}
            {' · '}
            <Link to={listLink}>all genres</Link>
          </p>

          {asOf && latest ? <ViewControls asOf={asOf} latest={latest} cpi={cpi} /> : <ControlsSlot />}

          <h2 className="sub-bar">Total{asOf ? ` on ${longDay(asOf)}` : ''}</h2>
          <TableBox label="Total">
            <table className="grid-table w-full">
              <caption className="sr-only">The genre&rsquo;s total by {MEASURE_LONG[measure]}</caption>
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
                        <b>{ordinal(num(r.rank) ?? 0)}</b> of {count(num(r.peers) ?? 0)} genres on {longDay(asOf)}{' '}
                        <Link to={listLink}>(list)</Link>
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
                      The genre&rsquo;s films by {MEASURE_LONG[measure]} on {asOf ? longDay(asOf) : 'the date'}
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
                <pre className="notes">{GENRE_NOTES}</pre>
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
