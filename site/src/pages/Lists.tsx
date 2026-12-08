import { Fragment } from 'react'
import { Link, useSearchParams } from 'react-router'
import { num, str } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import TableBox from '../components/TableBox'
import type { Row } from '../db/rows'
import { useQuery } from '../db/useQuery'
import { parseDay } from '../lib/dates'
import { money, shortDay } from '../lib/format'
import { usePinned } from '../lib/view'
import { tradeList, tradeLists } from '../queries'

/** The distributors as Variety abbreviated them in its lists. */
export const COMPANIES: Record<string, string> = {
  'M-G': 'Metro-Goldwyn-Mayer',
  MGM: 'Metro-Goldwyn-Mayer',
  Metro: 'Metro-Goldwyn-Mayer',
  'MGM/UA': 'Metro-Goldwyn-Mayer and United Artists',
  'MGM-UA': 'Metro-Goldwyn-Mayer and United Artists',
  '20th': '20th Century-Fox',
  '20': '20th Century-Fox',
  Fox: '20th Century-Fox',
  '20th-Fox': '20th Century-Fox',
  Par: 'Paramount',
  'Par.': 'Paramount',
  Col: 'Columbia',
  U: 'Universal',
  Univ: 'Universal',
  'Univ.': 'Universal',
  WB: 'Warner Bros.',
  Warners: 'Warner Bros.',
  RKO: 'RKO Radio',
  UA: 'United Artists',
  BV: 'Buena Vista',
  Avemb: 'Avco Embassy',
  AvcoEmb: 'Avco Embassy',
  Rep: 'Republic',
  'E-L': 'Eagle-Lion',
  SRO: 'Selznick Releasing Organization',
  "C'rama": 'Cinerama',
}

/** The credit each scan library asks for, by the host its scans are cited from. */
const CREDITS: Record<string, { name: string; url: string; words: string }> = {
  'lantern.mediahist.org': { name: 'Media History Digital Library', url: 'https://mediahist.org/', words: 'Courtesy of the' },
  'www.worldradiohistory.com': { name: 'World Radio History', url: 'https://www.worldradiohistory.com/', words: 'Scans from' },
}

function hostOf(url: string | null): string | null {
  if (!url) return null
  try {
    return new URL(url).hostname
  } catch {
    return null
  }
}

/** The link to one list (always named, so the link keeps pointing at it when a newer one is added). */
export function listHref(publication: string, listDate: string): string {
  return `/lists?paper=${encodeURIComponent(publication)}&date=${listDate}`
}

function Company({ code }: { code: string | null }) {
  if (!code) return null
  const name = COMPANIES[code]
  return name ? <abbr title={name}>{code}</abbr> : <>{code}</>
}

/** "Ranks 1 to 60" for a run of ranks; "Further down" for the films below the top (no rank). */
function ranks(from: number | null, to: number | null): string {
  if (from === null) return 'Further down'
  return from === to || to === null ? `Rank ${from}` : `Ranks ${from} to ${to}`
}

/** The list's sources in order: one line per page it's printed on. */
function sources(rows: Row[]): { from: number | null; to: number | null; source: string; url: string | null }[] {
  const out: { from: number | null; to: number | null; source: string; url: string | null }[] = []
  for (const r of rows) {
    const rank = num(r.rank)
    const source = str(r.source) ?? ''
    const url = str(r.source_url)
    const last = out[out.length - 1]
    // the films below the top get their own lines, even on a page the top ends on
    if (last && last.source === source && last.url === url && (last.from === null) === (rank === null)) last.to = rank
    else out.push({ from: rank, to: rank, source, url })
  }
  return out
}

/** A row's key: its rank, or for a film below the top (no rank), its title. */
const rowKey = (r: Row) => (num(r.rank) === null ? `t:${String(r.title)}` : String(r.rank))

function ListTable({ rows, rentals }: { rows: Row[]; rentals: boolean }) {
  const noted = rows.filter((r) => str(r.notes))
  return (
    <>
      <TableBox label="The list">
        <table className="grid-table w-full">
          <caption className="sr-only">The list as printed, by rank</caption>
          <thead>
            <tr>
              <th scope="col" className="num">
                Rank
              </th>
              <th scope="col">Film, as printed</th>
              <th scope="col">Co.</th>
              <th scope="col" className="num">
                Year
              </th>
              <th scope="col" className="num">
                {rentals ? 'Rentals' : 'Figure'}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const id = str(r.title_id)
              const note = str(r.notes) ? noted.indexOf(r) + 1 : null
              const gap = num(r.rank) === null && (i === 0 || num(rows[i - 1]!.rank) !== null)
              return (
                <Fragment key={rowKey(r)}>
                {gap && (
                  <tr>
                    <td className="num" aria-hidden="true">
                      …
                    </td>
                    <td colSpan={4}>
                      <i>Further down the list:</i> the Disney classics, typed in for their re-release history.
                      The films between are left out.
                    </td>
                  </tr>
                )}
                <tr>
                  <th scope="row" className="num">
                    {num(r.rank) ?? <span className="sr-only">further down</span>}
                  </th>
                  <td>
                    {id ? <Link to={`/film/${encodeURIComponent(id)}`}>{String(r.title)}</Link> : String(r.title)}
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
                  <td className="num">{num(r.year) ?? ''}</td>
                  <td className="num">
                    {num(r.amount_usd) === null ? '–' : money(num(r.amount_usd)!)}
                    {!rentals && r.is_rental === true && ' r'}
                  </td>
                </tr>
                </Fragment>
              )
            })}
          </tbody>
        </table>
      </TableBox>
      {!rentals && rows.some((r) => r.is_rental === true) && (
        <p className="text-small">r = rentals, not gross.</p>
      )}
      {noted.length > 0 && (
        <>
          <h3 className="mt-3 mb-1 text-small font-bold">Notes</h3>
          <ol className="mt-0 list-decimal pl-6 text-small">
            {noted.map((r, i) => (
              <li key={rowKey(r)} id={`note-${i + 1}`}>
                {num(r.rank) === null ? '' : `#${num(r.rank)} `}
                {String(r.title)}: {str(r.notes)}
              </li>
            ))}
          </ol>
        </>
      )}
    </>
  )
}

export default function Lists() {
  const [params] = useSearchParams()
  const lists = useQuery(tradeLists())
  const all = lists.rows ?? []
  const askedPaper = params.get('paper')
  const askedDate = parseDay(params.get('date'))
  const chosen =
    all.find((l) => (askedPaper === null || l.publication === askedPaper) && (askedDate === null || l.list_date === askedDate)) ??
    null
  const missing = lists.rows !== undefined && all.length > 0 && chosen === null
  const shown = chosen ?? (missing ? null : all[0] ?? null)
  // the address names the list shown (the newest, when none was asked for), so it can be shared
  usePinned(shown && !missing ? { paper: String(shown.publication), date: String(shown.list_date) } : null)
  const list = useQuery(
    shown ? tradeList({ publication: String(shown.publication), listDate: String(shown.list_date) }) : null,
  )
  const loaded = list.rows !== undefined && !list.stale
  const rows = loaded ? list.rows! : []
  const rentals = shown?.all_rentals === true
  const whole = shown?.whole_list !== false
  const name = shown ? `${String(shown.publication)}, ${shortDay(String(shown.list_date))}` : null
  // the picker: each paper's lists oldest first, by year (by date when a paper has two in a year)
  const papers = [...new Set(all.map((l) => String(l.publication)))].sort()
  const credits = [...new Set(rows.map((r) => hostOf(str(r.source_url))))].flatMap((h) => (h && CREDITS[h] ? [CREDITS[h]] : []))

  return (
    <>
      <PageHead
        section="Lists"
        crumbs={[{ label: 'Old all-time lists', to: '/lists' }, ...(name ? [{ label: name }] : [])]}
        title="Old all-time lists"
      >
        <p>
          Before there were weekend charts, the trade papers kept score. Once a year Variety printed a list of the
          biggest films of all time. We type these lists in from scans of the old issues, as printed, misprints and
          all.
        </p>
      </PageHead>

      {lists.error && <ErrorBox error={lists.error} />}
      {!lists.rows && !lists.error && <LoadingBox what="the lists" minHeight={600} />}
      {lists.rows && all.length === 0 && (
        <p>
          The lists aren&rsquo;t here yet. They&rsquo;re added when the site is built, so they will show up after the
          next build.
        </p>
      )}
      {missing && (
        <p>
          There&rsquo;s no list from that date. <Link to="/lists">See the newest one.</Link>
        </p>
      )}

      {all.length > 1 && (
        <nav aria-label="Lists" className="box controls mb-3 p-2">
          {papers.map((paper) => {
            const mine = all.filter((l) => String(l.publication) === paper).reverse()
            const years = mine.map((l) => String(l.list_date).slice(0, 4))
            return (
              <p key={paper} className="m-0">
                <span className="font-bold">{paper}:</span>{' '}
                {mine.map((l, i) => {
                  const day = String(l.list_date)
                  const label = years.filter((y) => y === years[i]).length > 1 ? shortDay(day) : years[i]
                  const full = `${paper}, ${shortDay(day)}`
                  return (
                    <span key={day}>
                      {i > 0 && <span aria-hidden="true"> | </span>}
                      {l === shown ? (
                        <b aria-current="true" aria-label={full} className="current-choice">
                          {label}
                        </b>
                      ) : (
                        <Link to={listHref(paper, day)} aria-label={full}>
                          {label}
                        </Link>
                      )}
                    </span>
                  )
                })}
              </p>
            )
          })}
        </nav>
      )}

      {shown && (
        <section aria-labelledby="list-name">
          <h2 id="list-name" className="sub-bar">
            {name}: {String(shown.list_title)}
          </h2>
          <p>
            {whole ? (
              <>
                {num(shown.films)} films with {money(num(shown.smallest) ?? 0)} or more
                {rentals ? ' in rentals' : ''}.
              </>
            ) : (
              <>
                Only the top of this list is typed in here: {num(shown.films)} films
                {(num(shown.further_down) ?? 0) > 0
                  ? `, and ${num(shown.further_down)} from further down, for the Disney classics’ re-release history`
                  : ''}
                .
              </>
            )}{' '}
            {num(shown.on_site) === 0 ? 'None' : num(shown.on_site)} of them{' '}
            {num(shown.on_site) === 1 ? 'has' : 'have'} a page here; their titles are links. Our charts start in 1982,
            so an older film has a page only if it came back to theaters after that or we have a total for it.
          </p>
          {rentals && (
            <div className="box mb-3 p-2">
              <p className="m-0">
                <b>Rentals, not grosses.</b> These figures are what the theaters paid the distributors, in the U.S. and
                Canada: their share of the ticket sales, not the ticket sales. A film&rsquo;s gross was always more. So
                these can&rsquo;t be ranked with the grosses on the rest of the site. Before 1982 the{' '}
                <Link to={`/leaderboard?date=${String(shown.list_date)}`}>leaderboard</Link> ranks these rentals on
                their own, until the weekend charts start.
              </p>
            </div>
          )}
          {list.error && <ErrorBox error={list.error} />}
          {!loaded && !list.error && <LoadingBox what="the list" minHeight={600} />}
          {loaded && rows.length > 0 && (
            <>
              <ListTable rows={rows} rentals={rentals} />
              <h3 className="mt-3 mb-1 text-small font-bold">Source</h3>
              <ul className="mt-0 list-disc pl-6 text-small">
                {sources(rows).map((s, i) => (
                  <li key={i}>
                    {ranks(s.from, s.to)}: {s.source}
                    {s.url && (
                      <>
                        {' '}
                        (<a href={s.url}>the scan</a>)
                      </>
                    )}
                  </li>
                ))}
              </ul>
              {credits.map((c) => (
                <p key={c.name} className="text-small">
                  {c.words} <a href={c.url}>{c.name}</a>.
                </p>
              ))}
            </>
          )}
        </section>
      )}
    </>
  )
}
