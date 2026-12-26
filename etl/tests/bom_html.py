"""Synthetic Box Office Mojo pages and archive answers for tests.

Hand-written to mimic the structure of the real pages (see
boffo_etl.sources.bom_pages); none of this is copied from real pages, and the
films and figures are invented.
"""

from __future__ import annotations

import gzip
import json
from datetime import date, timedelta


def money(v: int | None) -> str:
    return "-" if v is None else f"${v:,}"


def num(v: int | None) -> str:
    return "-" if v is None else f"{v:,}"


NEW_HEADER = [
    ("Rank", "Rank"), ("Rank Last Week", "LW"), ("Release", "Release"), ("Weekend Gross", "Gross"),
    ("Gross Change/Week", "%± LW"), ("Number of Theaters", "Theaters"), ("Number of Theaters Change", "Change"),
    ("Per Theater Average Gross", "Average"), ("Total Gross", "Total Gross"),
    ("Number of Weeks In Release", "Weeks"), ("Distributor", "Distributor"),
    ("Is New This Week", "New This Week"), ("Estimated", "Estimated"),
]


def new_weekend_page(year: int, week: int, dates_text: str, rows: list[dict], *, area: str = "Domestic",
                     table: bool = True) -> str:
    """A new-style weekend chart. Row keys: rank, rl, title, gross, total, and optionally
    lw, label, theaters, weeks, dist, new, est."""
    head = "".join(
        f'<th class="a-text-right mojo-sortable-column"><a class="a-link-normal" title="{t}" href="?sort=x">'
        f'<span class="a-color-state">{v}</span></a></th>'
        for t, v in NEW_HEADER
    )
    body = []
    for r in rows:
        cls = []
        if r.get("new"):
            cls.append("mojo-annotation-isNewThisWeek")
        if r.get("est"):
            cls.append("mojo-annotation-isEstimated")
        label = (f'<div class="a-section a-spacing-none"><span class="a-size-small a-color-secondary">'
                 f'{r["label"]}</span></div>') if r.get("label") else ""
        link = (f'<a class="a-link-normal" href="/release/{r["rl"]}/?ref_=bo_we_table_1">{r["title"]}</a>'
                if r.get("rl") else r["title"])
        dist = (f'<a class="a-link-normal" target="_blank" href="https://pro.imdb.com/company/co0000001/'
                f'boxoffice/?view=releases">{r["dist"]}<svg class="mojo-new-window-svg" viewBox="0 0 32 32">'
                f'<path d="M24,15"></path></svg></a>') if r.get("dist") else "-"
        body.append(
            f'<tr class="{" ".join(cls)}">'
            f'<td class="a-text-right mojo-header-column mojo-field-type-rank">{r["rank"]}</td>'
            f'<td class="a-text-right mojo-field-type-positive_integer">{r.get("lw", "-")}</td>'
            f'<td class="a-text-left mojo-field-type-release mojo-cell-wide">{link}{label}</td>'
            f'<td class="a-text-right mojo-field-type-money mojo-estimatable">{money(r["gross"])}</td>'
            f'<td class="a-text-right mojo-field-type-percent_delta">-</td>'
            f'<td class="a-text-right mojo-field-type-positive_integer">{num(r.get("theaters"))}</td>'
            f'<td class="a-text-right mojo-field-type-integer">-</td>'
            f'<td class="a-text-right mojo-field-type-money">$1,000</td>'
            f'<td class="a-text-right mojo-field-type-money mojo-estimatable">{money(r["total"])}</td>'
            f'<td class="a-text-right mojo-field-type-positive_integer">{num(r.get("weeks"))}</td>'
            f'<td class="a-text-left mojo-field-type-release_studios">{dist}</td>'
            f'<td class="a-text-right mojo-field-type-boolean hidden">{"true" if r.get("new") else "false"}</td>'
            f'<td class="a-text-right mojo-field-type-boolean hidden">{"true" if r.get("est") else "false"}</td>'
            "</tr>"
        )
    chart = (f'<div class="a-section imdb-scroll-table-inner"><table class="a-bordered a-horizontal-stripes '
             f'mojo-body-table mojo-table-annotated"><tr>{head}</tr>{"".join(body)}</table></div>') if table else ""
    return (
        "<!doctype html><html><head><title>"
        f"{area} {year} Weekend {week} - Box Office Mojo</title>"
        "<script>var x = '<table><tr><td>not a table</td></tr></table>';</script></head><body>"
        '<div id="a-page"><main><div class="a-section a-spacing-none">'
        f'<h2>Weekend</h2><h1 class="mojo-gutter">{area} {year} Weekend {week}</h1>'
        f'<h4 class="mojo-gutter">{dates_text}</h4>'
        '<form><select name="weekend-view-navSelector"><option value="/weekend/x/">Weekend Chart</option>'
        "</select></form></div>"
        '<div class="a-section mojo-gutter"><h4>Key:<span class="mojo-annotation-key">New This Week</span>'
        '<span class="mojo-annotation-key">Estimated</span></h4></div>'
        f"{chart}</main></div></body></html>"
    )


def old_weekend_page(dates_text: str, rows: list[dict], *, estimates: bool = False) -> str:
    """An old-style chart: nested layout tables, <font> wrappers, unclosed cells, a colspan header.
    Row keys: rank, legacy, title, gross, total, and optionally lw, studio, theaters, weeks."""
    suffix = " (Estimates)" if estimates else ""
    head = ('<tr bgcolor="#dcdcdc"><td align="center"><font size="1"><b>TW</b></font>'
            '<td align="center"><font size="1"><b>LW</b></font>'
            '<td><font size="1"><b>Title (click to view)</b></font>'
            '<td><font size="1"><b>Studio</b></font>'
            '<td align="right"><font size="1"><b>Weekend Gross</b></font>'
            '<td align="right"><font size="1"><b>% Change</b></font>'
            '<td colspan="2" align="center"><font size="1"><b>Theater Count / Change</b></font>'
            '<td align="right"><font size="1"><b>Average</b></font>'
            '<td align="right"><font size="1"><b>Total Gross</b></font>'
            '<td align="right"><font size="1"><b>Budget*</b></font>'
            '<td align="center"><font size="1"><b>Week #</b></font></tr>')
    body = []
    for r in rows:
        body.append(
            f'<tr bgcolor="#ffffff"><td align="center"><font size="2">{r["rank"]}</font>'
            f'<td align="center"><font size="2">{r.get("lw", "N")}</font>'
            f'<td><font size="2"><a href="/movies/?id={r["legacy"]}.htm"><b>{r["title"]}</b></a></font>'
            f'<td><font size="2"><a href="/studio/chart/?studio=x.htm">{r.get("studio", "Uni.")}</a></font>'
            f'<td align="right"><font size="2"><b>{money(r["gross"])}</b></font>'
            '<td align="right"><font size="2">-</font>'
            f'<td align="right"><font size="2">{num(r.get("theaters"))}</font>'
            '<td align="right"><font size="2">-</font>'
            '<td align="right"><font size="2">$1,000</font>'
            f'<td align="right"><font size="2">{money(r["total"])}</font>'
            '<td align="right"><font size="2">-</font>'
            f'<td align="center"><font size="2">{num(r.get("weeks"))}</font></tr>'
        )
    return (
        f"<html><head><title>Weekend Box Office Results for {dates_text}{suffix} - Box Office Mojo</title>"
        "</head><body><table width=100%><tr><td>"
        '<table><tr><td width="25%"><font face="Verdana" size="1"><a href="/weekend/chart/?yr=2017&amp;wknd=04'
        '&amp;p=.htm"><b>&lt;&lt;Last Weekend</b></a></font><td align="center">View Index</td><td>&nbsp;</td></tr>'
        "</table>"
        f'<font face="Verdana" size="4"><b>{dates_text}</b></font>'
        f'<table border="0" cellpadding="5" cellspacing="1" width="98%">{head}{"".join(body)}</table>'
        "</td></tr></table></body></html>"
    )


def release_page(title: str, *, tt: str | None, release_date: date | None, mpaa: str = "PG-13",
                 genres: str = "Action\n    Adventure", distributor: str = "Example Pictures",
                 synopsis_tt: str | None = None, title_summary: bool = True) -> str:
    """Laid out like a real release page: heading (h1, then a synopsis that can link to
    another film), IMDbPro links for this film, the "Title Summary" link, then the summary."""
    def item(label, value):
        return f'<div class="a-section a-spacing-none"><span>{label}</span><span>{value}</span></div>'

    rd = (f'<a class="a-link-normal" href="/date/{release_date.isoformat()}/?ref_=bo_rl_rl">'
          f'{release_date.strftime("%b")} {release_date.day}, {release_date.year}</a>') if release_date else "-"
    synopsis = (f'<p class="a-size-medium">Years after <a class="a-link-normal" href="/title/{synopsis_tt}/?ref_=bo_rl_ti">'
                f'the last one</a>, they are back.</p>') if synopsis_tt else '<p class="a-size-medium">They are back.</p>'
    pro = (f'<div class="a-section mojo-heading-pro-cta"><div class="a-box"><div class="a-box-inner">'
           f'<a class="a-link-normal" href="https://pro.imdb.com/title/{tt}/cast">Cast information</a>'
           f'<a class="a-link-normal" href="https://pro.imdb.com/title/{tt}/boxoffice">Box office</a>'
           f'</div></div></div>') if tt else ""
    summary_link = (f'<div class="a-section mojo-title-release-refiner"><div id="title-summary-refiner">'
                    f'<a class="a-link-normal mojo-title-link refiner-display-highlight" href="/title/{tt}/?ref_=bo_rl_ti">'
                    f'Title Summary</a></div></div>') if tt and title_summary else ""
    return (
        f"<html><head><title>{title} - Box Office Mojo</title></head><body><main>"
        f'<div class="a-section mojo-heading-summary"><h1 class="a-size-extra-large">{title}</h1>{synopsis}</div>'
        f'{pro}{summary_link}'
        '<div class="a-section a-spacing-none mojo-summary-values mojo-hidden-from-mobile">'
        + item("Distributor", f'{distributor}<br><a class="a-size-small" href="https://pro.imdb.com/company/co1/">'
                              f'See full company information<svg viewBox="0 0 1 1"><path d="M0"/></svg></a>')
        + item("Opening", '<span class="money">$1,000,000</span><br>1,000 theaters')
        + item("Release Date", rd)
        + item("MPAA", mpaa)
        + item("Running Time", "2 hr 1 min")
        + item("Genres", genres)
        + "</div></main></body></html>"
    )


def cdx_json(captures: list[tuple[str, str]], *, status: str = "200", mime: str = "text/html") -> bytes:
    rows = [["timestamp", "original", "statuscode", "mimetype", "length"]]
    rows += [[ts, original, status, mime, "1234"] for ts, original in captures]
    return json.dumps(rows if captures else []).encode()


def cc_index_lines(records: list[dict]) -> bytes:
    return "\n".join(json.dumps(r) for r in records).encode() + b"\n"


def warc_record(html: str, *, status: int = 200, gzip_body: bool = False, chunked: bool = False) -> bytes:
    body = html.encode("utf-8")
    headers = [f"HTTP/1.1 {status} OK", "Content-Type: text/html; charset=UTF-8"]
    if gzip_body:
        body = gzip.compress(body)
        headers.append("Content-Encoding: gzip")
    if chunked:
        mid = len(body) // 2
        body = b"%x\r\n%s\r\n%x\r\n%s\r\n0\r\n\r\n" % (mid, body[:mid], len(body) - mid, body[mid:])
        headers.append("Transfer-Encoding: chunked")
    http = ("\r\n".join(headers) + "\r\n\r\n").encode() + body
    warc = (f"WARC/1.0\r\nWARC-Type: response\r\nWARC-Target-URI: https://www.boxofficemojo.com/x\r\n"
            f"Content-Length: {len(http)}\r\n\r\n").encode() + http + b"\r\n\r\n"
    return gzip.compress(warc)


# --- worldwide charts (boffo_etl.sources.worldwide) ----------------------------------------------

def old_money(v: int | None) -> str:
    """The old site's worldwide figures: millions to one decimal, thousands under a million."""
    if v is None:
        return "n/a"
    return f"${v / 1_000:,.1f}k" if v < 1_000_000 else f"${v / 1_000_000:,.1f}"


def old_worldwide_page(year: int, rows: list[dict]) -> str:
    """The old site's yearly worldwide chart. Row keys: rank, id, title, studio, ww, dom, os."""
    def pct(part, whole):
        return "n/a" if not part or not whole else f"{100 * part / whole:.1f}%"
    sort = f"/yearly/chart/?view2=worldwide&yr={year}&sort={{}}&order=ASC&p=.htm"
    head = ("<tr bgcolor=#dcdcdc>"
            f'<td><font size="2"><a href="{sort.format("rank")}"><b>Rank</b></a></font></td>'
            f'<td><font size="2"><a href="{sort.format("title")}"><b>Title</b> (click to view)</a></font></td>'
            f'<td><font size="2"><a href="{sort.format("studio")}"><b>Studio*</b></a></font></td>'
            f'<td><font size="2"><a href="{sort.format("wwgross")}"><b>Worldwide</b></a></font></td>'
            f'<td colspan=2><font size="2"><a href="{sort.format("domgross")}"><b>Domestic</b> / %</a></font></td>'
            f'<td colspan=2><font size="2"><a href="{sort.format("osgross")}"><b>Overseas</b> / %</a></font></td>')
    body = "".join(
        f'<tr bgcolor="#ffffff"><td><font size="2">{r["rank"]}</font>'
        f'<td><font size="2"><a href="/movies/?id={r["id"]}.htm"><b>{r["title"]}</b></a></font>'
        f'<td><font size="2">{r.get("studio", "Uni.")}</font>'
        f'<td><font size="2"><b>{old_money(r["ww"])}</b></font>'
        f'<td><font size="2">{old_money(r.get("dom"))}</font><td><font size="2">{pct(r.get("dom"), r["ww"])}</font>'
        f'<td><font size="2">{old_money(r.get("os"))}</font><td><font size="2">{pct(r.get("os"), r["ww"])}</font>'
        for r in rows)
    return (f"<html><head><title>{year} Yearly Box Office Results - Box Office Mojo</title></head><body>"
            '<table width="100%"><tr><td><h2>Yearly Box Office</h2>'
            f"<h1>{year} WORLDWIDE GROSSES</h1>"
            '<table border="0" cellspacing="1" cellpadding="5" width="98%">'
            f"{head}{body}</table></td></tr></table></body></html>")


def old_yearly_page(year: int, rows: list[dict], *, page: int = 1, pages: int = 1, close: bool = False) -> str:
    """One page of the old site's yearly domestic chart, laid out like the real one: the pager (this
    page in big type, the others linked), the previous and next years and the "Data as of" form in a
    layout table, then the chart, whose Studio header holds a drop-down table and whose Total Gross /
    Theaters and Opening / Theaters headers span two columns each. Row keys: rank, id, title, studio,
    gross, theaters, opening, open_theaters, open ("6/11"), close."""
    def pager():
        links = []
        for n in range(1, pages + 1):
            label = f"#{(n - 1) * 100 + 1}&#150;{n * 100}"
            links.append(f'<font face="Verdana" size="5">{label}</font>' if n == page else
                         f'<a href="/yearly/chart/?page={n}&view=releasedate&view2=domestic&yr={year}&p=.htm">{label}</a>')
        return f'<center><font face="Verdana" size="4"><b>{" - ".join(links)}</b></font></center>'
    sort = f"/yearly/chart/?view=releasedate&view2=domestic&yr={year}&sort={{}}&order=ASC&p=.htm"
    years = ('<table border="0" cellspacing="0" cellpadding="0"><tr><td valign="bottom"><font size="1"><b>'
             f'<a href="/yearly/chart/?yr={year - 1}&view=releasedate&view2=domestic&sort=gross&order=DESC&&p=.htm">'
             '&lt; Previous Year</a></b></font></td><td align="center"><table border="0" cellspacing="0" cellpadding="0">'
             '<form method="POST" action="yearly.asof.php" name="asofjump"><tr><td><font size="1"><br>Data as of:'
             '<select size="1" name="asof"><option selected value="today">Today</option></select></font></td></tr>'
             '</form></table></td><td valign="bottom" align="right"><font size="1"><b>'
             f'<a href="/yearly/chart/?yr={year + 1}&view=releasedate&view2=domestic&sort=gross&order=DESC&&p=.htm">'
             'Next Year &gt;</a></b></font></td></tr><tr><td colspan="3">')
    head = ('<tr bgcolor="#dcdcdc">'
            f'<td align="center"><font size="2"><a href="{sort.format("rank")}"><b>Rank</b></a></font></td>'
            f'<td align="center"><font size="2"><a href="{sort.format("title")}">Movie Title (click to view)</a></font></td>'
            f'<td align="center"><font size="2"><a href="{sort.format("studio")}">Studio</a><br>'
            '<table border="0" cellspacing="0" cellpadding="0"><form name="MojoDropDown1"><tr><td>'
            '<select name="studio"><option>All</option><option>Uni.</option></select></td></tr></form></table>'
            '</font></td>'
            f'<td align="center" colspan="2"><font size="2"><a href="{sort.format("gross")}">Total Gross</a> / '
            f'<a href="{sort.format("theaters")}">Theaters</a></font></td>'
            f'<td align="center" colspan="2"><font size="2"><a href="{sort.format("opengross")}">Opening</a> / '
            f'<a href="{sort.format("opentheaters")}">Theaters</a></font></td>'
            f'<td align="center"><font size="2"><a href="{sort.format("open")}">Open</a></font></td>'
            + (f'<td align="center"><font size="2"><a href="{sort.format("close")}">Close</a></font></td>' if close else "")
            + "</tr>")
    body = "".join(
        f'<tr bgcolor="{"#ffffff" if i % 2 else "#f4f4ff"}"><td align="center"><font size="2">{r["rank"]}</font></td>'
        f'<td><b><font size="2"><a href="/movies/?id={r["id"]}.htm">{r["title"]}</a></font></b></td>'
        f'<td><font size="2"><a href="/studio/chart/?studio=test.htm">{r.get("studio", "Uni.")}</a></font></td>'
        f'<td align="right"><font size="2"><b>{money(r["gross"])}</b></font></td>'
        f'<td align="right"><font size="2">{num(r.get("theaters", 1000))}</font></td>'
        f'<td align="right"><font size="2">{money(r.get("opening", 1_000_000))}</font></td>'
        f'<td align="right"><font size="2">{num(r.get("open_theaters", 900))}</font></td>'
        f'<td align="right"><font size="2"><a href="/schedule/?view=bydate&release=theatrical&date={year}-06-11&p=.htm">'
        f'{r.get("open", "6/11")}</a></font></td>'
        + (f'<td align="right"><font size="2">{r.get("close", "12/2")}</font></td>' if close else "")
        + "</tr>"
        for i, r in enumerate(rows, 1))
    return (f"<html><head><title>{year} DOMESTIC GROSSES - Box Office Mojo</title></head><body>"
            f'<h1>{year} DOMESTIC GROSSES</h1><p>Total Grosses of all Movies Released in {year}</h1></b></FONT></p>'
            f'{pager()}{years}<table border="0" cellspacing="1" cellpadding="5" bgcolor="#ffffff">{head}{body}</table>'
            f'</td></tr></table>{pager()}</body></html>')


def _mojo_table(head: list[str], body: list[str]) -> str:
    ths = "".join(f'<th class="a-text-right mojo-sortable-column"><a title="{h}" href="?sort=x">'
                  f'<span>{h}</span></a></th>' for h in head)
    return ('<table class="a-bordered a-horizontal-stripes a-size-base a-span12 mojo-body-table '
            f'mojo-table-annotated"><tr>{ths}</tr>{"".join(body)}</table>')


def new_worldwide_page(year: int, rows: list[dict]) -> str:
    """The new site's yearly worldwide chart. Row keys: rank, gr, title, ww, dom, intl."""
    def pct(part, whole):
        return "-" if part is None else f"{100 * part / whole:.1f}%"
    body = [
        f'<tr><td class="a-text-right mojo-header-column">{r["rank"]}</td>'
        f'<td class="a-text-left mojo-cell-wide"><a class="a-link-normal" '
        f'href="/releasegroup/{r["gr"]}/?ref_=bo_ydw_table_{r["rank"]}">{r["title"]}</a></td>'
        f'<td class="mojo-field-type-money">{money(r["ww"])}</td><td>{money(r.get("dom"))}</td>'
        f'<td>{pct(r.get("dom"), r["ww"])}</td><td>{money(r.get("intl"))}</td><td>{pct(r.get("intl"), r["ww"])}</td></tr>'
        for r in rows]
    table = _mojo_table(["Rank", "Release Group", "Worldwide", "Domestic", "%", "International", "%"], body)
    return (f"<!doctype html><html><head><title>{year} Worldwide Box Office - Box Office Mojo</title></head>"
            f'<body><main><h1 class="a-size-extra-large">{year} Worldwide Box Office</h1>{table}</main></body></html>')


def lifetime_worldwide_page(rows: list[dict], *, area: str = "Worldwide") -> str:
    """The new site's top lifetime grosses (area=XWW). Row keys: rank, tt, title, ww, dom, intl, year.
    ``area="Domestic"`` gives the domestic chart's columns instead."""
    if area == "Worldwide":
        head = ["Rank", "Title", "Worldwide Lifetime Gross", "Domestic Lifetime Gross", "Domestic %",
                "Foreign Lifetime Gross", "Foreign %", "Year"]
    else:
        head = ["Rank", "Title", "Lifetime Gross", "Year"]
    body = []
    for r in rows:
        title = f'<td><a class="a-link-normal" href="/title/{r["tt"]}/?ref_=bo_cso_table_1">{r["title"]}</a></td>'
        year = f'<td><a href="/year/world/{r["year"]}/">{r["year"]}</a></td>'
        if area == "Worldwide":
            body.append(f'<tr><td>{r["rank"]}</td>{title}<td>{money(r["ww"])}</td><td>{money(r.get("dom"))}</td>'
                        f'<td>-</td><td>{money(r.get("intl"))}</td><td>-</td>{year}</tr>')
        else:
            body.append(f'<tr><td>{r["rank"]}</td>{title}<td>{money(r.get("dom"))}</td>{year}</tr>')
    return ("<!doctype html><html><head><title>Top Lifetime Grosses - Box Office Mojo</title></head><body><main>"
            f'<h2>Overall</h2><h1>Top Lifetime Grosses</h1>{_mojo_table(head, body)}</main></body></html>')


def old_film_page(title: str, distributor: str | None, *, studio_key: str = "studio") -> str:
    """The old site's page for a film (/movies/?id=<legacy id>.htm): the summary table under the
    title names its distributor, linking to the studio's chart."""
    dist = (f'Distributor: <b><a href="/studio/chart/?studio={studio_key}.htm">{distributor}</a></b>'
            if distributor is not None else "")
    return f"""<html><head><title>{title} - Box Office Mojo</title></head><body>
<table border="0" cellpadding="0" cellspacing="0" width="100%"><tr><td>
<font face="Verdana" size="6"><b>{title}</b></font>
<table border="0" cellpadding="4" cellspacing="1" width="95%" bgcolor="#dcdcdc">
<tr bgcolor="#ffffff"><td valign="top">{dist}</td>
<td valign="top">Release Date: <b><nobr>May 22, 1985</nobr></b></td></tr>
<tr bgcolor="#ffffff"><td valign="top">Genre: <b>Action</b></td><td valign="top">Runtime: <b>1 hrs. 36 min.</b></td></tr>
</table></td></tr></table></body></html>"""


# --- daily grosses (sources/daily.py) -------------------------------------------------------------
# Each day is a dict: day (date), gross, and optionally theaters, to_date, num (day number), rank,
# est, label, and on a calendar's Sunday weekend and wk_rank (that weekend's gross and rank).

_DOW = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _date_link(d: date) -> str:
    return f'<a class="a-link-normal" href="/date/{d.isoformat()}/?ref_=bo_rl_rl">{d.strftime("%b")} {d.day}, {d.year}</a>'


def release_grosses(domestic: int | None, intl: int | None, start: date, end: date | None) -> str:
    """A new-site release page's Grosses box (Domestic, International, Worldwide, each a share and a
    figure; "–" where there's none) and its summary's Release Date: the run's first day and, once Box
    Office Mojo counts it as over, its last."""
    def box(label, value, link=False):
        name = f'<a class="a-link-normal" href="/releasegroup/gr1/?ref_=bo_rl_su">{label} (<span class="percent">50%</span>)</a>' \
            if link else f'{label} (<span class="percent">50%</span>)'
        fig = "–" if value is None else f'<span class="money">${value:,}</span>'
        return (f'<div class="a-section a-spacing-none"><span class="a-size-small">\n\n{name}\n\n</span>\n<br/>\n'
                f'<span class="a-size-medium a-text-bold">\n\n{fig}\n\n</span>\n</div>')
    run = _date_link(start) + (f"\n-\n{_date_link(end)}" if end else "")
    return ('<div class="a-section a-spacing-none mojo-gutter mojo-summary-table">'
            '<div class="a-section a-spacing-none mojo-performance-summary">'
            '<div class="a-section a-spacing-none mojo-performance-summary-table">'
            '<h2 class="a-size-large a-text-bold">\nGrosses\n</h2>'
            + box("Domestic", domestic) + box("International", intl, link=True)
            + box("Worldwide", (domestic or 0) + (intl or 0) or None) + "</div></div>"
            '<div class="a-section a-spacing-none mojo-summary-values mojo-hidden-from-mobile">'
            '<div class="a-section a-spacing-none"><span>Distributor</span><span>Testing Pictures</span></div>'
            f'<div class="a-section a-spacing-none"><span>Release Date</span><span>{run}</span></div>'
            '<div class="a-section a-spacing-none"><span>MPAA</span><span>PG</span></div></div></div>')


def release_daily_page(title: str, days: list[dict], *, grosses: str = "") -> str:
    """A new-site release page: the summary (``grosses``, from release_grosses, or a bare one), then
    its daily run in a mojo-body-table whose headers carry title attributes, the date and weekday
    linking to that day's chart, a holiday as a grey sub-label and a hidden Estimated column."""
    head = (
        '<tr><th class="a-text-left mojo-sort-column"><a class="a-link-normal" title="Date" href="?sort=date">'
        '<span class="a-color-state">Date</span></a></th>'
        '<th class="a-text-left"><span title="Day Of Week">DOW</span></th>'
        '<th class="a-text-right"><a class="a-link-normal" title="Rank" href="?sort=rank">Rank</a></th>'
        '<th class="a-text-right"><span title="Daily Gross">Daily</span></th>'
        '<th class="a-text-right"><span title="Gross Change/Day">%± YD</span></th>'
        '<th class="a-text-right"><span title="Gross Change/Week">%± LW</span></th>'
        '<th class="a-text-right"><a class="a-link-normal" title="Number of Theaters" href="?sort=t">Theaters</a></th>'
        '<th class="a-text-right"><a class="a-link-normal" title="Per Theater Average Gross" href="?sort=a">Avg</a></th>'
        '<th class="a-text-right"><a class="a-link-normal" title="Gross To Date" href="?sort=g">To Date</a></th>'
        '<th class="a-text-right"><span title="Day">Day</span></th>'
        '<th class="a-text-right hidden"><span title="Estimated">Estimated</span></th></tr>'
    )
    body = []
    for i, d in enumerate(days, 1):
        iso = d["day"].isoformat()
        label = (f'<div class="a-section a-spacing-none"><span class="a-size-small a-color-secondary">'
                 f'{d["label"]}</span></div>') if d.get("label") else ""
        body.append(
            f'<tr><td class="a-text-left mojo-header-column"><a class="a-link-normal" href="/date/{iso}/?ref_=bo_rl_table_{i}">'
            f'{d["day"].strftime("%b")} {d["day"].day}, {d["day"].year}</a>{label}</td>'
            f'<td class="a-text-left"><a class="a-link-normal" href="/date/{iso}/">{_DOW[d["day"].weekday()]}</a></td>'
            f'<td class="a-text-right mojo-field-type-rank">{d.get("rank", 1)}</td>'
            f'<td class="a-text-right mojo-field-type-money">{money(d["gross"])}</td>'
            '<td class="a-text-right">-</td><td class="a-text-right">-</td>'
            f'<td class="a-text-right">{num(d.get("theaters"))}</td>'
            '<td class="a-text-right">$1,234</td>'
            f'<td class="a-text-right mojo-field-type-money">{money(d.get("to_date"))}</td>'
            f'<td class="a-text-right">{d.get("num", i)}</td>'
            f'<td class="a-text-right hidden">{"true" if d.get("est") else "false"}</td></tr>'
        )
    return (
        f"<html><head><title>{title} - Box Office Mojo</title></head><body>"
        f'<h1 class="a-size-extra-large">{title}</h1>'
        + (grosses or '<div class="a-section mojo-summary-values"><div><span>Distributor</span>'
                      '<span>Testing Pictures</span></div></div>')
        + '<table class="a-bordered a-horizontal-stripes mojo-body-table">' + head + "".join(body) + "</table></body></html>"
    )


def _old_daily_shell(key: str, title: str, inner: str) -> str:
    return (
        f"<html><head><title>{title} - Daily Box Office Results - Box Office Mojo</title></head><body>"
        f'<table><tr><td><font face="Verdana" size="6"><b>{title}</b></font></td></tr></table>'
        f'<ul class="nav_tabs"><li><a href="/movies/?page=main&id={key}.htm">Summary</a></li>'
        f'<li class="nav_tab_current"><a href="/movies/?page=daily&id={key}.htm">Daily</a></li></ul>'
        f"{inner}</body></html>"
    )


def old_daily_chart_page(key: str, title: str, days: list[dict]) -> str:
    """An old film page's Daily tab in its chart view: a header row of <td>s with two colspan pairs."""
    head = ('<tr bgcolor="#dcdcdc"><td align="center"><font size="2"><a href="?sort=dayname">Day</a></font></td>'
            '<td align="center"><font size="2"><a href="?sort=date"><b>Date</b></a></font></td>'
            '<td align="center"><font size="2"><a href="?sort=rank">Rank</a></font></td>'
            '<td align="center"><font size="2"><a href="?sort=dailygross">Gross</a></font></td>'
            '<td align="center" colspan="2"><font size="2"><a href="?sort=percyd">% +/- YD</a> / LW*</font></td>'
            '<td align="center" colspan="2"><font size="2"><a href="?sort=theaters">Theaters</a> / Avg</font></td>'
            '<td align="center"><font size="2"><a href="?sort=grosstodate">Gross-to-Date</a></font></td>'
            '<td align="center"><font size="2"><a href="?sort=days">Day #</a></font></td></tr>')
    body = []
    for i, d in enumerate(days, 1):
        mon = d["day"].strftime("%b") + ("." if d["day"].month != 5 else "")
        body.append(
            f'<tr bgcolor="#ffffff"><td align="center"><font size="2">{_DOW[d["day"].weekday()][:3]}</font></td>\n'
            f'<td align="center"><font size="2"><b>{mon} {d["day"].day}, {d["day"].year}</b></font></td>\n'
            f'<td align="center"><font size="2">{d.get("rank", 1)}</font></td>\n'
            f'<td align="right"><font size="2">{money(d["gross"])}</font></td>\n'
            '<td align="right"><font size="2">-</font></td>\n<td align="right"><font size="2">-</font></td>\n'
            f'<td align="right"><font size="2">{num(d.get("theaters"))}</font></td>\n'
            '<td align="right"><font size="2">$1,000</font></td>\n'
            f'<td align="right"><font size="2">{money(d.get("to_date"))}</font></td>\n'
            f'<td align="center"><font size="2">{d.get("num", i)}</font></td>\n</tr>\n')
    inner = ('<font face="Verdana" size="3"><b><a href="?view=calendar">CALENDAR VIEW</a> | CHART VIEW</b></font>'
             '<table border="0" cellspacing="0" cellpadding="3">' + head + "".join(body) + "</table>")
    return _old_daily_shell(key, title, inner)


def old_daily_calendar_page(key: str, title: str, days: list[dict], *, links: bool = True) -> str:
    """An old film page's Daily tab as a calendar: a month heading in <b> and a table a month, one
    cell a day (day of month, linked to that day's chart when ``links``), a legend cell before the
    first day, and on a Sunday the weekend's rank and gross too."""
    from calendar import Calendar
    by_month: dict[tuple[int, int], dict[int, dict]] = {}
    for i, d in enumerate(days, 1):
        by_month.setdefault((d["day"].year, d["day"].month), {})[d["day"].day] = {**d, "num": d.get("num", i)}
    first = days[0]["day"] if days else None
    out = ['<font face="Verdana" size="3"><b>CALENDAR VIEW | <a href="?view=chart">CHART VIEW</a></b></font>']
    for (y, m), month_days in sorted(by_month.items()):
        out.append(f'<center><font face="Verdana" size="5"><b>{date(y, m, 1).strftime("%B").upper()} {y}</b></font>'
                   '<table border="1" cellspacing="0" cellpadding="3" style="border-collapse: collapse"><tr>'
                   + "".join(f'<th bgcolor="#DCDCDC">{n}</th>' for n in ("Sunday",) + _DOW[:6]) + "</tr><tr>")
        for week in Calendar(firstweekday=6).monthdatescalendar(y, m):
            for d in week:
                if d.month != m:
                    out.append('<td valign="top">&nbsp;</td>')
                    continue
                num_html = (f'<a href="/daily/chart/?sortdate={d.isoformat()}&track={key}.htm"><b>{d.day}</b></a>'
                            if links else str(d.day))
                x = month_days.get(d.day)
                if x is None:
                    legend = ('<font color="#008000" size="2">Rank&nbsp;<br><center><font color="#808080">Wk/nd Rank'
                              '</font></font><br><font color="#000080">Daily Gross</font><br><font color="#800080" '
                              'size="2">Gross-to-date</font></center>') if first and d == first - timedelta(days=1) else ""
                    out.append(f'<td valign="top">{num_html}&nbsp;{legend}</td>')
                    continue
                sunday = d.weekday() == 6
                wk = (f'&nbsp;<font size="2" color="#808080">({x.get("wk_rank", 1)})</font><br>'
                      f'<font color="#000080">{money(x["gross"])}</font><br>'
                      f'<font color="#808080">{money(x.get("weekend"))}</font>') if sunday else \
                    f'<br><font color="#000080">{money(x["gross"])}</font><br>'
                out.append(
                    f'<td valign="top">{num_html}&nbsp;<font color="#008000" size="2">{x.get("rank", 1)}&nbsp;</font>'
                    f'<br><center>{wk}<br><font color="#000000" size="2">- / -</font><br><br>'
                    f'<font size="2">{num(x.get("theaters"))} / $1,000</font><br><br>'
                    f'<font color="#800080" size="2">{money(x.get("to_date"))} / {x["num"]}</font></center></td>')
            out.append("</tr><tr>")
        out.append("</tr></table></center><br>")
    return _old_daily_shell(key, title, "".join(out))


def old_daily_empty_page(key: str, title: str) -> str:
    """An old film page's Daily tab for a film Box Office Mojo had no daily figures for."""
    return _old_daily_shell(key, title, '<table><tr><td>View:</td><td>DAILY BREAKDOWN</td>'
                                        '<td>WEEKEND BREAKDOWN</td></tr></table>')


def title_page(title: str, year: int, releases: list[dict], *, earliest: str | None = None) -> str:
    """The new site's title page (``/title/tt…/``): its summary's Earliest Release Date (``earliest``,
    as the page writes it: "April 7, 1974 (Domestic)") and its By Release table, one row per release
    group. Row keys: group, rollout (as the page writes it: "April 7, 1974-May 14, 2026"), markets,
    dom and intl (None for "–")."""
    def fig(v):
        return "–" if v is None else f'<span class="money">${v:,}</span>'
    rows = "".join(
        f'<tr class="mojo-revenue-source-theatrical"><td class="a-align-center"><a class="a-link-normal" '
        f'href="/releasegroup/gr{i}/?ref_=bo_tt_gr_{i}">{r["group"]}</a></td>'
        f'<td class="a-align-center">{r.get("rollout", "")}</td>'
        f'<td class="a-align-center"><a class="a-link-normal" href="/releasegroup/gr{i}/">{r.get("markets", "Domestic")}</a></td>'
        f'<td class="a-text-right a-align-center">{fig(r.get("dom"))}</td>'
        f'<td class="a-text-right a-align-center">{fig(r.get("intl"))}</td>'
        f'<td class="a-text-right a-align-center">{fig((r.get("dom") or 0) + (r.get("intl") or 0) or None)}</td></tr>'
        for i, r in enumerate(releases, 1))
    table = ('<table class="a-bordered a-horizontal-stripes a-size-base-plus"><tr><th>Release Group</th>'
             '<th>Rollout</th><th>Markets</th><th class="a-text-right">Domestic</th>'
             f'<th class="a-text-right">International</th><th class="a-text-right">Worldwide</th></tr>{rows}</table>')
    summary = ('<div class="a-section a-spacing-none mojo-summary-values mojo-hidden-from-mobile">'
               '<div class="a-section a-spacing-none"><span>Domestic Distributor</span><span>Testing Pictures</span></div>'
               + (f'<div class="a-section a-spacing-none"><span>Earliest Release Date</span><span>{earliest}</span></div>'
                  if earliest else "")
               + '<div class="a-section a-spacing-none"><span>Running Time</span><span>1 hr 40 min</span></div></div>')
    return (f"<!doctype html><html><head><title>{title} - Box Office Mojo</title></head><body><main>"
            f'<h1 class="a-size-extra-large">{title}<span class="a-size-large a-color-secondary"> ({year})</span></h1>'
            f'{summary}<h2>All Releases</h2><h3>By Release</h3>{table}<h3>By Region</h3></main></body></html>')


def title_page_abroad(title: str, year: int, intl: int | None, regions: dict[str, list[dict]], *,
                      lifetime: bool = False) -> str:
    """The new site's title page with its overseas grosses: the summary box and a table a region.
    Row keys: area, gross (None for "–"), and date ("Jul 21, 2023") and opening. ``lifetime`` is the
    layout of a film released more than once: a By Release table, then each area's number of releases
    and Lifetime Gross."""
    def fig(v):
        return "–" if v is None else f'<span class="money">${v:,}</span>'

    def row(cells):
        return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
    out = []
    for region, areas in regions.items():
        if lifetime:
            head = [region, "# Releases", "Lifetime Gross", "Rank"]
            rows = [row([a["area"], "2", fig(a["gross"]), "10"]) for a in areas]
        else:
            out.append(f"<h3>{region}</h3>")
            head = ["Area", "Release Date", "Opening", "Gross"]
            rows = [row([f'<a class="a-link-normal" href="/release/rl1/">{a["area"]}</a>', a.get("date", "–"),
                         fig(a.get("opening")), fig(a["gross"])]) for a in areas]
        out.append('<table class="a-bordered"><tr>' + "".join(f"<th>{h}</th>" for h in head) + "</tr>" + "".join(rows)
                   + "</table>")
    by_release = ("<h3>By Release</h3><table><tr><th>Release Group</th><th>Rollout</th><th>Markets</th><th>Domestic</th>"
                  "<th>International</th><th>Worldwide</th></tr>" + row(["Original Release", "2014", "9 markets", "$1", "$999", "$1,000"])
                  + "</table><h3>By Region</h3>") if lifetime else ""

    def box(label, v):
        return (f'<div class="a-section a-spacing-none"> <span class="a-size-small"> {label} (<span class="percent">50%</span>) '
                f'</span> <br> <span class="a-size-medium a-text-bold"> {fig(v)} </span> </div>')
    return (f"<!doctype html><html><head><title>{title} - Box Office Mojo</title></head><body><main>"
            f'<h1>{title}<span> ({year})</span></h1><div class="mojo-performance-summary-table"><h2>All Releases</h2>'
            f'{box("Domestic", 5_000_000)}{box("International", intl)}</div>{by_release}{"".join(out)}</main></body></html>')


# --- the old site's Foreign tab and overseas weekend page (synthetic; the figures are invented) ---

def _old_intl_head(key: str, title: str) -> str:
    return (f"<html><head><title>{title} - International Box Office Results - Box Office Mojo</title></head><body>"
            '<table width="100%"><tr><td><table><tr><td><table><tr><td><table>'
            f'<tr><td><font size="2">Domestic Total Gross: <b>$1</b></font></td></tr>'
            '<tr><td>Distributor: <a href="/studio/chart/?studio=x.htm">X</a></td><td>Release Date: x</td></tr>'
            "<tr><td>Genre: x</td><td>Runtime: x</td></tr><tr><td>MPAA Rating: x</td><td>Budget: x</td></tr>"
            "</table></td></tr></table></td></tr></table></td></tr></table>")


def _intl_market_rows(key: str, markets: list[dict], cols: list[str]) -> str:
    out = []
    for m in markets:
        code = m["code"]
        name = "FOREIGN TOTAL" if code == "00" else m["country"]
        cells = [f'<td><font size="2"><a href="/movies/?page=intl&amp;country={code}&amp;id={key}.htm">'
                 f"<b>{name}</b></a></font></td>"]
        for c in cols:
            cells.append(f'<td align="right"><font size="2">{m.get(c, "-")}</font></td>')
        out.append("<tr>" + "".join(cells) + "</tr>")
        if code == "00":
            out.append(f'<tr><td colspan="{len(cols) + 1}">&nbsp;</td></tr>')
    return "".join(out)


_INTL_HEADS = {"dist": "Dist.", "date": "Release Date", "opening": "Opening Wknd", "pct": "% of Total",
               "total": "Total Gross", "as_of": "As Of"}


def old_intl_tab(key: str, title: str, markets: list[dict], *,
                 cols: tuple[str, ...] = ("dist", "date", "opening", "pct", "total", "as_of")) -> str:
    """The old site's Foreign tab, ``/movies/?page=intl&id=<key>.htm``. Market keys: code ("00" for
    the FOREIGN TOTAL row), country, and the cells as text: dist, date, opening, pct, total, as_of."""
    head = ['<td><font size="2"><a href="/movies/?page=intl&amp;id=' + key
            + '.htm&amp;sort=country&amp;order=ASC&amp;p=.htm">Country</a> (click to view weekend breakdown)</font></td>']
    head += [f'<td align="right"><font size="2"><a href="/movies/?page=intl&amp;id={key}.htm&amp;sort={c}&amp;'
             f'order=DESC&amp;p=.htm">{_INTL_HEADS[c]}</a></font></td>' for c in cols]
    return (_old_intl_head(key, title) + '<table border="0" cellpadding="5"><tr bgcolor="#dcdcdc">' + "".join(head)
            + "</tr>" + _intl_market_rows(key, markets, list(cols)) + "</table></body></html>")


def old_intl_weekends(key: str, title: str, markets: list[dict], weekends: list[dict], *,
                      chart: str = "/intl/weekend/") -> str:
    """The old site's overseas weekend page, ``/movies/?page=intl&country=00&id=<key>.htm``: the
    market table (country, release date, total) and one table a year of weekends. Weekend keys:
    text ("Dec. 18–20"), yr, wk, rank, gross, chg, terr, tchg, avg, to_date, week (cells as text)."""
    page = old_intl_tab(key, title, markets, cols=("date", "total"))
    tables, year = [], None
    for w in weekends:
        if w["yr"] != year:
            year = w["yr"]
            tables.append([])
        tables[-1].append(w)
    sort = f"/movies/?page=&amp;country=00&amp;id={key}.htm&amp;sort="
    head = ("<tr>" + f'<td><a href="{sort}Date&amp;order=DESC&amp;p=.htm">Date</a> (click to view chart)</td>'
            + f'<td><a href="{sort}rank">Rank</a></td>'
            + f'<td colspan="2"><a href="{sort}wkndgross">Weekend Gross</a> / % Change</td>'
            + f'<td><a href="{sort}theaters">Territories</a></td><td colspan="2">Change / Avg.</td>'
            + "<td>Gross-to-Date</td><td>Week #</td></tr>")
    body = []
    for t in tables:
        body.append(f'<font size="4"><b>{t[0]["yr"]}</b></font><table border="0">{head}')
        for w in t:
            body.append(
                f'<tr><td><a href="{chart}?yr={w["yr"]}&amp;wk={w["wk"]}&amp;p=new">{w["text"]}</a></td>'
                + "".join(f'<td align="right">{w.get(k, "-")}</td>'
                          for k in ("rank", "gross", "chg", "terr", "tchg", "avg", "to_date", "week"))
                + "</tr>")
        body.append("</table>")
    return page.replace("</body></html>", "".join(body) + "</body></html>")
