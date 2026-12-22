import { Link, useSearchParams } from 'react-router'
import { num, str } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import TableBox from '../components/TableBox'
import type { Row } from '../db/rows'
import { useQuery } from '../db/useQuery'
import { shortDay } from '../lib/format'
import { usePinned } from '../lib/view'
import { weeklyOnes, weeklyOnesYears } from '../queries'
import { COMPANIES } from './Lists'

/** The link to one year of weekly #1s. */
export function numberOnesHref(year: number): string {
  return `/number-ones?year=${year}`
}

function Company({ code }: { code: string | null }) {
  if (!code) return null
  const name = COMPANIES[code]
  return name ? <abbr title={name}>{code}</abbr> : <>{code}</>
}

function Weeks({ rows }: { rows: Row[] }) {
  const noted = rows.filter((r) => str(r.notes))
  return (
    <>
      <TableBox label="The weeks">
        <table className="grid-table w-full">
          <caption className="sr-only">Each week&rsquo;s #1 as Variety named it, oldest first</caption>
          <thead>
            <tr>
              <th scope="col">Issue</th>
              <th scope="col">#1, as printed</th>
              <th scope="col">Co.</th>
              <th scope="col" className="num">
                Week at #1
              </th>
              <th scope="col">Headline</th>
              <th scope="col" className="num">
                Page
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const id = str(r.title_id)
              const title = str(r.title)
              const note = str(r.notes) ? noted.indexOf(r) + 1 : null
              const url = str(r.source_url)
              return (
                <tr key={String(r.issue_date)}>
                  <th scope="row">{shortDay(String(r.issue_date))}</th>
                  <td>
                    {title === null ? (
                      <i>None named</i>
                    ) : id ? (
                      <Link to={`/film/${encodeURIComponent(id)}`}>{title}</Link>
                    ) : (
                      title
                    )}
                    {note !== null && (
                      <sup>
                        <a href={`#note-${note}`} aria-label={`note ${note}`}>
                          {note}
                        </a>
                      </sup>
                    )}
                  </td>
                  <td>
                    <Company code={str(r.company)} />
                  </td>
                  <td className="num">{num(r.run_week) ?? ''}</td>
                  <td>{str(r.headline) ?? ''}</td>
                  <td className="num">{url ? <a href={url}>{num(r.page)}</a> : num(r.page)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </TableBox>
      {noted.length > 0 && (
        <>
          <h3 className="mt-3 mb-1 text-small font-bold">Notes</h3>
          <ol className="mt-0 list-decimal pl-6 text-small">
            {noted.map((r, i) => (
              <li key={String(r.issue_date)} id={`note-${i + 1}`}>
                {shortDay(String(r.issue_date))}: {str(r.notes)}
              </li>
            ))}
          </ol>
        </>
      )}
    </>
  )
}

export default function NumberOnes() {
  const [params] = useSearchParams()
  const years = useQuery(weeklyOnesYears())
  const all = (years.rows ?? []).map((y) => num(y.year)!)
  const asked = Number(params.get('year'))
  const missing = years.rows !== undefined && all.length > 0 && params.get('year') !== null && !all.includes(asked)
  const year = all.includes(asked) ? asked : missing ? null : all[0] ?? null
  usePinned(year !== null ? { year: String(year) } : null)
  const weeks = useQuery(year !== null ? weeklyOnes(year) : null)
  const loaded = weeks.rows !== undefined && !weeks.stale
  const rows = loaded ? weeks.rows! : []
  const films = new Set(rows.map((r) => str(r.film_key) ?? str(r.title)).filter((t) => t !== null)).size

  return (
    <>
      <PageHead
        section="Lists"
        crumbs={[{ label: 'Weekly #1s', to: '/number-ones' }, ...(year !== null ? [{ label: String(year) }] : [])]}
        title="Weekly #1s"
      >
        <p>
          Before the weekend charts, Variety ran a National Boxoffice Survey every week: its correspondents in key
          cities across the country sent in the week&rsquo;s grosses, and the paper said which film was out in front. We read
          each week&rsquo;s #1 off a scan of the issue, as printed. The survey ranked films by their takings in those
          cities only, so it is a guide, not a national total. Some issues ran no survey: where a later one says who led
          that week, we go by that, with a note.
        </p>
      </PageHead>

      {years.error && <ErrorBox error={years.error} />}
      {!years.rows && !years.error && <LoadingBox what="the years" minHeight={600} />}
      {years.rows && all.length === 0 && (
        <p>
          The weekly #1s aren&rsquo;t here yet. They&rsquo;re added when the site is built, so they will show up after
          the next build.
        </p>
      )}
      {missing && (
        <p>
          We don&rsquo;t have that year. <Link to="/number-ones">See the first one.</Link>
        </p>
      )}

      {all.length > 1 && (
        <nav aria-label="Years" className="box controls mb-3 p-2">
          <p className="m-0">
            {all.map((y, i) => (
              <span key={y}>
                {i > 0 && <span aria-hidden="true"> | </span>}
                {y === year ? (
                  <b aria-current="true" className="current-choice">
                    {y}
                  </b>
                ) : (
                  <Link to={numberOnesHref(y)}>{y}</Link>
                )}
              </span>
            ))}
          </p>
        </nav>
      )}

      {year !== null && (
        <section aria-labelledby="year-name">
          <h2 id="year-name" className="sub-bar">
            {year}
          </h2>
          {weeks.error && <ErrorBox error={weeks.error} />}
          {!loaded && !weeks.error && <LoadingBox what="the weeks" minHeight={600} />}
          {loaded && rows.length > 0 && (
            <>
              <p>
                {rows.length} issues, {films} different #1s. A film with a page here is a link. &ldquo;Week at #1&rdquo;
                counts the weeks in a row; a week with no #1 named breaks the run. The page number links to the scan.
              </p>
              <Weeks rows={rows} />
              <p className="text-small">
                Source: Variety&rsquo;s National Boxoffice Survey, each issue&rsquo;s page as given. Courtesy of the{' '}
                <a href="https://mediahist.org/">Media History Digital Library</a>; September 1959 to February 1960 from
                the <a href="https://archive.org/">Internet Archive</a>&rsquo;s scans.
              </p>
            </>
          )}
        </section>
      )}
    </>
  )
}
