import { Link } from 'react-router'
import PageHead from '../components/PageHead'
import TmdbCredit from '../components/TmdbCredit'
import SectionBar from '../components/SectionBar'
import TableBox from '../components/TableBox'
import { REPO_URL } from '../lib/links'
import { FALLBACK_BILLED } from '../queries'
import { SOURCES } from '../sources'

export const MILESTONES = [
  { id: 'M0', name: 'Scaffold', status: 'Done' },
  { id: 'M1', name: 'Ingest 1982–2016', status: 'Done' },
  { id: 'M2', name: 'Ingest 2017 → present', status: 'Done' },
  { id: 'M3', name: 'Identity matching', status: 'Done' },
  { id: 'M4', name: 'Credits & people', status: 'Done' },
  { id: 'M5', name: 'Inflation & admissions', status: 'Done' },
  { id: 'M6', name: 'Ranking engine', status: 'Done' },
  { id: 'M7', name: 'Site', status: 'Done' },
  { id: 'M8', name: 'Data notes & launch', status: 'Done' },
]

/** The FAQ's widest line, so it fits a 375 px phone in the .notes box. */
export const NOTES_WIDTH = 56

/** Word-wrap `text` to NOTES_WIDTH: the first line starts with `first`, the rest with `rest`. */
export function wrap(text: string, first: string, rest: string): string {
  const lines: string[] = []
  let line = first
  let empty = true
  for (const word of text.split(/\s+/).filter(Boolean)) {
    if (!empty && line.length + 1 + word.length > NOTES_WIDTH) {
      lines.push(line)
      line = rest + word
    } else {
      line += (empty ? '' : ' ') + word
    }
    empty = false
  }
  lines.push(line)
  return lines.join('\n')
}

const SOURCE_NOTES = SOURCES.map((s) => wrap(`${s.label}: ${s.gives} Terms: ${s.terms}.`, '   * ', '     ')).join('\n')

export const FAQ = `BOXOFFICEBOZO DATA NOTES
========================

Q: What is this?
A: A free, non-commercial hobby site of domestic box
   office history. Pick any date since 1982 and see
   the all-time lists as they stood that day.

Q: Why do I log in with Discord?
A: The site is open to the members of one Discord
   server. Logging in asks Discord one thing: whether
   you're in that server. The site stores nothing
   about you. Cloudflare, which hosts it, keeps its
   usual traffic records (your IP address, browser
   and the pages you load), and the site's owner can
   see about a week of them.

Q: What does "domestic" mean?
A: The United States and Canada together, as the
   weekend charts count it. Everything is domestic
   except the Worldwide page and the Overseas part
   of a film's page.

Q: Where do the worldwide grosses come from?
A: From Box Office Mojo's worldwide charts, as the
   Wayback Machine saved them: a chart a year since
   1989, and the top 400 of its lifetime chart. The
   old site's charts (1989-2018) gave millions to one
   decimal, so those figures are rounded. Films in
   the lifetime top 400 use its figure, which counts
   every run. The rest add up the yearly charts
   they're on. Box Office Mojo didn't track every
   country, so international figures for older films
   are often low. None are adjusted for inflation.

Q: Where do a film's overseas figures come from?
A: From the Foreign tab of its page on the old Box
   Office Mojo site, as the Wayback Machine saved it
   before the site moved in 2019: each country's
   opening and total, and, where that was saved too,
   the overseas run weekend by weekend. Films with
   no saved Foreign tab, and all that opened since
   the move, use their page on the new site: each
   country's total up to the day the page was saved.
   The pages are read a batch at a time, newer films
   first, so some haven't been filled in yet.

Q: Where do the numbers come from, and on what terms?
A: Nearly every box office figure is Box Office Mojo's,
   read from copies of its charts. We never fetch Box
   Office Mojo, IMDb or The Numbers themselves, and we
   publish figures and our own sums, not their pages.
   Every source the site uses:
${SOURCE_NOTES}
   The Data Notice (link below) sets out each one's
   terms.

Q: Are these final figures or estimates?
A: Studios report a weekend's gross as an estimate on
   Sunday and the actual figure on Monday. From 2017
   we read an archived chart captured more than a week
   after the weekend, when it shows actuals. Where the
   archive only kept the Sunday estimate, the figure
   is marked "e". The 1982-2016 charts are as Box
   Office Mojo had them in March 2017.

Q: What do the three measures mean?
A: NOMINAL $     Gross in the dollars of the day.
   CPI-ADJ. $    Each weekend's gross deflated by that
                 month's CPI-U, shown in today's dollars
                 (or the chosen date's).
   EST. TICKETS  Each weekend's gross divided by that
                 year's average ticket price. Years with
                 no published price are estimated.

Q: Why do CPI dollars and tickets rank films
   differently?
A: CPI-U follows consumer prices in general. Tickets
   follow what a cinema seat cost that year. Where the
   two moved apart, the lists differ. Both are our own
   estimates, not official figures.

Q: Why is an older film missing, or so low?
A: Our weekend charts begin in January 1982. A film
   released before then counts only its runs from
   1982 on, unless we have a sourced total for its
   earlier runs: a baseline, marked with a dagger.

Q: How do baselines work?
A: A baseline is a film's domestic gross before 1982,
   copied from an archived Box Office Mojo page (its
   release summary, or its own page if it never came
   back) and cited. It counts from January 1, 1982,
   and the charts from then on add to it. A
   baseline's tickets come from Box Office Mojo's
   published estimate of its tickets where there is
   one, else from its release year's average price.
   About 145 older films have one: the bigger pre-1982
   hits on Box Office Mojo's all-time charts. An
   older film that came back to our charts gets one
   from the Original Release row of its archived Box
   Office Mojo title page, when the page has a US
   figure from before 1982. Failing that, Variety's
   figure can be its baseline: from Variety's
   all-time list, or its list of the year's big
   films. Variety's figures are film rentals (what
   distributors got back), not gross, so those
   totals and their tickets run low, and they're
   marked with a double dagger. To rank the
   leaderboard without them, pick "Leave them out"
   next to Film rentals.

Q: What are the old all-time lists?
A: Each January, Variety printed a list of the top
   films of all time. We type these lists in from
   scans in the Media History Digital Library and
   World Radio History, as printed, and link the
   films we have pages for. Their figures are
   rentals, not grosses, so they're ranked apart
   from ours: before 1982 the leaderboard and the
   film pages rank by them, marked with a double
   dagger, and from 1982 by gross. Each list's #1
   is on the Every #1 page, drawn dashed.

Q: What about re-releases?
A: Re-issues, anniversary runs and special editions
   add to the film's lifetime total, as Box Office
   Mojo counts them. We spot them by their chart
   titles (words like "Re-issue" or "Special
   Edition", or a 3D or IMAX tag) or by Box Office
   Mojo's own re-release label, and group the rest by
   hand, each with a citation. Each film page lists
   its releases and every weekend it charted.
   Before 1982 we only have Variety's January lists:
   a re-issue's money shows up as a step on the
   first list that has it.

Q: Why is a film's total more than its last chart?
A: Most runs kept playing after they left the
   weekend chart. Box Office Mojo's yearly charts
   and release pages give a run's final total, and
   we add the rest on the weekend after its last
   chart, since no source says when it came in.
   The film page says so under its releases.

Q: How are career totals worked out?
A: A director's total adds up every film they
   directed. An actor's adds up the films they
   star in: the ones whose Starring list on
   Wikipedia names them, however long it is. For a
   film whose page has no Starring list, it's the
   top ${FALLBACK_BILLED} in Wikidata's cast order.

Q: What's still missing or rough?
A: * Films released before 1982 without a baseline
     count only their later runs.
   * Some older films' baselines are Variety's film
     rentals, not gross, so their totals run low.
     The leaderboard can leave them out.
   * Most runs that left the chart before they ended
     count only what they had made by then.
   * A few re-issues of pre-1982 films aren't joined
     to their film yet, so they show as films of their
     own.
   * Years with no published average ticket price are
     interpolated, and years after the latest
     published one (2022) take its price grown with
     CPI-U, so recent ticket counts are estimates.
   * The latest weekends use the latest CPI month BLS
     has published, until the next one is out. A
     month BLS never published is filled in between
     its neighbours.
   * Many 1982-2016 chart rows have no theater count.
     The tables show a dash. The ones of 1,000 or more
     are read from the archived Box Office Mojo charts
     where the Wayback Machine has them. The theater
     record charts leave out a weekend with any count
     still missing.
   * Daily grosses start in 2002 and cover films that
     grossed $1 million or more. A film whose Box
     Office Mojo page the Wayback Machine never saved
     is left off the daily charts, and one saved
     before its run ended has only the days up to then.
   * Box Office Mojo's own running totals sometimes go
     down from one weekend to the next. We keep them
     as charted. The Data checks page lists them.
   * Cast lists come from Wikidata and can be
     incomplete. A star Wikipedia lists but Wikidata
     doesn't have won't show up.
   * Some releases, mostly small ones, couldn't be
     matched to a Wikidata film. They still get a page
     of their own, and the Data checks page lists them.

Q: What is Blank Check mode?
A: Blank Check with Griffin & David is a podcast that
   goes through directors' filmographies. Turn the mode
   on in the sidebar and every film it has covered gets
   a mark with its episode: red for the main feed, blue
   for Patreon. The list of episodes comes from the
   Blank Check wiki. Each covered film also gets a Box
   Office Game page: the top ten on the weekend it
   opened, with hints for each film. We're not
   affiliated with the podcast, its hosts or its wiki.

Q: I found a mistake, or want something removed.
A: Please open a "Takedown or correction request"
   issue on GitHub (link below), or reach the
   maintainer through their GitHub profile. Accepted
   takedowns are left out of the next build.`

export default function About() {
  return (
    <>
      <PageHead section="About" crumbs={[{ label: 'About' }]} title="About BoxOfficeBozo and its data">
        <p>
          BoxOfficeBozo is a free hobby site made by someone who likes box office charts. It isn&rsquo;t
          affiliated with IMDb, Box Office Mojo, The Numbers or the Blank Check podcast. The notes below say where
          the numbers come from and what&rsquo;s still missing.
        </p>
      </PageHead>

      <pre className="notes">{FAQ}</pre>

      <p>
        See the <Link to="/about/checks">data checks</Link> for the problems we know about. Read the full{' '}
        <a href={`${REPO_URL}/blob/main/DATA_NOTICE.md`}>Data Notice</a>, the{' '}
        <a href={`${REPO_URL}/blob/main/docs/DATA_SOURCES.md`}>data sources</a>, or{' '}
        <a href={`${REPO_URL}/issues/new?template=takedown.md`}>report a problem</a>.
      </p>
      <TmdbCredit />

      <SectionBar>Construction progress</SectionBar>
      <TableBox label="Construction progress">
        <table className="grid-table w-full">
          <caption>Construction progress</caption>
          <thead>
            <tr>
              <th scope="col">Milestone</th>
              <th scope="col">Name</th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {MILESTONES.map((m) => (
              <tr key={m.id}>
                <th scope="row">{m.id}</th>
                <td>{m.name}</td>
                <td>{m.status === 'Done' ? <b>✓ Done</b> : m.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </>
  )
}
