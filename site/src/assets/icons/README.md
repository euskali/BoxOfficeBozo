# Icons and clipart

The nav pills, the sign and the home page directory use these. Where real 90s art fits, we use
it. The rest are our own.

## From NCSA Mosaic and the Apache web server (public domain)

| File | Used for |
|---|---|
| `world1.gif` | Home |
| `movie.gif` | Films |
| `text.gif` | About |

Kevin Hughes drew these for NCSA Mosaic for X in the early 1990s. They shipped with NCSA httpd
and still ship with the Apache HTTP Server, the icons you see on its directory listings. Apache's
`docs/icons/README` says they "are in the public domain and may be freely included in any
application". The files here are byte-for-byte copies from
https://github.com/apache/httpd/tree/trunk/docs/icons (20x22 pixels).

## From two 90s clipart discs

These come from two old clipart collections the site's maintainer has: **Clipart Goliath**, a
BBS-era collection whose file lists date the pictures we use to 1990 to 1992, and **12,000
ClipArt Images v2.0** from Crystalvision, a mid-90s CD-ROM. Their pictures are PCX files, many
of them black and white at 88x52, the size of Print Shop graphics. Neither collection's text
files say who drew the pictures or under what terms (the CD's readme is about the picture viewer
it came with), and we don't know who holds the rights now, if anyone does. The maintainer chose to use a few of them on this
non-commercial fan site. If you hold the rights to one and want it off the site, open a
[takedown request](https://github.com/euskali/BoxOfficeBozo/issues/new?template=takedown.md)
and we'll remove it.

Each was cropped to its ink and saved as a GIF with three colours: transparent outside, black
ink, and white paper inside the outline. Pictures bigger than their box were shrunk by how much
of each new pixel was ink. The nav icons were shrunk to fit 18x20 and given a 1px white edge, as
GIFs cut from a white page had, so they show up on every pill colour. Nothing was redrawn.

The clown is the one picture in colour. The site's maintainer coloured it in MS Paint at four
times its size, in the site's red, yellow, green and blue (their blue was nudged to the site's
`#0033CC`), and it was shrunk back by giving each 4x4 block its colour. White outside the
outline is transparent.

| File | Used for | Size | Original file |
|---|---|---|---|
| `icons/trophy.gif` | Leaderboard pill | 12x22 | Clipart Goliath `SPORTS/PCX/TROPHY.PCX` |
| `icons/people.gif` | People pill | 20x21 | 12,000 ClipArt Images `SYMBOLS/MEN.PCX` |
| `icons/cash.gif` | Weekend Charts pill | 15x22 | Clipart Goliath `SIGNS/PCX/BAGOCASH.PCX` |
| `../../public/img/clown.gif` | The sign, and the login page's sign | 57x49 | Clipart Goliath `PEOPLE/PCX/CLOWN3.PCX`, coloured in MS Paint |
| `clipart/trophy.gif` | Home directory: All-time leaderboard | 27x52 | Clipart Goliath `SPORTS/PCX/TROPHY.PCX` |
| `clipart/clapper.gif` | Home directory: Films A to Z | 81x49 | Clipart Goliath `ENTERT/PCX/CLAPPERB.PCX` |
| `clipart/director.gif` | Home directory: People | 72x52 | Clipart Goliath `ENTERT/PCX/DIRECTOR.PCX` |
| `clipart/projector.gif` | Home directory: Weekend charts | 75x51 | Clipart Goliath `ENTERT/PCX/MOVIE.PCX` |
| `clipart/clock.gif` | Home directory: Old leaderboards | 85x48 | Clipart Goliath `HOUSEH/PCX/CLOCK.PCX` |
| `clipart/info.gif` | Home directory: About the data | 49x52 | 12,000 ClipArt Images `SYMBOLS/INFO.PCX` |

Paths in the table are relative to `site/src/assets/`. The discs also hold studio logos and
cartoon characters (Batman, Ghostbusters, Calvin), which we leave alone.

## Our own (hand-made pixel SVGs, 16x16)

`ticket.svg`, `search.svg` and `star.svg`. Nothing uses them yet.
