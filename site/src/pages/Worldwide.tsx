import { Link, useSearchParams } from 'react-router'
import { FilmLink, num, str } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import Pager from '../components/Pager'
import TableBox from '../components/TableBox'
import type { Row } from '../db/rows'
import { useQuery } from '../db/useQuery'
import { shortDay } from '../lib/format'
import { share, wwMoney } from '../lib/worldwide'
import { WORLDWIDE_PAGE, worldwideAlltime, worldwideYear, worldwideYears } from '../queries'

function pageOf(s: string | null): number {
  const n = Number(s)
  return Number.isInteger(n) && n > 1 ? n : 1
}

function href(year: number | null, page: number): string {
  const q = new URLSearchParams()
  if (year !== null) q.set('year', String(year))
  if (page > 1) q.set('page', String(page))
  const s = q.toString()
  return s ? `/worldwide?${s}` : '/worldwide'
}

function FilmCell({ r, allTime }: { r: Row; allTime: boolean }) {
  const id = str(r.title_id)
  const runs = num(r.charts) ?? 1
  return (
    <td>
      {id ? <FilmLink id={id} title={r.title} /> : String(r.title)}
      {allTime && str(r.basis) === 'yearly' && runs > 1 && <span className="text-muted"> ({runs} runs)</span>}
    </td>
  )
}

function WorldTable({ rows, allTime, label }: { rows: Row[]; allTime: boolean; label: string }) {
  return (
    <TableBox label={label}>
      <table className="grid-table w-full">
        <caption className="sr-only">{label}</caption>
        <thead>
          <tr>
            <th scope="col" className="num">
              Rank
            </th>
            <th scope="col">Film</th>
            <th scope="col" className="num">
              Year
            </th>
            <th scope="col" className="num">
              Worldwide
            </th>
            <th scope="col" className="num">
              Domestic
            </th>
            <th scope="col" className="num">
              %
            </th>
            <th scope="col" className="num">
              International
            </th>
            <th scope="col" className="num">
              %
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const rounded = r.is_rounded === true
            const ww = num(r.worldwide)
            const dom = num(r.domestic)
            const intl = num(r.international)
            return (
              <tr key={`${num(r.rank)}|${String(r.title)}`}>
                <td className="num">{num(r.rank)}</td>
                <FilmCell r={r} allTime={allTime} />
                <td className="num">{num(r.year) ?? '–'}</td>
                <td className="num">{wwMoney(ww, rounded)}</td>
                <td className="num">{wwMoney(dom, rounded)}</td>
                <td className="num">{share(dom, ww) ?? '–'}</td>
                <td className="num">{wwMoney(intl, rounded)}</td>
                <td className="num">{share(intl, ww) ?? '–'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </TableBox>
  )
}

export default function Worldwide() {
  const [params] = useSearchParams()
  const yearParam = Number(params.get('year'))
  const years = useQuery(worldwideYears())
  const yearList = (years.rows ?? []).map((r) => num(r.year)).filter((y): y is number => y !== null)
  const year = Number.isInteger(yearParam) && yearParam > 0 ? yearParam : null
  const page = pageOf(params.get('page'))
  const offset = (page - 1) * WORLDWIDE_PAGE
  const list = useQuery(year === null ? worldwideAlltime({ offset }) : worldwideYear({ year, offset }))
  // While another year or page loads, useQuery still holds the last one's rows: show neither.
  const loaded = list.rows !== undefined && !list.stale
  const rows = loaded ? list.rows! : []
  const total = num(rows[0]?.total) ?? 0
  const info = year === null ? null : years.rows?.find((r) => num(r.year) === year)
  const rounded = rows.some((r) => r.is_rounded === true)
  const capture = year !== null ? str(rows[0]?.capture_url) : null
  const error = years.error ?? list.error
  const title = year === null ? 'Worldwide box office, all time' : `Worldwide box office, ${year}`

  return (
    <>
      <PageHead
        section="Worldwide"
        crumbs={[{ label: 'Worldwide', to: year === null && page === 1 ? undefined : '/worldwide' }, ...(year ? [{ label: String(year) }] : [])]}
        title={title}
      >
        <p>
          What films made around the world, from Box Office Mojo&rsquo;s worldwide charts as the Wayback Machine saved
          them. These are rougher than our domestic numbers: see the notes at the bottom.
        </p>
      </PageHead>

      <div className="box controls mb-3 p-2">
        <p className="m-0">
          <span className="font-bold">Show:</span>{' '}
          {year === null ? (
            <b aria-current="true" className="current-choice">
              All time
            </b>
          ) : (
            <Link to="/worldwide">All time</Link>
          )}
        </p>
        {yearList.length > 0 && (
          <p className="m-0 mt-1">
            <span className="font-bold">By year:</span>{' '}
            {yearList.map((y, i) => (
              <span key={y}>
                {i > 0 && ' '}
                {y === year ? (
                  <b aria-current="true" className="current-choice">
                    {y}
                  </b>
                ) : (
                  <Link to={href(y, 1)}>{y}</Link>
                )}
              </span>
            ))}
          </p>
        )}
      </div>

      {error && <ErrorBox error={error} />}
      {!loaded && !error && <LoadingBox what="the worldwide list" minHeight={600} />}
      {loaded && rows.length === 0 && (
        <p>
          {year === null || yearList.length === 0 ? (
            <>
              The worldwide charts aren&rsquo;t here yet. They&rsquo;re read from the Wayback Machine when the site is
              built, so they&rsquo;ll show up after the next build.
            </>
          ) : (
            <>
              No worldwide chart for {year}. Pick a year above.
            </>
          )}
        </p>
      )}
      {rows.length > 0 && (
        <>
          {info && (
            <p className="text-small">
              {num(info.films)} films on Box Office Mojo&rsquo;s {year} worldwide chart
              {capture && str(info.captured) && (
                <>
                  , <a href={capture}>archived {shortDay(str(info.captured)!)}</a>
                </>
              )}
              . {num(info.matched)} of them are films in our charts; the rest have no link.
            </p>
          )}
          <Pager page={page} pageSize={WORLDWIDE_PAGE} total={total} href={(p) => href(year, p)} />
          <WorldTable rows={rows} allTime={year === null} label={title} />
          <Pager page={page} pageSize={WORLDWIDE_PAGE} total={total} href={(p) => href(year, p)} />
        </>
      )}

      {rows.length > 0 && (
        <section aria-labelledby="ww-notes" className="text-small">
          <h2 id="ww-notes" className="sub-bar">
            Notes
          </h2>
          <ul className="dot-list">
            {year === null && (
              <li>
                The biggest films&rsquo; figures come from Box Office Mojo&rsquo;s lifetime worldwide chart, which counts
                every run (its top 400). The others add up the yearly worldwide charts a film is on: its first run and
                any re-release that charted. &ldquo;2 runs&rdquo; means two were added.
              </li>
            )}
            {(rounded || year === null) && (
              <li>
                Figures with an M or a k are from the old Box Office Mojo site&rsquo;s charts (1989 to 2018), which gave
                millions to one decimal, or thousands.
              </li>
            )}
            <li>
              International means outside the US and Canada. Box Office Mojo didn&rsquo;t track every country, so
              those figures are often low for older films, and a dash means it had none.
            </li>
            <li>
              A film with no domestic gross never opened in the US and Canada, so it isn&rsquo;t in our charts and
              has no link. All time, such a film is listed only if it made Box Office Mojo&rsquo;s lifetime top 400.
            </li>
            <li>
              Worldwide figures aren&rsquo;t adjusted for inflation or tickets: they mix many currencies and ticket
              prices.
            </li>
          </ul>
        </section>
      )}
    </>
  )
}
