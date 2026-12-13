# Design Direction — "Web 1.0, built with Tailwind"

**The vibe:** a late-90s / early-2000s movie fan site. Think old GameFAQs, eeggs.com, Movie Mistakes, the original Box Office Mojo, and the forums of that era. It should be **dense, text-first, table-heavy and a little nerdy**, made by someone who loves the data.

**The rule:** it *looks* like 1999 but *works* like 2026. It's fast, responsive, accessible and keyboard-friendly, with instant search. The nostalgia is in the styling, never in the usability.

Inspiration only: don't copy any real site's logo, name, or exact layout.

---

## Stack
- **Tailwind CSS v4** with a custom theme (tokens below, in `site/src/index.css`). No component library that brings a modern look (no shadcn defaults, no rounded-2xl cards).
- System fonts only (no webfont loading).
- Small pixel icons and real 90s clipart. No 88×31 badges or joke hit counter: they were drawn for the site, not real. The nav icons in `site/src/assets/icons/` are the public-domain NCSA Mosaic / Apache GIFs (20×22) and one-bit icons shrunk from two 90s clipart discs. The home directory's pictures are Print Shop-size (up to 88×52) pictures from the same discs and from three 90s CD-ROMs on the Internet Archive, shown at their own size. Most are one-bit black and white; the globe and the ribbon keep their disc's own 16 colours. The clown on the sign is one of them too, coloured in MS Paint in the four primaries; shrunk to 32×32, it is also the tab icon. Prefer real 90s art over drawing something new, even in a 90s style. `site/src/assets/icons/README.md` says where each picture came from.

## The look: Midway
The site's look is **Midway**, designed in Claude Design: a white page, a sign out front, and four primaries. Square boxes, round things you click, everything outlined and lifted in royal blue. The clown is a clipart clown in a yellow hat right of the name, the first "o" of Bozo is a red nose, and the rule between blocks is a row of red dots. No logo.

Midway is light only for now; it has no dark mode yet. The earlier look (navy bars, grey bevels, a dark mode) was called Classic.

## Design tokens (Tailwind theme)
| Token | Value | Use |
|---|---|---|
| `--color-page` | `#FFFFFF` | page background, box and field grounds |
| `--color-ink` | `#000000` | body text, focus ring, labels on the yellow pills and buttons |
| `--color-muted` | `#555555` | help lines, steps that can't be taken |
| `--color-link` | `#0000CC` | links, always underlined |
| `--color-visited` | `#551A8B` | visited links (yes, really) |
| `--color-bar` | `#0033CC` | section bars, box headers, the current nav pill and letter |
| `--color-bar-alt` | `#008833` | table header rows, sub-bars, the ribbon |
| `--color-bar-ink` | `#FFFFFF` | text on both bars |
| `--color-row` / `--color-row-alt` | `#FFFFFF` / `#F2F2F2` | zebra rows: a neutral grey, so the primaries stay out of the data |
| `--color-hl` | `#FFFF99` | the highlighted row (this page's film), the current choice in a switch |
| `--color-new` | `#DD0000` | NEW badges, the up arrow, the nose, the dotted rule, the awning |
| `--color-down` | `#006600` | the down arrow (never colour alone: ▲▼ carry the meaning) |
| `--color-edge` | `#0033CC` | every border and every hard shadow, except the black edge on the sign's letters and nose |
| `--color-face` | `#FFDD00` | button face, the awning's other stripe |
| `--color-plate` / `--color-plate-ink` | `#FFFFFF` / `#0033CC` | the sign and its name; also the h1 |
| `--color-tile-1` … `-6` | red, yellow, blue, green, yellow, red | one per section, in nav order (Home, Films, Leaderboard, People, Weekend Charts, About): nav pills, directory balls, list dots. White labels on red, blue and green; black on yellow |
| `--color-promo` / `--color-promo-head` | `#FFFFCC` / `#DD0000` | promo boxes: pale yellow under a red strip |
| `--shadow-lift` | `3px 3px 0 #0033CC` | under boxes (not the loading box), pills, promo boxes and the sign; buttons and balls take 2px. Never blurred |
| font body | `Verdana, Tahoma, Geneva, sans-serif` at 13px/1.45 | everything |
| font small | 11px | legends, breadcrumbs, help lines, news, the ribbon, the footer |
| font mono | `"Courier New", Courier, monospace` | data notes (11px), the loading box's progress (13px) |
| font display | `"Palatino Linotype", Palatino, "Book Antiqua", "URW Palladio L", P052, Georgia, serif` | only the sign's name (40px, each letter in a primary) and the h1 (24px, royal blue), both bold. Palatino is Hermann Zapf's 1949 face, built into Macs and laser printers from 1986; Windows has Palatino Linotype, iPhones have Palatino, Android falls back to its own serif |
| radius | `0`; `--radius-pill` 999px | boxes, bars, tables and fields are square; pills, buttons, balls, dots and the nose are round |
| borders | 2px solid `--color-edge` outlines; 1px for table cells and the notes box | |

Spacing: 4, 8, 12, 16 and 24px. The page is at most 980px wide with an 8px gutter; the sidebar is 190px. Anything you can tap is at least 24px tall (nav pills 28px).

## Layout patterns
- **Fixed-width feel, fluid in reality.** Never horizontal-scroll the page, only wide tables inside their own scroll box.
- **Top to bottom:** the sign, the nav pills, the ribbon, then the content beside the sidebar, then the footer.
- **The sign:** a white tent under a red and yellow awning with a scalloped edge and a row of blue and green bulbs along the bottom. "BoxOfficeBozo" in bold Palatino, its letters blue, yellow, red and green in turn (the nose falls on a red turn), each outlined in black with a 2px black hard shadow (the one shadow that isn't royal blue: blue letters vanish into a blue edge). The clown is to its right, a little apart, the pair centred (the clown drops under the name if a phone is too narrow), and nothing else: no tagline, no sticker. Nothing on it moves.
- **Nav pills:** a centred row of six pills, each in its section's colour with a small pixel icon. The current one is white on blue with no shadow. They wrap on a phone; never hide them behind a menu button.
- **The ribbon:** one green bar of pennants under the nav, with two or three spaced capitals on it. A divider with words, not a second nav.
- **Sidebar on the right** from 768px (below that it drops under the content): a Search box (left out on the home page, which has the big search) and two promo boxes, "Inside BoxOfficeBozo!" with coloured-dot links and "Site News", which says only COMING SOON for now. At most two promo boxes on a page.
- **Section bars:** full-width royal blue bars, white bold small caps, with a `»` prefix. Sub-bars are green, bold, no small caps.
- **Tables are the star:** dense zebra rows in neutral grey, a sticky green header, blue grid lines, right-aligned numbers in tabular-nums, the sorted column marked ▼, and the current film highlighted in pale yellow. Tables carry no other decoration: no shadow, no outline, nothing round.
- **Home directory:** under the big search, a web-guide index of the sections: a clipart picture (trophy, ribbon, clapperboard, open clapperboard, director's chair, projector, globe, alarm clock, old movie camera, microphone, question mark, info sign), a bold link, and a line of small links straight into it. Every link goes to a real view.
- **Loading box:** a box headed "Loading... please wait" with no shadow, so it looks unfinished. Inside, in Courier, what's loading, a text progress bar like an FTP download (`[##############..........]  58%`), the megabytes so far, and one plain line in Verdana: "This may take a minute on a slow connection." It holds the space the table will take.
- **"Data notes" blocks:** monospace text in a bordered box, like a GameFAQs FAQ excerpt, explaining methodology and caveats.
- **Footer:** "Last updated: Wed Dec 2 2026", the source credits line, and links to the Data Notice and the GitHub repo.
- **Voice:** plain, like a person's own fan site in 1999, not ad copy. Short sentences that say what a page shows. No taglines, no "as it happened" or "time machine" flourishes, no colon-and-three-things lists, no semicolons or dashes in prose, few exclamation marks. Bracketed button labels like `[ Go ]`, separators ` | `, ` · `, `»` and `>`, dates like `Sun Apr 5 1998`, and the measures always named `Nominal $`, `CPI-adjusted $` and `Est. tickets`. No emoji.

## Signature details (use sparingly; charm, not clutter)
- One sign, one nose, one ribbon per page.
- `NEW!` badge on newly released films in weekend charts.
- Yellow pill buttons on a hard shadow that sink into it while pressed.
- A `<hr>` drawn as a row of red dots.
- Breadcrumbs like `Home > Films > T > Titanic (1997)`.
- An A–Z letter bar for browsing films.
- The Worker's own pages (login, errors) wear the same sign and box.

## Things NOT to do
- No blinking, spinning or moving anything; honour `prefers-reduced-motion`.
- No logo: the name is set in type. One clown: on the sign, and shrunk to 32×32 as the tab icon (`favicon.ico`).
- No drawn imitations of 90s art. Use real period clipart or icons, or nothing.
- No Palatino outside the sign's name and the h1, and no Comic Sans anywhere.
- No colours outside the four primaries, black, white, the neutral greys and the two pale yellows (`--color-hl`, `--color-promo`). The chart keeps its own fixed colours.
- No auto-playing audio, no splash page, no frames.
- No low-contrast "retro" colour combos. All text must meet WCAG AA.
- No fake popups.

## Charts
- Line charts (rank over time, cumulative gross) in a deliberately plain style: white background, `#CCCCCC` 1px grid, a single 2px `#003366` stepped line, square markers, a dashed `#CC0000` line for the chosen date, and an axis in Verdana 11px. They should look like a 2002 Excel chart exported as a GIF, but stay interactive (hover tooltips in a yellow `#FFFFCC` box). Where a chart has several films (Showdown, and the record line on Every #1), each film's line takes the next of five fixed colours, `#cc0000`, `#0033cc`, `#007a00`, `#b35900` and `#660099`, and its name is written beside it in the same colour. On Every #1, the stretch before 1982 (Variety's lists, rentals) is drawn dashed, and a thin black line marks where the rentals end, labelled "Rentals" and "Grosses" on either side. Midway doesn't restyle the chart: these colours are fixed in the chart code, not tokens.
- Use uPlot or Observable Plot for a small bundle; style the chart, not the library chrome.

## Key screens (MVP)
1. **Home:** search box, "This weekend in history" (same weekend N years ago), the current all-time top 10, and site news.
2. **Film page:** header table (title, year, distributor, release date, lifetime totals), a **date picker + measure toggle**, a leaderboard slice around the film at that date (±10 ranks, film highlighted), a rank-over-time chart, and the film's weekend-by-weekend table.
3. **All-time leaderboard as of a date:** date picker, measure toggle (Nominal / CPI-adjusted / Admissions), filters (release year range), a Film rentals switch (count or leave out the totals that include pre-1982 rentals, ‡), and top 100 with "rank change vs 1 year earlier".
4. **Person page:** career totals as of a date, rank among directors/actors as of that date, and filmography table.
5. **Weekend chart:** any weekend 1982→present, laid out like an old Mojo weekend chart.
6. **About / Data notes:** sources, methodology, caveats, and credits in monospace FAQ style.
