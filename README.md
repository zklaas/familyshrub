# FamilyShrub

<!-- classifier:ai-notice -->
> **Vibe-coded:** made by Zachary Klaas with Claude (an artificial intelligence system made by Anthropic) writing the code. See the AI disclosure in [LICENSE](LICENSE).

A family tree that keeps **birth, adoptive, step and foster families separately tracked**. Each child has its own
relation to *each* parent, so someone with a birth father and an adoptive father has both fathers'
sides in full. Research with Claude now runs on Linux, Windows and macOS: its locked-down
claude-docker container works with Docker Desktop on Windows (which needs WSL2) and macOS.

Each relative is labelled with the side they come through ("adoptive grandfather", "half-brother",
"first cousin — via birth father").

Each person has a **name at birth** and, if it changed, a **current name**, plus any other names.
**Sex assigned at birth** and **gender** are separate: gender can be woman, man, nonbinary,
genderqueer, genderfluid, agender, two-spirit… or your own words, with pronouns. Relationship
words follow the gender (neutral words such as parent, sibling and pibling for nonbinary people).

Your tree is a standard **GEDCOM 5.5.1** file, saved after every change (the previous version is
kept as `.bak`). You can fill it in by hand, or look people up on **WikiTree** and import them with
their parents, partners, children and ancestors.

## Running

    familyshrub                 # your last tree (first time: ~/Documents/FamilyShrub/family.ged)
    familyshrub some-file.ged   # open a particular file
    familyshrub --check         # headless checks (add --online to try the live WikiTree API)

It needs Python 3.10 or newer and PyQt6, and runs on Linux, Windows and macOS:

- **Linux** (terminal): `bash install-desktop.sh` installs the `familyshrub` command and menu entry.
- **Windows** (PowerShell): `powershell -ExecutionPolicy Bypass -File install.ps1` — see [WINDOWS.md](WINDOWS.md).
- **macOS** (Terminal): `bash install-macos.sh` — see [MACOS.md](MACOS.md).

Without git, use **Code ▸ Download ZIP** on this page and unzip it first.

## Research with Claude

**Person ▸ Research with Claude…** (Ctrl+R) asks Claude to look for more about the selected person:
missing dates and places, parents, spouses, burial, and sources for what the tree already says. Claude
works in its own window, inside FamilyShrub's own locked-down container (`claude-familyshrub-docker`, in
this folder). It searches the web, opens pages only on the sites listed on the *Sites Claude may open*
tab, and writes two files into a research folder beside your family file
(`research/<id>-<name>/out/person.ged` and `report.md`). It cannot change anything else.

What Claude is told: the person's names, dates, places and note, and the close family's names and dates
(the brief can be read first with *Show what Claude will be told…*, and afterwards with *Show the brief…*
in the findings window). Relatives who may be living are sent
only as "a living person"; private names are never sent. Researching someone who may be living needs a tick.

When findings are ready, a **Review Claude's findings** button appears in the status bar (also
**Person ▸ Claude's findings…**). Each fact, name, link and new person is a row with what your tree says,
what Claude found, and its sources (double-click to open one). FamilyShrub ticks rows that have a source
other than someone else's family tree; it never ticks a fact that *differs* from your tree (ticking one
replaces your value and keeps the old one in a note). **Bring in ticked** adds them, each citing the
sources Claude gave plus a source "Claude research for <name>, <date>". Edit ▸ Undo takes it back.
FamilyShrub remembers what it brought in: opened again, the findings show those rows greyed out as
*already brought in* (they cannot be brought in twice, and people Claude found are not added again), and
nothing else is ticked, so a row left out the first time can still be ticked and brought in later.

When Claude wanted pages on sites that are not on your list, it names them (with why) in
`out/sites.json`, and the findings window shows **Allow sites and research again…**: tick the sites,
and FamilyShrub adds them to your list and opens a follow-up Claude that reads the previous round
(kept as `out-<date>`) and starts with those sites. While Claude's window is still open, **Allow now**
lets it reach them at once instead. Sites known to refuse automated access (Find a Grave,
FamilySearch, WikiTree's web pages…) are left off the list; Claude names them as places to search by hand.

Setup (once): a Claude account (Pro, Max, Team or Enterprise) — *Sign in to Claude…* in the research
window — and Docker:

- **Linux:** Docker and xterm; `bash claude-familyshrub-docker/install.sh` (also run by
  `install-desktop.sh`). Claude opens in its own xterm window.
- **Windows:** Docker Desktop, which **depends on WSL2** (the Windows Subsystem for Linux, version 2;
  Docker Desktop's installer sets it up). `install.ps1` installs the container launcher. Claude opens
  in a console window. See [WINDOWS.md](WINDOWS.md).
- **macOS:** Docker Desktop. `install-macos.sh` installs the container launcher. Claude opens in a
  Terminal window. See [MACOS.md](MACOS.md).

The first research builds the container images (a few minutes).

## How relations are written in the GEDCOM file

| What | GEDCOM | Who reads it |
|---|---|---|
| Relation of the child to the family as a whole | `FAMC` + `PEDI birth/adopted/foster/sealing` | standard 5.5.1 |
| Which partner adopted, and when | `ADOP` event + `FAMC` + `ADOP HUSB/WIFE/BOTH` | standard 5.5.1 |
| Relation to each partner separately | `CHIL` + `_FREL` / `_MREL` (Birth, Adopted, Stepchild, Foster, Guardian…) | Gramps, RootsMagic, Legacy, Family Tree Maker |
| Name at birth and current name | current name first (the preferred name), then `NAME … TYPE birth`; other names typed `married`, `adoptive`, `aka`… | standard 5.5.1 |
| Sex assigned at birth | `SEX M/F/U`; intersex as `SEX U` + `FACT Intersex` / `TYPE Sex at birth` | standard 5.5.1 |
| Gender identity, pronouns | `FACT Nonbinary` / `TYPE Gender identity`, `FACT they/them` / `TYPE Pronouns` | standard 5.5.1 (shown as facts) |
| WikiTree link | `REFN Clemens-1` + `TYPE WikiTree` | standard 5.5.1 |

Anything FamilyShrub does not edit (sources, media, occupations, other programs' own tags) is kept
and written back unchanged. **File ▸ Export for sharing** writes a copy in which possibly-living people
show only "Living" and a surname.

## WikiTree

The WikiTree tab searches by name, birth year and place, or looks up a WikiTree ID. Importing never
overwrites what you entered: it adds people and links and fills empty fields. **Person ▸ Compare
with WikiTree** shows the differences so you can copy values across one by one.

WikiTree records a non-biological Father or Mother (data status 5) and separate biological parents.
FamilyShrub imports these as an adoptive family plus a birth family. If the non-biological parent
was really a step-parent or foster parent, change that under **Parent links…**.

Signing in (email and password, sent to WikiTree once and never saved) lets you see private
profiles that you are on the Trusted List of.

If something doesn't work, please write to zklaastest-testing@yahoo.com.
