import { Link } from "react-router";
import { FilmLink, num, str } from "../components/Cells";
import ErrorBox from "../components/ErrorBox";
import LoadingBox from "../components/LoadingBox";
import PageHead from "../components/PageHead";
import TableBox from "../components/TableBox";
import type { Row } from "../db/rows";
import { useQuery } from "../db/useQuery";
import { count, longDay, money, shortDay } from "../lib/format";
import {
  checksMissingWeekends,
  checksSummary,
  checksTotalsBackward,
  checksUnmatched,
} from "../queries";

/** How many unmatched releases the page lists (the summary counts them all). */
export const UNMATCHED_LISTED = 100;

/** Where a chart row came from, short enough for a table cell. */
const ROW_SOURCES: Record<string, string> = {
  stat695: "STAT 695 dataset",
  wayback: "Wayback Machine",
  commoncrawl: "Common Crawl",
};

const weekendLink = (day: string) => (
  <Link to={`/weekend?date=${day}`} className="whitespace-nowrap">
    {shortDay(day)}
  </Link>
);
const dollars = (v: unknown) => (num(v) === null ? "–" : money(num(v)!));

function Summary({ s }: { s: Row }) {
  const first = str(s.first_weekend);
  const latest = str(s.latest_weekend);
  const all = num(s.all_gross) ?? 0;
  const share = all > 0 ? ((num(s.unmatched_gross) ?? 0) / all) * 100 : 0;
  return (
    <TableBox label="Summary">
      <table className="grid-table w-full">
        <caption className="sr-only">Summary</caption>
        <thead>
          <tr>
            <th scope="col">Check</th>
            <th scope="col" className="num">
              Count
            </th>
            <th scope="col">Notes</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Weekend charts</th>
            <td className="num">{count(num(s.weekends) ?? 0)}</td>
            <td>
              {first && latest
                ? `${longDay(first)} to ${longDay(latest)}`
                : "–"}
            </td>
          </tr>
          <tr>
            <th scope="row">
              <a href="#missing">Weekends with no chart</a>
            </th>
            <td className="num">{count(num(s.missing_weekends) ?? 0)}</td>
            <td>Between the first chart and the latest</td>
          </tr>
          <tr>
            <th scope="row">Charts with Sunday estimates</th>
            <td className="num">{count(num(s.estimate_weekends) ?? 0)}</td>
            <td>Marked &ldquo;e&rdquo; on the weekend charts</td>
          </tr>
          <tr>
            <th scope="row">
              <a href="#backward">Running totals that went down</a>
            </th>
            <td className="num">{count(num(s.backward_rows) ?? 0)}</td>
            <td>In {count(num(s.backward_releases) ?? 0)} releases</td>
          </tr>
          <tr>
            <th scope="row">
              <a href="#unmatched">Releases not matched to a film</a>
            </th>
            <td className="num">{count(num(s.unmatched_releases) ?? 0)}</td>
            <td>{share.toFixed(2)}% of all the gross</td>
          </tr>
        </tbody>
      </table>
    </TableBox>
  );
}

function Missing({ rows, s }: { rows: Row[]; s: Row }) {
  if (rows.length === 0) {
    const first = str(s.first_weekend);
    const latest = str(s.latest_weekend);
    return (
      <p>
        None. Every weekend{" "}
        {first && latest ? `from ${longDay(first)} to ${longDay(latest)} ` : ""}
        has a chart.
      </p>
    );
  }
  return (
    <>
      <p>
        Usually this means neither the Wayback Machine nor Common Crawl kept a
        copy of that weekend&rsquo;s chart. The weekend chart page shows the
        chart before it instead.
      </p>
      <TableBox label="Weekends with no chart" maxHeight={420}>
        <table className="grid-table w-full">
          <caption className="sr-only">Weekends with no chart</caption>
          <thead>
            <tr>
              <th scope="col">From</th>
              <th scope="col">To</th>
              <th scope="col" className="num">
                Weekends
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={String(r.first_sunday)}>
                <th scope="row" className="whitespace-nowrap">
                  {shortDay(String(r.first_sunday))}
                </th>
                <td className="whitespace-nowrap">
                  {shortDay(String(r.last_sunday))}
                </td>
                <td className="num">{count(num(r.weekends) ?? 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </>
  );
}

function Backward({ rows }: { rows: Row[] }) {
  if (rows.length === 0) return <p>None.</p>;
  return (
    <TableBox label="Running totals that went down" maxHeight={560}>
      <table className="grid-table w-full">
        <caption className="sr-only">Running totals that went down</caption>
        <thead>
          <tr>
            <th scope="col">Weekend</th>
            <th scope="col">Film</th>
            <th scope="col" className="num">
              Total before
            </th>
            <th scope="col" className="num">
              Total after
            </th>
            <th scope="col" className="num">
              Down by
            </th>
            <th scope="col">From</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const label = str(r.label);
            const url = str(r.capture_url);
            const source =
              ROW_SOURCES[String(r.source)] ?? String(r.source ?? "–");
            return (
              <tr key={`${String(r.release_id)}|${String(r.weekend_end)}`}>
                <th scope="row">{weekendLink(String(r.weekend_end))}</th>
                <td>
                  <FilmLink id={r.title_id} title={r.title} />
                  {label && <span className="text-muted"> ({label})</span>}
                </td>
                <td className="num">{dollars(r.prev_total)}</td>
                <td className="num">{dollars(r.total_gross)}</td>
                <td className="num">{dollars(r.drop)}</td>
                <td className="whitespace-nowrap">
                  {url ? <a href={url}>{source}</a> : source}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </TableBox>
  );
}

function Unmatched({ rows }: { rows: Row[] }) {
  if (rows.length === 0) return <p>None.</p>;
  return (
    <TableBox label="Releases not matched to a film" maxHeight={560}>
      <table className="grid-table w-full">
        <caption className="sr-only">Releases not matched to a film</caption>
        <thead>
          <tr>
            <th scope="col" className="num">
              #
            </th>
            <th scope="col">Title as charted</th>
            <th scope="col">Distributor</th>
            <th scope="col">First weekend</th>
            <th scope="col" className="num">
              Weekends
            </th>
            <th scope="col" className="num">
              Total gross
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={String(r.release_id)}>
              <th scope="row" className="num">
                {i + 1}
              </th>
              <td>
                <FilmLink id={r.title_id} title={r.title} />
              </td>
              <td>{str(r.distributor) ?? "–"}</td>
              <td>
                {str(r.first_weekend)
                  ? weekendLink(String(r.first_weekend))
                  : "–"}
              </td>
              <td className="num">{num(r.weekends) ?? "–"}</td>
              <td className="num">{dollars(r.gross)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableBox>
  );
}

export default function Checks() {
  const summary = useQuery(checksSummary());
  const missing = useQuery(checksMissingWeekends());
  const backward = useQuery(checksTotalsBackward());
  const unmatched = useQuery(checksUnmatched({ limit: UNMATCHED_LISTED }));
  const error =
    summary.error ?? missing.error ?? backward.error ?? unmatched.error;
  const s = summary.rows?.[0];
  const ready = s && missing.rows && backward.rows && unmatched.rows;
  const unmatchedTotal = num(s?.unmatched_releases) ?? 0;

  return (
    <>
      <PageHead
        section="About"
        crumbs={[{ label: "About", to: "/about" }, { label: "Data checks" }]}
        title="Data checks"
      >
        <p>
          Some of the data isn&rsquo;t right yet. This page lists the problems
          we know about. It&rsquo;s worked out from the same tables as the rest
          of the site, so it&rsquo;s current as of the last update. The build
          runs the same checks every time.
        </p>
      </PageHead>

      {error && <ErrorBox error={error} />}
      {!error && !ready && (
        <LoadingBox what="the data checks" minHeight={600} />
      )}
      {!error && ready && (
        <>
          <h2 className="sub-bar">Summary</h2>
          <Summary s={s} />

          <h2 id="missing" className="sub-bar">
            Weekends with no chart
          </h2>
          <Missing rows={missing.rows!} s={s} />

          <h2 id="backward" className="sub-bar">
            Running totals that went down
          </h2>
          <p>
            Box Office Mojo&rsquo;s running total for a release sometimes drops
            from one weekend to the next. We don&rsquo;t know why each one
            happened, so we keep the numbers as charted. A film&rsquo;s total on
            any date uses its latest running total, so a drop can move it down
            the lists for a while.
          </p>
          <Backward rows={backward.rows!} />

          <h2 id="unmatched" className="sub-bar">
            Releases not matched to a film
          </h2>
          <p>
            We couldn&rsquo;t find these releases on Wikidata, so they have no
            director or cast, and a re-release may not be joined to its film.
            They still count on every list, under a film page of their own.
            {unmatchedTotal > unmatched.rows!.length
              ? ` Here are the ${count(unmatched.rows!.length)} biggest of ${count(unmatchedTotal)}.`
              : ""}
          </p>
          <Unmatched rows={unmatched.rows!} />
        </>
      )}
    </>
  );
}
