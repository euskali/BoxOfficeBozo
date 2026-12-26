import type { Row } from '../db/rows'
import { count, longDay, money, pctChange, shortDay } from '../lib/format'
import type { Day } from '../queries'
import { byRelease, num, ReleaseRow, str } from './Cells'
import TableBox from './TableBox'

/** The overseas run's columns: Weekend, Rank, Gross, Change, Territories, To date, Week. */
const RUN_COLUMNS = 7
/** The markets' columns: Market, Distributor, Opened, Opening, Total, As of. */
const MARKET_COLUMNS = 6

const FOREIGN_TOTAL = '00'

/** intl_markets.page of rows from the new site's title page: lifetime totals, with no distributors. */
const TITLE_PAGE = 'title_page'

/** The links to the archived pages the rows came from, numbered. */
function Captures({ rows }: { rows: Row[] }) {
  const captures = [...new Set(rows.map((r) => str(r.capture_url)).filter((u): u is string => u !== null))]
  if (!captures.length) return null
  return (
    <>
      {' '}
      (
      {captures.map((u, i) => (
        <span key={u}>
          {i > 0 && ', '}
          <a href={u}>capture {i + 1}</a>
        </span>
      ))}
      )
    </>
  )
}

/** The overseas weekend on or before the page's date, and the film's overseas gross to date after it. */
export function overseasOn(rows: Row[], asOf: Day | undefined): Row | null {
  if (!asOf) return null
  let best: Row | null = null
  for (const r of rows) {
    const end = str(r.weekend_end)
    if (end && end <= asOf && (best === null || end >= str(best.weekend_end)!)) best = r
  }
  return best
}

/**
 * A line saying where the film stood overseas on the page's date: its overseas gross to date after
 * the last overseas weekend by then (the original release's, or the release then running).
 */
export function OverseasOn({ rows, asOf }: { rows: Row[]; asOf: Day | undefined }) {
  if (!asOf || !rows.length) return null
  const r = overseasOn(rows, asOf)
  if (!r) {
    return (
      <p>
        On {longDay(asOf)} it hadn&rsquo;t opened overseas yet (its first overseas weekend was{' '}
        {shortDay(str(rows[0]!.weekend_start)!)}).
      </p>
    )
  }
  return (
    <p>
      On {longDay(asOf)} it had grossed <b>{num(r.to_date) === null ? '–' : money(num(r.to_date)!)}</b> overseas
      {str(r.label) ? ` (${String(r.label)})` : ''}, after the weekend of {shortDay(str(r.weekend_start)!)}
      {num(r.week) !== null ? `, its week ${num(r.week)} abroad` : ''}.
    </p>
  )
}

/**
 * A film's overseas run (film_intl_weekends.sql), weekend by weekend: the weekend on or before the
 * page's date highlighted, each release's weekends under a row naming it when there are two.
 */
export function OverseasRun({ rows, highlight }: { rows: Row[]; highlight: Day | null }) {
  const groups = byRelease(rows)
  const multi = groups.length > 1
  return (
    <>
      <TableBox label="Overseas weekend by weekend" maxHeight={480}>
        <table className="grid-table w-full">
          <caption className="sr-only">Every overseas weekend Box Office Mojo had for the film</caption>
          <thead>
            <tr>
              <th scope="col">Weekend</th>
              <th scope="col" className="num">
                Rank
              </th>
              <th scope="col" className="num">
                Weekend gross
              </th>
              <th scope="col" className="num">
                Change
              </th>
              <th scope="col" className="num">
                Territories
              </th>
              <th scope="col" className="num">
                Overseas total
              </th>
              <th scope="col" className="num">
                Week
              </th>
            </tr>
          </thead>
          {groups.map((g) => (
            <tbody key={g.id}>
              {multi && <ReleaseRow label={g.label} columns={RUN_COLUMNS} />}
              {g.rows.map((r) => {
                const start = str(r.weekend_start)!
                const end = str(r.weekend_end)
                return (
                  <tr key={`${start}:${String(r.release_id)}`} className={end === highlight ? 'hl' : undefined}>
                    <th scope="row" className="whitespace-nowrap">
                      {shortDay(start)}
                    </th>
                    <td className="num">{num(r.rank) ?? '–'}</td>
                    <td className="num">{num(r.weekend_gross) === null ? '–' : money(num(r.weekend_gross)!)}</td>
                    <td className="num">{pctChange(num(r.weekend_gross), num(r.lw_gross)) ?? '–'}</td>
                    <td className="num">{num(r.territories) === null ? '–' : count(num(r.territories)!)}</td>
                    <td className="num">{num(r.to_date) === null ? '–' : money(num(r.to_date)!)}</td>
                    <td className="num">{num(r.week) ?? '–'}</td>
                  </tr>
                )
              })}
            </tbody>
          ))}
        </table>
      </TableBox>
      <p className="text-small">
        Source: the film&rsquo;s overseas weekends on the old Box Office Mojo site, archived in the Wayback Machine
        <Captures rows={rows} />. Rank is its place on that weekend&rsquo;s overseas chart; territories are the
        countries it played in. The overseas total is as the page gave it, so it can dip when a country&rsquo;s figure
        was revised.
      </p>
    </>
  )
}

/**
 * A film's overseas markets (film_intl_markets.sql): each release's Foreign total, then its markets,
 * biggest first, under a row naming the release when there are two. A film read from its title page has
 * no distributors, and no opening days either when it was released more than once: those columns go.
 */
export function OverseasMarkets({ rows }: { rows: Row[] }) {
  const groups = byRelease(rows)
  const multi = groups.length > 1
  const lifetime = rows.every((r) => str(r.page) === TITLE_PAGE)
  const dated = !lifetime || rows.some((r) => str(r.release_date) !== null || num(r.opening) !== null)
  const columns = MARKET_COLUMNS - (lifetime ? 1 : 0) - (dated ? 0 : 2)
  return (
    <>
      <TableBox label="Overseas by market" maxHeight={480}>
        <table className="grid-table w-full">
          <caption className="sr-only">The film&rsquo;s gross in each overseas market</caption>
          <thead>
            <tr>
              <th scope="col">Market</th>
              {!lifetime && <th scope="col">Distributor</th>}
              {dated && <th scope="col">Opened</th>}
              {dated && (
                <th scope="col" className="num">
                  Opening
                </th>
              )}
              <th scope="col" className="num">
                Total
              </th>
              <th scope="col">As of</th>
            </tr>
          </thead>
          {groups.map((g) => (
            <tbody key={g.id}>
              {multi && <ReleaseRow label={g.label} columns={columns} />}
              {g.rows.map((r) => {
                const total = str(r.country_code) === FOREIGN_TOTAL
                const asOf = str(r.as_of)
                return (
                  <tr key={`${String(r.release_id)}:${String(r.country_code)}:${String(r.country)}`}>
                    <th scope="row">{total ? <b>All overseas</b> : String(r.country)}</th>
                    {!lifetime && <td>{str(r.distributor) ?? '–'}</td>}
                    {dated && (
                      <td className="whitespace-nowrap">{str(r.release_date) ? shortDay(str(r.release_date)!) : '–'}</td>
                    )}
                    {dated && <td className="num">{num(r.opening) === null ? '–' : money(num(r.opening)!)}</td>}
                    <td className="num">
                      {num(r.total) === null ? '–' : total ? <b>{money(num(r.total)!)}</b> : money(num(r.total)!)}
                    </td>
                    <td className="whitespace-nowrap">{r.is_final === true ? 'Final' : asOf ? shortDay(asOf) : '–'}</td>
                  </tr>
                )
              })}
            </tbody>
          ))}
        </table>
      </TableBox>
      {lifetime ? (
        <p className="text-small">
          Source: the film&rsquo;s page on Box Office Mojo, archived in the Wayback Machine
          <Captures rows={rows} />. Each total is everything the film had made there by the day the page was archived,
          every release together. Box Office Mojo doesn&rsquo;t track every country, so the markets can add up to more or
          less than the overseas total.
        </p>
      ) : (
        <p className="text-small">
          Source: the film&rsquo;s Foreign tab on the old Box Office Mojo site, archived in the Wayback Machine
          <Captures rows={rows} />. Each total is the last one Box Office Mojo had for the market, on the date given
          (&ldquo;Final&rdquo; when it was marked final), so the markets can add up to more or less than the overseas
          total.
        </p>
      )}
    </>
  )
}
