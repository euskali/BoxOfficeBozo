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
`#0033CC`), and it was shrunk back by giving each 4x4 block its colour. The tab icon,
`favicon.ico`, is the same 4x file made square with clear rows above and below and shrunk to
32x32, each pixel taking the colour that covers most of it. In both, white outside the
outline is transparent.

| File | Used for | Size | Original file |
|---|---|---|---|
| `icons/trophy.gif` | Leaderboard pill | 12x22 | Clipart Goliath `SPORTS/PCX/TROPHY.PCX` |
| `icons/people.gif` | People pill | 20x21 | 12,000 ClipArt Images `SYMBOLS/MEN.PCX` |
| `icons/cash.gif` | Weekend Charts pill | 15x22 | Clipart Goliath `SIGNS/PCX/BAGOCASH.PCX` |
| `../../public/img/clown.gif` | The sign, and the login page's sign | 57x49 | Clipart Goliath `PEOPLE/PCX/CLOWN3.PCX`, coloured in MS Paint |
| `../../public/favicon.ico` | The browser tab icon | 32x32 | The same clown, shrunk to 32x32 from the coloured 4x file |
| `clipart/trophy.gif` | Home directory: All-time leaderboard | 27x52 | Clipart Goliath `SPORTS/PCX/TROPHY.PCX` |
| `clipart/clapper.gif` | Home directory: Films A to Z | 81x49 | Clipart Goliath `ENTERT/PCX/CLAPPERB.PCX` |
| `clipart/director.gif` | Home directory: People | 72x52 | Clipart Goliath `ENTERT/PCX/DIRECTOR.PCX` |
| `clipart/projector.gif` | Home directory: Weekend charts | 75x51 | Clipart Goliath `ENTERT/PCX/MOVIE.PCX` |
| `clipart/clock.gif` | Home directory: Old leaderboards | 85x48 | Clipart Goliath `HOUSEH/PCX/CLOCK.PCX` |
| `clipart/info.gif` | Home directory: About the data | 49x52 | 12,000 ClipArt Images `SYMBOLS/INFO.PCX` |

Paths in the table are relative to `site/src/assets/`. The discs also hold studio logos and
cartoon characters (Batman, Ghostbusters, Calvin), which we leave alone.

## From three 90s clipart CD-ROMs on the Internet Archive

The home directory's newer sections use pictures from copies of three CD-ROMs that the Internet
Archive keeps. Only the pictures used here were downloaded, one file at a time from inside each
disc image.

- **3003 Color Clip Art Masterpieces** (SoftKey, 1994;
  [archive.org/details/ClipArtCollection](https://archive.org/details/ClipArtCollection)). Every
  picture comes as a 16-colour PCX. The disc's manual covers only installing and browsing, and
  says nothing about using the art.
- **The Professional Fonts & Clip Art CD-ROM v1.0** (1994;
  [archive.org/details/the-professional-fonts-clip-art-cd-rom-v-1.0](https://archive.org/details/the-professional-fonts-clip-art-cd-rom-v-1.0)),
  a disc of BBS shareware packs. The open clapperboard's folder has a file list and no terms. The
  question mark is from TRAXX Productions' pack, whose README says that if you use the disk and
  like the art you "should register your disk" for $20. Nobody has.
- **Clipart Cornucopia** (Walnut Creek CDROM, 1994;
  [archive.org/details/Clip-Art_Cornucopeia_CD-ROM_February_1994](https://archive.org/details/Clip-Art_Cornucopeia_CD-ROM_February_1994)).
  Its README lets the disc's buyers use the pictures "for their personal and business uses
  without restriction". We didn't buy the disc.

So none of these is a clear licence for this site either. As with the two discs above, the
maintainer chose to use a few pictures on this non-commercial fan site, and a
[takedown request](https://github.com/euskali/BoxOfficeBozo/issues/new?template=takedown.md)
removes any of them.

The black and white ones were made the same way as the pictures above. The colour ones were cut
out the same way, and black was shrunk the same way, by how much of each new pixel was black, so
outlines survive. Every other new pixel took the colour that covered most of it, from the file's
own 16 colours. Nothing was redrawn.

| File | Used for | Size | Original file |
|---|---|---|---|
| `clipart/ribbon.gif` | Home directory: Every all-time #1 | 30x52 | 3003 Color Clip Art Masterpieces `PC_ART/PCX/GOALS/RIBBON1.PCX`, in colour |
| `clipart/clapper-open.gif` | Not used now (the home directory's Showdown entry until Dec 2026) | 54x52 | The Professional Fonts & Clip Art CD-ROM `CLP_ART/CLP_PCX/GRAPHICS/CLAPPER2.PCX` |
| `clipart/globe.gif` | Home directory: Worldwide box office | 42x52 | 3003 Color Clip Art Masterpieces `PC_ART/PCX/WRLDMAPS/GLOBE.PCX`, in colour |
| `clipart/mic.gif` | Not used now (the home directory's all-time quiz entry until Dec 2026, its Blank Check entry before that) | 25x52 | Clipart Cornucopia `IMAGES/ELECTRIC/MIC1B4.PCX` (its light grey is paper) |
| `clipart/camera.gif` | Home directory: Old all-time lists | 80x52 | Clipart Cornucopia `IMAGES/PHOTOGRY/CLAP1A1.PCX` (its light grey is paper) |
| `clipart/question.gif` | Home directory: The Box Office Game | 53x52 | The Professional Fonts & Clip Art CD-ROM `CLP_ART/CLP_PCX/TRAXXPCX/QUEST1.PCX` |

## Our own (hand-made pixel SVGs, 16x16)

`ticket.svg`, `search.svg` and `star.svg`. Nothing uses them yet.
