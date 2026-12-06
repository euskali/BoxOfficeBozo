import { useMemo } from 'react'
import { Link, useSearchParams } from 'react-router'
import { EpisodeMark } from '../components/BcMark'
import { FilmLink, num, str } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import TableBox from '../components/TableBox'
import type { Row } from '../db/rows'
import { useQuery } from '../db/useQuery'
import { FEED_NAMES, setBlankCheckMode, useBlankCheckMode, WIKI, type Feed } from '../lib/blankCheck'
import { money, shortDay } from '../lib/format'
import { blankCheckFilms } from '../queries'

const FEEDS: Feed[] = ['main', 'patreon', 'other']
const HEADINGS: Record<Feed, string> = {
  main: 'Main feed',
  patreon: 'Patreon',
  other: 'Bonus episodes',
}
const LIST_PAGE = 'List_of_Films_Covered_on_the_Podcast'

function isFeed(s: string | null): s is Feed {
  return s === 'main' || s === 'patreon' || s === 'other'
}

function FeedTable({ feed, rows }: { feed: Feed; rows: Row[] }) {
  return (
    <TableBox label={`${HEADINGS[feed]} episodes`}>
      <table className="grid-table w-full">
        <caption className="sr-only">Films covered on the Blank Check {FEED_NAMES[feed]}, newest episode first</caption>
        <thead>
          <tr>
            <th scope="col">Ep.</th>
            <th scope="col">Film</th>
            <th scope="col" className="num">
              Year
            </th>
            <th scope="col">Series</th>
            <th scope="col">Opened</th>
            <th scope="col" className="num">
              Total gross
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const id = str(r.title_id)
            const opened = str(r.opening_weekend)
            const rank = num(r.opening_rank)
            const total = num(r.cume_nominal)
            const ep = {
              episode: String(r.episode),
              episodeNo: num(r.episode_no),
              feed,
              series: str(r.series),
              page: str(r.page),
            }
            return (
              <tr key={`${ep.episode}|${String(r.wiki_title)}`}>
                <td className="whitespace-nowrap">
                  <EpisodeMark e={ep} />
                </td>
                <td>
                  {id ? <FilmLink id={id} title={r.title} marks={false} /> : String(r.wiki_title)}
                  {str(r.note) && <span className="text-muted"> ({str(r.note)})</span>}
                </td>
                <td className="num">{num(r.year) ?? num(r.wiki_year) ?? '–'}</td>
                <td>{ep.series ?? ''}</td>
                <td className="whitespace-nowrap">
                  {opened ? (
                    <>
                      <Link to={`/weekend?date=${opened}`}>{shortDay(opened)}</Link>
                      {rank !== null && <> at #{rank}</>}
                    </>
                  ) : id && (num(r.year) ?? Infinity) < 1982 ? (
                    <span className="text-muted">before 1982</span>
                  ) : id ? (
                    '–'
                  ) : (
                    <span className="text-muted">not matched</span>
                  )}
                </td>
                <td className="num">{total === null ? '–' : money(total)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </TableBox>
  )
}

export default function BlankCheck() {
  const [params] = useSearchParams()
  const asked = params.get('feed')
  const only = isFeed(asked) ? asked : null
  const on = useBlankCheckMode()
  const q = useQuery(blankCheckFilms())
  const byFeed = useMemo(() => {
    const out = new Map<Feed, Row[]>()
    for (const r of q.rows ?? []) {
      const feed = isFeed(str(r.feed)) ? (str(r.feed) as Feed) : 'other'
      const list = out.get(feed) ?? []
      list.push(r)
      out.set(feed, list)
    }
    for (const list of out.values()) list.sort((a, b) => (num(b.episode_no) ?? -1) - (num(a.episode_no) ?? -1))
    return out
  }, [q.rows])
  const feeds = FEEDS.filter((f) => byFeed.has(f) && (only === null || only === f))
  const matched = (q.rows ?? []).filter((r) => str(r.title_id)).length

  return (
    <>
      <PageHead
        section="Blank Check"
        crumbs={[{ label: 'Blank Check', to: only ? '/blankcheck' : undefined }, ...(only ? [{ label: HEADINGS[only] }] : [])]}
        title="Films covered on Blank Check"
      >
        <p>
          Every film on the <a href={`${WIKI}${LIST_PAGE}`}>Blank Check wiki&rsquo;s list</a>, newest episode first,
          with how it opened and what it made. Each film that opened in our charts has a Box Office Game: the top ten
          of its opening weekend, linked from the film&rsquo;s page.
        </p>
        <p className="text-small">
          BoxOfficeBozo isn&rsquo;t affiliated with Blank Check with Griffin &amp; David, its hosts or its wiki.
        </p>
        <p>
          Blank Check mode is {on ? 'on' : 'off'}.{' '}
          <button type="button" className="link-button" onClick={() => setBlankCheckMode(!on)}>
            {on ? 'Turn it off' : 'Turn it on'}
          </button>{' '}
          {on
            ? 'and covered films keep their episode marks everywhere on the site.'
            : 'to mark covered films everywhere on the site.'}
        </p>
      </PageHead>

      <div className="box controls mb-3 p-2">
        <p className="m-0">
          <span className="font-bold">Show:</span>{' '}
          {only === null ? (
            <b aria-current="true" className="current-choice">
              Both feeds
            </b>
          ) : (
            <Link to="/blankcheck">Both feeds</Link>
          )}
          {(['main', 'patreon'] as Feed[]).map((f) => (
            <span key={f}>
              <span aria-hidden="true"> | </span>
              {only === f ? (
                <b aria-current="true" className="current-choice">
                  {HEADINGS[f]}
                </b>
              ) : (
                <Link to={`/blankcheck?feed=${f}`}>{HEADINGS[f]}</Link>
              )}
            </span>
          ))}
          <span aria-hidden="true"> | </span>
          <Link to="/game">Any weekend&rsquo;s game</Link>
        </p>
      </div>

      {q.error && <ErrorBox error={q.error} />}
      {!q.rows && !q.error && <LoadingBox what="the Blank Check list" minHeight={600} />}
      {q.rows && q.rows.length === 0 && (
        <p>
          The list isn&rsquo;t here yet. It&rsquo;s read from the wiki when the site is built, so it will show up after
          the next build.
        </p>
      )}
      {q.rows && q.rows.length > 0 && (
        <p className="text-small">
          {q.rows.length} episodes, {matched} of them matched to a film in our charts. Episode numbers link to the
          wiki. TV episodes, shorts and films we couldn&rsquo;t match are listed without a link.
        </p>
      )}

      {feeds.map((feed) => (
        <section key={feed} aria-labelledby={`bc-${feed}`}>
          <h2 id={`bc-${feed}`} className="sub-bar">
            {HEADINGS[feed]} ({byFeed.get(feed)!.length})
          </h2>
          <FeedTable feed={feed} rows={byFeed.get(feed)!} />
        </section>
      ))}

      {q.rows && q.rows.length > 0 && (
        <p className="text-small">
          The episode list is from the <a href={WIKI}>Blank Check wiki</a> on Fandom, under CC BY-SA. BoxOfficeBozo
          isn&rsquo;t connected to the podcast or the wiki.
        </p>
      )}
    </>
  )
}
