import { Fragment } from 'react'
import { Link } from 'react-router'
import { listHref } from '../pages/Lists'
import type { Row } from '../db/rows'
import { shortDay } from '../lib/format'
import { num } from './Cells'

/** A film on many lists: each paper's lists by year, with its rank on each, the year linked to the list. */
export default function ListRanks({ lists }: { lists: Row[] }) {
  const papers = [...new Set(lists.map((l) => String(l.publication)))]
  return (
    <>
      {papers.map((paper) => {
        const mine = lists.filter((l) => String(l.publication) === paper)
        const rentals = mine.every((l) => l.is_rental === true)
        return (
          <span key={paper} className="block">
            {paper}
            {rentals ? ' (rentals, not gross)' : ''}:{' '}
            {mine.map((l, i) => (
              // the comma and space go between the spans, so the line can break there
              <Fragment key={`${String(l.list_date)}|${String(l.list_title)}`}>
                {i > 0 && ', '}
                <span className="whitespace-nowrap">
                  <Link to={listHref(paper, String(l.list_date), false)} aria-label={`${paper}, ${shortDay(String(l.list_date))}`}>
                    {String(l.list_date).slice(0, 4)}
                  </Link>{' '}
                  #{num(l.rank)}
                </span>
              </Fragment>
            ))}
          </span>
        )
      })}
    </>
  )
}
