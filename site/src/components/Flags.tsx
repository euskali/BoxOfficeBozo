/**
 * Footnote marks that keep the data's caveats on screen (CLAUDE.md: rentals aren't grosses, and
 * the baseline and estimate flags go all the way to the UI). Each mark has screen-reader text;
 * FlagLegend explains the marks a table uses.
 */

/** † a total that includes a pre-1982 gross; ‡ one that includes pre-1982 film rentals. */
export function BaselineMark({ baseline, rental }: { baseline: unknown; rental: unknown }) {
  if (baseline !== true) return null
  const isRental = rental === true
  return (
    <sup className="flag">
      <span aria-hidden="true">{isRental ? '‡' : '†'}</span>
      <span className="sr-only">
        {isRental ? ' (includes pre-1982 film rentals, not gross)' : ' (includes a pre-1982 total)'}
      </span>
    </sup>
  )
}

/** ‡ a figure that is film rentals from a trade paper's all-time list (before 1982), not gross. */
export function RentalMark() {
  return (
    <sup className="flag">
      <span aria-hidden="true">‡</span>
      <span className="sr-only"> (film rentals, not gross)</span>
    </sup>
  )
}

/** e: an estimated weekend figure, not an actual. */
export function EstimateMark({ estimate }: { estimate: unknown }) {
  if (estimate !== true) return null
  return (
    <sup className="flag">
      <span aria-hidden="true">e</span>
      <span className="sr-only"> (estimate)</span>
    </sup>
  )
}

/** h: a holiday weekend's gross counted through the Monday (or Tuesday), not Friday to Sunday. */
export function HolidayMark({ holiday }: { holiday: unknown }) {
  if (holiday !== true) return null
  return (
    <sup className="flag">
      <span aria-hidden="true">h</span>
      <span className="sr-only"> (holiday weekend, more than three days)</span>
    </sup>
  )
}

/** f: a release's last charted total, short of the final total the run went on to. */
export function FinalMark({ short }: { short: boolean }) {
  if (!short) return null
  return (
    <sup className="flag">
      <span aria-hidden="true">f</span>
      <span className="sr-only"> (the run went on after its last chart; see its final total below)</span>
    </sup>
  )
}

/** n: a release's total from Box Office Mojo's yearly chart, with no weekend charts behind it. */
export function NoChartsMark({ show }: { show: boolean }) {
  if (!show) return null
  return (
    <sup className="flag">
      <span aria-hidden="true">n</span>
      <span className="sr-only"> (its total only: Box Office Mojo had no weekend figures for it; see below)</span>
    </sup>
  )
}

export function FlagLegend({
  baseline,
  rental,
  listed,
  estimate,
  dayEstimate,
  holiday,
}: {
  baseline?: boolean
  rental?: boolean
  /** RentalMark: rentals from Variety's all-time lists. */
  listed?: boolean
  estimate?: boolean
  /** EstimateMark on a daily gross. */
  dayEstimate?: boolean
  holiday?: boolean
}) {
  if (!baseline && !rental && !listed && !estimate && !dayEstimate && !holiday) return null
  return (
    <ul className="legend">
      {baseline && (
        <li>
          <span aria-hidden="true">†</span> Includes the film&rsquo;s total before 1982, from an archived Box Office Mojo
          page (our weekend charts start in 1982).
        </li>
      )}
      {rental && (
        <li>
          <span aria-hidden="true">‡</span> Includes a pre-1982 total of film rentals (the studio&rsquo;s share), not box
          office gross.
        </li>
      )}
      {listed && (
        <li>
          <span aria-hidden="true">‡</span> Film rentals (the studio&rsquo;s share), as printed in Variety&rsquo;s
          all-time lists, not box office gross.
        </li>
      )}
      {estimate && (
        <li>
          <span aria-hidden="true">e</span> Estimate: the archived chart we read still showed the studios&rsquo; Sunday
          estimate, not the final actual figure.
        </li>
      )}
      {dayEstimate && (
        <li>
          <span aria-hidden="true">e</span> Estimate: the archived Box Office Mojo page we read still marked the
          day&rsquo;s figure as an estimate.
        </li>
      )}
      {holiday && (
        <li>
          <span aria-hidden="true">h</span> Holiday weekend: the chart we have for it (1982 to 2016) ran through
          the holiday Monday or Tuesday, so the figure is for four or five days, not Friday to Sunday.
        </li>
      )}
    </ul>
  )
}
