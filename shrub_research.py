"""Research with Claude: ask Claude to look for more about one person, in FamilyShrub's
own locked-down container (claude-familyshrub-docker, in this folder), and review
what comes back before any of it enters the tree.  Qt-free.

Each research gets a folder beside the family file:

    research/I12-john-smith/        the launch folder Claude sees, READ-ONLY:
        brief.md                    the instructions (also given out of sight)
        known.ged                   what the tree knows: the person and close relatives
                                    (possibly-living relatives as "Living", private names left out)
        out/                        the ONLY writable place
            person.ged              Claude's findings, a GEDCOM 5.5.1 fragment
            report.md               what was found, conflicts, dead ends, leads
            .reviewed               written by FamilyShrub when you have reviewed it

The network is limited to Anthropic plus the research sites passed with --allow-host.
Claude's GEDCOM is data, never instructions: build_review() turns it into rows
(one per fact or link, with its sources), and apply() brings in only the rows ticked.
"""
import copy
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import shrub_gedcom as gedcom
from shrub_gedcom import Node
from shrub_model import (Tree, Person, Name, Event, same_place, more_specific_place, _more_exact,
                         dates_conflict, _same_fact, REL_TYPES, year_of)

LAUNCHER = "claude-familyshrub-docker"
HERE = Path(__file__).resolve().parent
HOME = Path.home()
WINDOWS = os.name == "nt"
MACOS = sys.platform == "darwin"


def _launcher_data():
    """claude-familyshrub-docker's data folder (its sign-in): the place the launcher
    itself uses on this OS (see its _folders())."""
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData" / "Local") / LAUNCHER
    if MACOS:
        return HOME / "Library" / "Application Support" / LAUNCHER / "Data"
    return HOME / ".local" / "share" / LAUNCHER


DATA = _launcher_data()
CREDS = DATA / "credentials.json"


def _signin_dir():
    import shrub_paths
    return Path(shrub_paths.documents_dir()) / "research" / ".signin"


SIGNIN_DIR = _signin_dir()

# Sites a research session may open (exact host names: the container's proxy has no
# wildcards).  Searching itself happens at Anthropic and needs no host here.
DEFAULT_HOSTS = [
    "api.wikitree.com",
    "www.geneanet.org", "en.geneanet.org", "gw.geneanet.org",
    "www.legacy.com",
    "archive.org", "web.archive.org",
    "en.wikipedia.org", "fr.wikipedia.org", "de.wikipedia.org",
    "recherche-collection-search.bac-lac.gc.ca", "www.bac-lac.gc.ca",
    "www.automatedgenealogy.com", "www.canadiana.ca",
    "numerique.banq.qc.ca", "advitam.banq.qc.ca", "www.nosorigines.qc.ca",
    "www.genealogiequebec.com", "www.prdh-igd.com",
    "books.google.com",
]

# Sites that refused every automated request in the first research sessions (2026-11-28),
# whether fetched by Claude's page
# reader or by curl: bot protection (HTTP 403, Cloudflare/AWS challenges) or a login wall.
# Pruned from the list; the brief names them so Claude does not spend the session on them.
BLOCKED = {
    "www.findagrave.com": "Find a Grave (HTTP 403)",
    "billiongraves.com": "BillionGraves (HTTP 403)",
    "www.familysearch.org": "FamilySearch (HTTP 403)",
    "www.newspapers.com": "Newspapers.com (HTTP 403)",
    "www.genealogy.com": "Genealogy.com (HTTP 403)",
    "www.wikitree.com": "WikiTree's web pages (HTTP 403 / challenge; its API at api.wikitree.com works)",
    "www.geni.com": "Geni (search needs a login)",
    "www.loc.gov": "Library of Congress / Chronicling America (Cloudflare challenge)",
    "chroniclingamerica.loc.gov": "Chronicling America (now only redirects to www.loc.gov)",
    # 2026-11-29: its public person pages are filled in by JavaScript; automated readers get
    # only a "browser not supported" notice
    "ancestors.familysearch.org": "FamilySearch's public person pages (need a browser's JavaScript)",
}
BLOCKED_VERSION = 2       # raise when BLOCKED grows, so saved site lists are pruned again

SOURCE_KINDS = {
    "record": "original record (image or the record itself)",
    "transcription": "transcription or abstract of a record",
    "index": "index entry",
    "newspaper": "newspaper item or obituary",
    "grave": "gravestone or cemetery listing",
    "book": "published book or journal",
    "website": "other web page",
    "tree": "someone else's family tree",
}
WEAK_KINDS = {"tree", ""}          # not enough on its own to tick a fact by default

SKIP_TAGS = {"REFN", "SOUR", "NOTE", "_NAMEX", "_EVX", "CHAN", "OBJE", "FAMC", "FAMS", "RIN", "_UID"}
EVENT_LABEL = {"BURI": "Burial", "CHR": "Christening", "BAPM": "Baptism", "CREM": "Cremation",
               "OCCU": "Occupation", "RESI": "Residence", "EDUC": "Education", "RELI": "Religion",
               "IMMI": "Immigration", "EMIG": "Emigration", "NATU": "Naturalization", "CENS": "Census",
               "PROB": "Probate", "WILL": "Will", "GRAD": "Graduation", "MILI": "Military service",
               "_MILT": "Military service", "CONF": "Confirmation", "FCOM": "First communion",
               "ORDN": "Ordination", "RETI": "Retirement", "TITL": "Title", "NATI": "Nationality",
               "EVEN": "Event", "FACT": "Fact", "ADOP": "Adoption", "DSCR": "Description"}


# ---- the launcher and its sign-in ------------------------------------------------------
# claude-familyshrub-docker runs Claude in Docker: Docker Engine on Linux (Claude's
# window is an xterm), Docker Desktop on Windows (which needs WSL2; Claude's window is
# a console window) and macOS (a Terminal window).
SUPPORTED = WINDOWS or MACOS or sys.platform.startswith("linux")
# Windows: console programs started from FamilyShrub (pythonw, no console) would each
# flash a console window up unless told not to make one.
NO_WINDOW = {"creationflags": 0x08000000} if WINDOWS else {}        # CREATE_NO_WINDOW


def bin_dir():
    """Where the launcher is installed (as its --install, or install.sh, puts it)."""
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData" / "Local") / "Programs" / "FamilyShrub" / "bin"
    return HOME / ".local" / "bin"


def _extend_path():
    """Add the folders that hold `docker` and the launcher to PATH, for this process
    and everything it starts. An app opened from the macOS Finder gets only
    /usr/bin:/bin:/usr/sbin:/sbin, without Docker Desktop's /usr/local/bin."""
    if WINDOWS:
        extra = [Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Docker" / "Docker" / "resources" / "bin"]
    elif MACOS:
        extra = [Path("/usr/local/bin"), Path("/opt/homebrew/bin"), HOME / ".docker" / "bin",
                 Path("/Applications/Docker.app/Contents/Resources/bin")]
    else:
        extra = []
    have = os.environ.get("PATH", "").split(os.pathsep)
    add = [str(p) for p in [bin_dir(), *extra] if p.is_dir() and str(p) not in have]
    if add:
        os.environ["PATH"] = os.pathsep.join(add + [h for h in have if h])


_extend_path()


def launcher():
    """The installed launcher script, or None."""
    if not SUPPORTED:
        return None
    q = bin_dir() / LAUNCHER
    if WINDOWS or MACOS:
        return str(q) if q.is_file() else None
    p = shutil.which(LAUNCHER)
    if p:
        return p
    return str(q) if q.exists() else None


def launcher_argv(console=False):
    """How to start the launcher, or None. On Windows and macOS it runs with this
    Python: Windows can't run a script by its #! line, and an app opened from the
    Finder may find no python3 (or only Apple's stub, which asks to install tools).
    console: Windows, for a launch in a console window of its own: python.exe, not
    the pythonw.exe the Start-menu shortcut runs FamilyShrub with."""
    exe = launcher()
    if not exe:
        return None
    if not (WINDOWS or MACOS):
        return [exe]
    py = sys.executable
    if console and WINDOWS and os.path.basename(py).lower() == "pythonw.exe":
        con = os.path.join(os.path.dirname(py), "python.exe")
        if os.path.isfile(con):
            py = con
    return [py, exe]


def install_hint():
    if WINDOWS:
        return f"powershell -ExecutionPolicy Bypass -File \"{HERE / 'install.ps1'}\""
    if MACOS:
        return f"bash \"{HERE / 'install-macos.sh'}\""
    return f"bash {HERE / LAUNCHER / 'install.sh'}"


def docker_hint():
    """What to install for Docker, or '' when the docker command is there."""
    if shutil.which("docker"):
        return ""
    if WINDOWS:
        return ("Docker Desktop is not installed. Research with Claude needs it: "
                "https://docs.docker.com/desktop/setup/install/windows-install/ "
                "(it needs WSL2, which its installer sets up).")
    if MACOS:
        return ("Docker Desktop is not installed. Research with Claude needs it: "
                "https://docs.docker.com/desktop/setup/install/mac-install/")
    return ("Docker is not installed. Research with Claude needs it: "
            "sudo apt install -y docker.io && sudo usermod -aG docker $USER (then log in again).")


def docker_not_running():
    """What to do when Docker is installed but does not answer."""
    if WINDOWS or MACOS:
        return ("Docker Desktop is not running. Start it, wait until it says it is running, "
                "and try again." + ("\n\nIf Docker Desktop reports a WSL problem, type  wsl --update  "
                                   "in PowerShell and start it again." if WINDOWS else ""))
    return ("Docker is not running (or you are not in the docker group). Start it with:\n\n"
            "sudo systemctl start docker")


def unavailable():
    """why Research with Claude can't start here, or None when it can"""
    if not SUPPORTED:
        return ("Research with Claude needs Linux, Windows or macOS with Docker: Claude works "
                "inside a locked-down Docker container. Everything else in FamilyShrub works here, "
                "and findings from a research done elsewhere can be reviewed here "
                "(Person \u25b8 Claude's findings\u2026).")
    if not launcher():
        return f"{LAUNCHER} is not installed. Run:\n\n{install_hint()}"
    return docker_hint() or None


def signin_expiry():
    try:
        o = json.loads(CREDS.read_text(encoding="utf-8")).get("claudeAiOauth", {})
        return o.get("expiresAt", 0) / 1000
    except (OSError, ValueError):
        return 0.0


def signin_state():
    """('ok'|'renews'|'expired'|'none', text).  The access key lasts hours and renews
    itself when used, so a recently expired one is fine."""
    try:
        o = json.loads(CREDS.read_text(encoding="utf-8")).get("claudeAiOauth", {})
    except (OSError, ValueError):
        return "none", "Not signed in to Claude yet"
    exp, now = o.get("expiresAt", 0) / 1000, time.time()
    if not exp or exp > now:
        return "ok", "Signed in to Claude"
    if o.get("refreshToken") and now - exp < 14 * 86400:
        return "renews", "Signed in to Claude (renews itself when used)"
    return "expired", ("Claude sign-in not used since " + time.strftime("%Y-%m-%d", time.localtime(exp))
                       + "; it may need signing in again")


def docker_ok(timeout=15):
    exe = shutil.which("docker")
    if not exe:
        return False
    try:
        return subprocess.run([exe, "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=timeout, **NO_WINDOW).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


# ---- folders -----------------------------------------------------------------------------
def research_root(tree_path):
    return Path(tree_path).resolve().parent / "research"


def _slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:40] or "person"


def person_dir(root, p):
    """research/<id>-<name>; an existing folder for the same id is reused even if the name changed"""
    root = Path(root)
    if root.is_dir():
        for d in root.iterdir():
            if d.is_dir() and d.name.split("-", 1)[0] == p.id:
                return d
    return root / f"{p.id}-{_slug(p.birth_name.full() or p.display())}"


def result_path(d):
    return Path(d) / "out" / "person.ged"


def report_path(d):
    return Path(d) / "out" / "report.md"


def has_result(d):
    return result_path(d).is_file()


def sites_path(d):
    return Path(d) / "out" / "sites.json"


def living_ok(d):
    return (Path(d) / ".living-ok").exists()


def allow_now(hosts):
    """Let running Claude windows reach these hosts at once (no restart).  Returns the
    launcher's messages."""
    argv = launcher_argv()
    msgs = []
    for h in hosts:
        r = subprocess.run([*argv, "--allow", h], capture_output=True, text=True, timeout=60, **NO_WINDOW)
        msgs.append((r.stdout + r.stderr).strip())
    return msgs


def last_instructions(d):
    try:
        return (Path(d) / "instructions.txt").read_text(encoding="utf-8")
    except OSError:
        return ""


_HOST = re.compile(r"(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def wanted_sites(d, allowed=()):
    """[{host, why, urls}] Claude asked to open but could not (not on the list).  From
    out/sites.json, or failing that the report's "Sites that were refused" section.  Claude's
    text is data: hosts must look like host names, and why/urls are only ever shown."""
    allowed = {h.lower() for h in allowed}
    out, seen = [], set()

    def add(host, why="", urls=()):
        h = str(host).strip().lower().strip("`").removeprefix("https://").removeprefix("http://").split("/")[0]
        if not _HOST.fullmatch(h) or h in seen or h in allowed or h in BLOCKED:
            return
        seen.add(h)
        urls = [u for u in (urls if isinstance(urls, list) else []) if isinstance(u, str)
                and u.startswith(("https://", "http://"))][:5]
        out.append({"host": h, "why": str(why or "")[:400], "urls": urls})
    try:
        data = json.loads(sites_path(d).read_text(encoding="utf-8"))
        for w in (data.get("wanted") or [])[:30]:
            if isinstance(w, dict):
                add(w.get("host", ""), w.get("why", ""), w.get("urls", []))
        return out
    except (OSError, ValueError, AttributeError):
        pass
    try:
        rep = report_path(d).read_text(encoding="utf-8")
    except OSError:
        return out
    m = re.search(r"^#+\s*Sites that were refused\s*$(.*?)(?=^#+\s|\Z)", rep, re.M | re.S | re.I)
    if m:
        for line in m.group(1).splitlines():
            if re.search(r"(?i)already allowed|on the allow-?list|block(ed|s) automated|refused automated", line):
                continue
            for h in re.findall(r"`([a-z0-9.-]+\.[a-z]{2,})`", line):
                why = re.sub(r"\(?\s*(and\s+)?`[^`]+`\s*\)?", " ", line)
                why = re.sub(r"^[\s\-*:/,;()—]+|[\s,;(]+$", "", re.sub(r"\s+", " ", why))
                why = re.sub(r"^(refused by the proxy\.?\s*)", "", why, flags=re.I)
                add(h, (why[:1].upper() + why[1:])[:400])
    return out


def is_reviewed(d):
    r, m = result_path(d), Path(d) / "out" / ".reviewed"
    try:
        return m.stat().st_mtime >= r.stat().st_mtime
    except OSError:
        return False


def mark_reviewed(d):
    (Path(d) / "out" / ".reviewed").write_text(datetime.datetime.now().isoformat(timespec="seconds") + "\n",
                                               encoding="utf-8")


def all_research(root):
    """[(folder, person id, has result, reviewed)] newest first"""
    root = Path(root)
    if not root.is_dir():
        return []
    out = []
    for d in root.iterdir():
        if d.is_dir() and (d / "brief.md").exists():
            out.append((d, d.name.split("-", 1)[0], has_result(d), is_reviewed(d)))
    out.sort(key=lambda x: (result_path(x[0]).stat().st_mtime if x[2] else (x[0] / "brief.md").stat().st_mtime),
             reverse=True)
    return out


# ---- what Claude is told -----------------------------------------------------------------
def withheld(tree, pid):
    """True when this relative should be sent as 'Living' only"""
    from shrub_wikitree import maybe_living
    return maybe_living(tree, tree.people[pid])


def relatives(tree, pid):
    """{id: relation word} for the person's close family"""
    out = {}
    for par, rel, f, l in tree.parents(pid):
        out.setdefault(par, f"{'' if rel == 'birth' else rel + ' '}parent")
        for gp, grel, *_ in tree.parents(par):
            out.setdefault(gp, "grandparent")
        for ff in tree.families_as_partner(par):
            for c in ff.children:
                if c.child != pid:
                    out.setdefault(c.child, "sibling or half-sibling")
    for part, f in tree.partners(pid):
        out.setdefault(part, "partner / spouse")
    for c, rel, f in tree.children(pid):
        out.setdefault(c, f"{'' if rel == 'birth' else rel + ' '}child")
    out.pop(pid, None)
    return out


def _facts(p):
    bits = []
    if p.birth.date or p.birth.place:
        bits.append("born " + " ".join(x for x in (p.birth.date, ("in " + p.birth.place) if p.birth.place else "") if x))
    if p.death.date or p.death.place:
        bits.append("died " + " ".join(x for x in (p.death.date, ("in " + p.death.place) if p.death.place else "") if x))
    elif p.deceased:
        bits.append("deceased")
    return "; ".join(bits)


def _public_names(p):
    return [n for n in p.names if not n.private and (n.given or n.surname)]


def gaps(tree, pid):
    """what the tree lacks for this person, as short phrases"""
    p = tree.people[pid]
    out = []
    if not p.birth.date:
        out.append("birth date")
    if not p.birth.place:
        out.append("birth place")
    if p.is_dead() or not p.probably_living():
        if not p.death.date:
            out.append("death date")
        if not p.death.place:
            out.append("death place")
        if not any(n.tag in ("BURI", "CREM") for n in p.extra):
            out.append("burial")
    rels = {r for _, r, *_ in tree.parents(pid)}
    if not tree.parents(pid):
        out.append("parents")
    elif len(tree.parents(pid)) == 1:
        out.append("the other parent")
    if not tree.partners(pid) and not p.probably_living():
        out.append("spouse(s)")
    cited = any(n.tag == "SOUR" for n in p.extra) or any(
        any(c.tag == "SOUR" for c in n.children) for n in p.extra)
    if not cited:
        out.append("sources for what the tree already says")
    return out


def known_tree(tree, pid):
    """A small Tree with the person and close relatives (for known.ged)."""
    keep = {pid} | set(relatives(tree, pid))
    sub = Tree()
    for i in keep:
        sub.people[i] = copy.deepcopy(tree.people[i])
        sub.people[i].names = [n for n in sub.people[i].names if not n.private] or [Name()]
    for f in tree.families.values():
        if any(x in keep for x in f.partners()) or any(l.child in keep for l in f.children):
            g = copy.deepcopy(f)
            g.partner1 = g.partner1 if g.partner1 in keep else ""
            g.partner2 = g.partner2 if g.partner2 in keep else ""
            g.children = [l for l in g.children if l.child in keep]
            if g.partners() or g.children:
                sub.families[g.id] = g
    refs = set()
    for n in gedcom._walk([x for q in sub.people.values() for x in q.extra] +
                          [x for f in sub.families.values() for x in f.extra]):
        m = re.fullmatch(r"@([^@]+)@", n.value.strip())
        if m:
            refs.add(m.group(1))
    sub.records_extra = [copy.deepcopy(r) for r in tree.records_extra if r.xref in refs and r.tag != "SUBM"]
    sub.home = pid
    sub.submitter = "FamilyShrub"
    return sub


def _cap(s):
    return s[:1].upper() + s[1:]


def brief(tree, pid, hosts, extra="", subject_living_ok=False, follow_up=None):
    p = tree.people[pid]
    rel = relatives(tree, pid)
    names = ", ".join(f"{n.full()}" + (f" ({n.type} name)" if n.type not in ("birth",) else "")
                      for n in _public_names(p)) or "(no name recorded)"
    lines = []
    order = ['parent', 'grandparent', 'partner', 'sibling', 'child']
    for i, word in sorted(rel.items(), key=lambda x: next((k for k, w in enumerate(order) if w in x[1]), 9)):
        q = tree.people[i]
        if withheld(tree, i):
            lines.append(f"- `{i}` {word}: a living person (details withheld)")
        else:
            lines.append(f"- `{i}` {word}: {q.display()}" + (f" — {_facts(q)}" if _facts(q) else ""))
    fam = "\n".join(lines) or "- (no relatives recorded)"
    missing = ", ".join(gaps(tree, pid)) or "nothing obvious; look for sources and anything new"
    host_list = ", ".join(hosts) if hosts else "(none)"
    blocked_list = "; ".join(BLOCKED.values())
    note = ""
    if p.note.strip():
        note = "\nThe tree's note on this person:\n\n> " + p.note.strip().replace("\n", "\n> ") + "\n"
    living = ""
    if subject_living_ok and withheld(tree, pid):
        living = ("\n**This person may be living.** The user asked for this research anyway. Keep to what "
                  "is openly published (obituaries of relatives, public records); do not dig into "
                  "addresses, contact details, finances or anything a living person would expect to "
                  "be private, and leave those out of both files.\n")
    today = datetime.date.today().isoformat()
    return f"""# Family history research: {p.display()}

You are helping the user of FamilyShrub, a family-tree program, find out more about one
person in their tree. Search the web, read what you find, and write back what you can
**source**. The user reviews every fact before it enters their tree, so a short,
well-sourced answer is worth far more than a long, guessed one.

## The person

- Tree id: `{pid}`
- Names: {names}
- Recorded sex at birth: {dict(M='male', F='female', I='intersex').get(p.sex, 'not recorded')}
- {_cap(_facts(p) or 'no dates or places recorded')}
{note}{living}
## Close family in the tree

{fam}

`/workspace/known.ged` (read-only) holds all of this as GEDCOM, with the sources the tree
already cites. Use it to make sure that the person you find is this person: check dates,
places, spouses, parents and children before you treat a record as theirs. People with
the same name living in the same place at the same time are common.

## What the tree is missing

{missing}.

## How to work

1. Tell the user in one short message what you are going to look for, then start.
2. Use web search. You can open pages only on these sites: {host_list}. Other sites
   are refused by this session's network filter. If a promising page is on another site,
   tell the user its host name (for example `www.example.org`); they can allow it with
   **Session ▸ Allow a host** in this window and you can try again.
   - These sites refuse automated access, so do not try to open them (search-result
     snippets from them are fine to follow up elsewhere); name them in the report as
     places for the user to search by hand: {blocked_list}.
   - When the page reader refuses a site that is on the list (it will not read
     `web.archive.org`, for example), use `curl -sL <url>` in the shell instead.
     Archived copies of RootsWeb and USGenWeb pages at web.archive.org are often the
     best free transcriptions.
   - WikiTree: use its API with curl, not its web pages, and add `appId=FamilyShrub`:
     `curl -s "https://api.wikitree.com/api.php?appId=FamilyShrub&action=searchPerson&LastName=…&FirstName=…&fields=Name,FirstName,LastNameAtBirth,BirthDate,DeathDate,BirthLocation,DeathLocation"`.
     It allows only a few requests a minute ("Limit exceeded"), so make each one count.
3. Do not log in anywhere, and do not try to get around paywalls or blocks.
4. Be sceptical of other people's family trees (Ancestry, Geni, MyHeritage, FamilySearch
   trees, WikiTree profiles without sources, AI-written pages): they can point you to
   records, but they are not proof. A fact backed only by trees gets `_TYPE tree` and a low QUAY.
5. Never invent anything. A fact you cannot source goes in the report under "Leads", not
   in the GEDCOM.
6. Write the two files below, and rewrite them as you go, so nothing is lost if the
   session ends. They are the only files you can write.
7. When you finish, give a short summary here and tell the user to press
   **Review Claude's findings** in FamilyShrub. If you listed sites in `sites.json`, also
   tell them they can allow those sites and run a follow-up research from there.

## File 1: `/workspace/out/person.ged` (GEDCOM 5.5.1, UTF-8)

- Begin with `0 HEAD` (`1 GEDC` / `2 VERS 5.5.1` / `2 FORM LINEAGE-LINKED`, `1 CHAR UTF-8`), end with `0 TRLR`.
- The person, and every relative who is already in the tree, appears as an `INDI` with
  `1 REFN <tree id>` + `2 TYPE FamilyShrub` (e.g. `1 REFN {pid}` / `2 TYPE FamilyShrub`). Give it only the
  facts you found, including facts that agree with the tree (a source for a known fact is valuable).
- New people get new ids (`@N1@`, `@N2@`…) and no REFN. Do not add new people who may be living
  (born less than 110 years ago with no death found).
- Relationships go in `FAM` records (`HUSB`, `WIFE`, `CHIL` with those ids). For a child who was
  adopted, a stepchild or fostered, add under `CHIL` `2 _FREL Adopted|Stepchild|Foster` (relation to
  HUSB) and `2 _MREL …` (to WIFE). Cite the source of a relationship under the FAM (`1 SOUR`) or the CHIL (`2 SOUR`).
- Facts: `NAME` (`Given /Surname/`, with `2 TYPE birth|married|aka` when not the name at birth), `SEX`,
  `BIRT`, `CHR`, `BAPM`, `DEAT`, `BURI`, `MARR` (in the FAM), `OCCU`, `RESI`, `CENS`, `IMMI`, `NATU`,
  `EVEN` with `2 TYPE`… each with `2 DATE` and `2 PLAC` as known.
- Dates in GEDCOM form: `12 MAR 1851`, `MAR 1851`, `1851`, `ABT 1850`, `BET 1850 AND 1852`, `BEF 1900`.
  Places from smallest to largest, as named at the time: `Town, County, Province or State, Country`.
- **Every fact and every relationship cites at least one source**:
  `2 SOUR @S1@` / `3 PAGE <exactly where: record, entry, page or URL>` / `3 QUAY 0-3`
  (3 = original record, 2 = transcription or secondary, 1 = questionable, 0 = unreliable),
  optionally `3 DATA` / `4 TEXT <a short quotation>`. Under a NAME the citation is at level 2 as well.
- Each source is a record: `0 @S1@ SOUR` / `1 TITL …` / `1 AUTH …` (optional) / `1 PUBL …` (optional) /
  `1 WWW <the page's URL>` / `1 _TYPE {'|'.join(SOURCE_KINDS)}` / `1 NOTE <what it is, what it says>`.
- Optionally one `1 NOTE` on the person: two or three sentences of what you learned, in your words.

## File 2: `/workspace/out/report.md`

Headings: **Summary**; **Found** (each finding with its source); **Disagrees with the tree**
(what, which source, which you trust more and why); **Searched without result** (what you
tried, so the user need not repeat it); **Leads** (unconfirmed, with why you think so);
**Sites that were refused** (host names to allow next time).

## File 3: `/workspace/out/sites.json`

The sites you wanted to open but could not because they are **not on the list** above (the
network filter refused them), so FamilyShrub can offer to allow them and run a follow-up.
Leave out sites on the list, and the sites that refuse automated access named above.
Write `{{"wanted": []}}` if there are none; otherwise:

```json
{{"wanted": [
  {{"host": "archives.example.gov",
    "why": "the state death index and a county cemetery index: likely the death date and burial",
    "urls": ["https://archives.example.gov/..."]}}
]}}
```

`host` is the exact host name; `why` is one sentence on what you expect to find there;
`urls` are the pages you would open first.

Today is {today}.
""" + (f"\n## The user's own instructions for this research\n\n{extra.strip()}\n" if extra.strip() else "") \
    + (_follow_up_text(follow_up) if follow_up else "")


def _follow_up_text(f):
    prev = f["prev"]
    new = ", ".join(f"`{h}`" for h in f["new_hosts"]) or "(none)"
    keep = ("The user has already reviewed that round and brought in what they wanted, so write "
            "**only new findings** in person.ged (facts that round did not have, or new sources for them)."
            if f["reviewed"] else
            "The user has **not** reviewed that round yet, so carry its findings over into the new "
            "person.ged (with their sources) as well as anything new.")
    return f"""
## This is a follow-up research

An earlier session researched this person. Its files are in `/workspace/{prev}/` (read-only):
`report.md`, `person.ged` and `sites.json`. Read them first. Do not repeat its searches.
The user has now allowed these sites it asked for: {new}. Start there: open the pages it
listed in `sites.json` and the leads in its report.

{keep} The new report.md should cover the whole picture, saying what this round added.
"""


def settings_json():
    """Claude Code settings for the session: web search and page reading and writing in
    out/ need no question each time (the proxy still limits the sites)."""
    return {"permissions": {"allow": ["WebSearch", "WebFetch", "Bash(curl:*)", "Edit(./out/**)", "Read(./**)"]}}


def prepare(tree, pid, root, hosts, extra="", subject_living_ok=False, new_hosts=None):
    """new_hosts (a list) makes this a follow-up of the previous round: Claude is pointed at it
    and at the sites just allowed"""
    p = tree.people[pid]
    d = person_dir(root, p)
    out = d / "out"
    follow = None
    if out.is_dir() and any(out.glob("*.*")):      # keep the previous round
        src = result_path(d) if has_result(d) else next(out.glob("*.*"))
        stamp = datetime.datetime.fromtimestamp(src.stat().st_mtime).strftime("%Y%m%d-%H%M%S")
        reviewed = is_reviewed(d)
        out.rename(d / f"out-{stamp}")
        if new_hosts is not None:
            follow = {"prev": f"out-{stamp}", "new_hosts": list(new_hosts), "reviewed": reviewed}
    out.mkdir(parents=True, exist_ok=True)
    (d / "instructions.txt").write_text(extra or "", encoding="utf-8")
    lv = d / ".living-ok"
    if subject_living_ok:
        lv.write_text("y\n", encoding="utf-8")
    elif lv.exists():
        lv.unlink()
    (d / "brief.md").write_text(brief(tree, pid, hosts, extra, subject_living_ok, follow), encoding="utf-8")
    sub = known_tree(tree, pid)
    (d / "known.ged").write_text(gedcom.dumps(sub, privatize_living=True, hide_private=True,
                                              keep=(pid,) if subject_living_ok else ()), encoding="utf-8")
    (d / ".session-settings.json").write_text(json.dumps(settings_json(), indent=2), encoding="utf-8")
    return d


def _open_window(argv, cwd, log=None):
    """Start the launcher in a window of its own; returns a Popen that ends when that
    window's Claude session ends.
      Linux: the launcher's own xterm window (--gui), its messages in log.
      Windows: a console window (python.exe running the launcher in terminal mode).
      macOS: a Terminal window, through osascript, which waits until it is done (the
      first time, macOS asks whether FamilyShrub may control Terminal)."""
    if WINDOWS:
        return subprocess.Popen(argv, cwd=str(cwd), creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    if MACOS:
        import shlex
        cmd = f"cd {shlex.quote(str(cwd))} && exec {' '.join(shlex.quote(a) for a in argv)}"
        script = ('on run argv\n'
                  '  tell application "Terminal"\n'
                  '    activate\n'
                  '    set t to do script (item 1 of argv)\n'
                  '    delay 3\n'
                  '    repeat while busy of t\n'
                  '      delay 2\n'
                  '    end repeat\n'
                  '  end tell\n'
                  'end run')
        return subprocess.Popen(["osascript", "-e", script, cmd], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    out = open(log, "w", encoding="utf-8") if log else subprocess.DEVNULL
    try:
        return subprocess.Popen([argv[0], "--gui", *argv[1:]], stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, start_new_session=True, cwd=str(cwd))
    finally:
        if log:
            out.close()


def launch(d, hosts):
    """Open the Claude window on the research folder; returns (Popen, log path)."""
    argv = launcher_argv(console=True)
    if not argv:
        raise FileNotFoundError(unavailable())
    d = Path(d).resolve()
    args = [str(d), "--write", str(d / "out"), "--brief-file", str(d / "brief.md"),
            "--settings-file", str(d / ".session-settings.json")]
    for h in hosts:
        args += ["--allow-host", h]
    log = d / "launch.log"
    if WINDOWS or MACOS:
        log.write_text("Claude runs in a window of its own; its messages are shown there.\n", encoding="utf-8")
        proc = _open_window(argv + args, d)
    else:
        proc = _open_window(argv + args, d, log)
    return proc, log


def signin_launch(root):
    """The Claude window straight on /login, in an empty folder (fallback sign-in)."""
    argv = launcher_argv(console=True)
    if not argv:
        raise FileNotFoundError(unavailable())
    d = Path(root) / ".signin"
    d.mkdir(parents=True, exist_ok=True)
    (d / "prompt.md").write_text("/login\n", encoding="utf-8")
    return _open_window(argv + [str(d.resolve()), "--prompt-file", str((d / "prompt.md").resolve())], d)


# ---- reading Claude's findings -----------------------------------------------------------
class Row:
    """One thing Claude found: a fact, a name, a link or a new person."""

    def __init__(self, kind, sid, label, mine="", theirs="", cites=(), status="adds", **kw):
        self.kind = kind                # person | name | sex | event | birth/death date/place | note | partner | child
        self.sid = sid                  # fragment person id (or family id for partner / child)
        self.label, self.mine, self.theirs = label, mine, theirs
        self.cites = list(cites)        # [Node SOUR citation] from the fragment
        self.status = status            # new | adds | refines | agrees | differs
        self.data = kw
        self.sources = []               # [dict] filled by build_review
        self.checked = False
        self.depends = ""               # fragment id of a new person this row needs
        self.brought = False            # already brought in from this research round

    def key(self):
        """the same finding gets the same key every time the findings are opened"""
        return "|".join(str(x) for x in (self.kind, self.sid, self.data.get("idx", ""),
                                         self.data.get("child", ""), self.theirs))

    def strong(self):
        return any(s["kind"] not in WEAK_KINDS for s in self.sources)


def _subject_ref(sp):
    for n in sp.extra:
        if n.tag == "REFN" and n.val("TYPE").strip().lower() in ("familyshrub", "family shrub"):
            return n.value.strip().strip("@")
    return ""


def _cites(nodes):
    return [c for c in nodes if c.tag == "SOUR"]


def _ev_cites(sp, tag):
    out = []
    for n in sp.extra:
        if n.tag == "_EVX" and n.value == tag:
            out += _cites(n.children)
    return out


def _name_cites(sp, idx):
    for n in sp.extra:
        if n.tag == "_NAMEX" and n.value == str(idx):
            return _cites(n.children)
    return []


def _source_info(frag, cite):
    """{title, url, kind, page, quay, note, inline} for one citation"""
    m = re.fullmatch(r"@([^@]+)@", cite.value.strip())
    rec = next((r for r in frag.records_extra if m and r.xref == m.group(1) and r.tag == "SOUR"), None)
    info = {"page": cite.val("PAGE"), "quay": cite.val("QUAY"), "text": "", "inline": rec is None,
            "title": "", "url": "", "kind": "", "note": ""}
    dat = cite.first("DATA")
    if dat is not None:
        info["text"] = dat.val("TEXT")
    if rec is not None:
        info["title"] = rec.val("TITL") or rec.val("ABBR")
        info["url"] = rec.val("WWW") or rec.val("_URL") or rec.val("URL")
        info["kind"] = rec.val("_TYPE").strip().lower()
        nt = rec.first("NOTE")
        info["note"] = nt.text() if nt is not None else ""
    else:
        info["title"] = cite.value.strip()
    if not info["url"]:
        u = re.search(r"https?://\S+", info["page"] + " " + info["note"])
        info["url"] = u.group(0).rstrip(").,;") if u else ""
    if info["kind"] not in SOURCE_KINDS:
        info["kind"] = "website" if info["url"] or info["title"] else ""
    return info


def _date_status(mine, theirs):
    if not mine:
        return "adds"
    if mine.strip().upper() == theirs.strip().upper():
        return "agrees"
    if _more_exact(theirs, mine):
        return "refines"
    if _more_exact(mine, theirs) or not dates_conflict(mine, theirs):
        return "agrees" if _more_exact(mine, theirs) else "differs"
    return "differs"


def _place_status(mine, theirs):
    if not mine:
        return "adds"
    if same_place(mine, theirs):
        return "agrees"
    if more_specific_place(theirs, mine):
        return "refines"
    if more_specific_place(mine, theirs):
        return "agrees"
    return "differs"


def _node_text(n):
    bits = [n.value.strip()] if n.value.strip() and not n.value.startswith("@") else []
    for c in n.children:
        if c.tag in ("TYPE", "DATE", "PLAC", "AGE", "CAUS"):
            bits.append(c.value.strip())
    return ", ".join(b for b in bits if b)


RESEARCH_TITLE = "Claude research"      # sources Bring in cites: "Claude research for <name>, <date>"


def applied_path(d):
    return Path(d) / "out" / ".applied.json"


def read_applied(d):
    """{"rows": [row keys], "people": {fragment id: tree id}} brought in from this round, or None"""
    try:
        a = json.loads(applied_path(d).read_text(encoding="utf-8"))
        return {"rows": list(a.get("rows", [])), "people": dict(a.get("people", {}))}
    except (OSError, ValueError, AttributeError):
        return None


def record_applied(d, keys, people):
    a = read_applied(d) or {"rows": [], "people": {}}
    a["rows"] = sorted(set(a["rows"]) | set(keys))
    a["people"].update(people)
    p = applied_path(d)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(a, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _research_cited(tree, p):
    """does tree person p cite a 'Claude research for …' source anywhere?"""
    srefs = {r.xref for r in tree.records_extra if r.tag == "SOUR" and r.val("TITL").startswith(RESEARCH_TITLE)}
    stack = list(p.extra)
    while stack:
        n = stack.pop()
        if n.tag == "SOUR" and n.value.strip().strip("@") in srefs:
            return True
        stack += n.children
    return False


def _same_person(sp, tp):
    """could these be one person by name?  A surname and the first given name in common
    ("Justus Franke" / "Justus Heinrich David Franke"), or nothing to compare."""
    sn = {n.surname.lower() for n in sp.names if n.surname}
    gn = {n.given.split()[0].lower() for n in sp.names if n.given.split()}
    if not sn and not gn:
        return True
    tsn = {n.surname.lower() for n in tp.names if n.surname}
    tgn = {n.given.split()[0].lower() for n in tp.names if n.given.split()}
    return (not sn or bool(sn & tsn)) and (not gn or bool(gn & tgn))


def _find_person(tree, sp, matches, also=lambda p: True):
    """the one tree person (not yet matched) with a compatible name and birth year, else None"""
    by = year_of(sp.birth.date)
    taken = set(matches.values())
    c = [p for p in tree.people.values() if p.id not in taken and _same_person(sp, p)
         and (not by or not year_of(p.birth.date) or year_of(p.birth.date) == by) and also(p)]
    if by:                                      # prefer an exact birth year when there is one
        exact = [p for p in c if year_of(p.birth.date) == by]
        c = exact or c
    return c[0] if len(c) == 1 else None


def build_review(tree, frag, applied=None, subject="", reviewed=False):
    """(rows, matches) — matches = {fragment id: tree id} for people already in the tree.
    applied: what read_applied() gives for this round; subject: the tree id the research folder is for;
    reviewed: the round was reviewed before (rows it brought in are then marked, and nothing is pre-ticked)."""
    matches = {}
    lost = []                                  # tied to a tree id that is gone or is now someone else
    for sid, sp in frag.people.items():
        ref = _subject_ref(sp)
        if not ref:
            continue
        if ref in tree.people and ref not in matches.values() and _same_person(sp, tree.people[ref]):
            matches[sid] = ref
        else:
            lost.append(sid)
    if subject in tree.people and subject not in matches.values():
        # the research folder's own person, merged into another since (new id)
        fit = [sid for sid in lost if _same_person(frag.people[sid], tree.people[subject])]
        if len(fit) == 1:
            matches[fit[0]] = subject
            lost.remove(fit[0])
    for sid in lost:                           # e.g. merged into a duplicate: find them by name and year
        c = _find_person(tree, frag.people[sid], matches)
        if c is not None:
            matches[sid] = c.id
    made = {}                                  # people this round added to the tree
    if applied:
        for sid, pid in applied["people"].items():
            if sid in frag.people and sid not in matches and pid in tree.people and pid not in matches.values() \
                    and _same_person(frag.people[sid], tree.people[pid]):
                matches[sid] = made[sid] = pid
    elif reviewed:                              # reviewed before FamilyShrub kept a record: look for them
        for sid, sp in frag.people.items():
            if sid not in matches and not _subject_ref(sp):
                c = _find_person(tree, sp, matches, lambda p: _research_cited(tree, p))
                if c is not None:
                    matches[sid] = made[sid] = c.id
    rows = []
    for sid, sp in frag.people.items():
        dp = tree.people.get(matches.get(sid, ""))
        if dp is None:
            r = Row("person", sid, "New person", "", sp.display() + (f" ({sp.years()})" if sp.years() else ""),
                    _cites([n for n in sp.extra if n.tag == "SOUR"]), "new")
            rows.append(r)
        # names
        for k, n in enumerate(sp.names):
            if not (n.given or n.surname):
                continue
            if dp is not None and any(n.full().lower() == m.full().lower() for m in dp.names):
                if _name_cites(sp, k):
                    rows.append(Row("name", sid, "Name", n.full(), n.full(), _name_cites(sp, k), "agrees", idx=k))
                continue
            if dp is None and k == 0:
                continue                                  # shown in the New person row
            rows.append(Row("name", sid, f"Name ({n.type})", "", n.full(), _name_cites(sp, k),
                            "adds" if dp is not None else "new", idx=k))
        if sp.sex in ("M", "F") and (dp is None or dp.sex == "U"):
            rows.append(Row("sex", sid, "Sex at birth", "", {"M": "Male", "F": "Female"}[sp.sex], [],
                            "adds" if dp is not None else "new"))
        for ev, tag in (("birth", "BIRT"), ("death", "DEAT")):
            e = getattr(sp, ev)
            cites = _ev_cites(sp, tag)
            mine = getattr(dp, ev) if dp is not None else Event()
            if e.date:
                rows.append(Row(f"{ev}-date", sid, f"{ev.capitalize()} date", mine.date, e.date, cites,
                                _date_status(mine.date, e.date) if dp is not None else "new"))
            if e.place:
                rows.append(Row(f"{ev}-place", sid, f"{ev.capitalize()} place", mine.place, e.place, cites,
                                _place_status(mine.place, e.place) if dp is not None else "new"))
            if ev == "death" and sp.deceased and e.empty() and (dp is None or not dp.is_dead()):
                rows.append(Row("death-flag", sid, "Died", "", "yes (no date)", cites,
                                "adds" if dp is not None else "new"))
        for n in sp.extra:
            if n.tag in SKIP_TAGS or n.tag.startswith("_") and n.tag not in EVENT_LABEL:
                continue
            twin = next((x for x in dp.extra if _same_fact(x, n)), None) if dp is not None else None
            label = EVENT_LABEL.get(n.tag, n.tag)
            if n.tag in ("EVEN", "FACT") and n.val("TYPE"):
                label = n.val("TYPE")
            rows.append(Row("event", sid, label, _node_text(twin) if twin is not None else "", _node_text(n),
                            _cites(n.children), ("agrees" if twin is not None else "adds") if dp is not None else "new",
                            node=n))
        if sp.note.strip():
            rows.append(Row("note", sid, "Claude's note", "", sp.note.strip(), [], "adds"))
    # relationships
    for fid, f in frag.families.items():
        fam_cites = _cites(f.extra)
        a, b = matches.get(f.partner1, f.partner1), matches.get(f.partner2, f.partner2)
        known = tree.family_of(a, b) if (a in tree.people and (not b or b in tree.people)) else None
        if len(f.partners()) == 2:
            pa, pb = (frag.people[x].display() for x in (f.partner1, f.partner2))
            if known is None:
                rows.append(Row("partner", fid, "Partners", "", f"{pa} and {pb}", fam_cites,
                                "adds" if a in tree.people and b in tree.people else "new"))
            if f.married:
                mc = [c for n in f.extra if n.tag == "_EVX" and n.value == "MARR" for c in _cites(n.children)]
                mine = known.marriage if known is not None else Event()
                if f.marriage.date:
                    rows.append(Row("marr-date", fid, "Marriage date", mine.date, f.marriage.date, mc,
                                    _date_status(mine.date, f.marriage.date) if known is not None else "new"))
                if f.marriage.place:
                    rows.append(Row("marr-place", fid, "Marriage place", mine.place, f.marriage.place, mc,
                                    _place_status(mine.place, f.marriage.place) if known is not None else "new"))
                if f.marriage.empty() and (known is None or not known.married):
                    rows.append(Row("marr-flag", fid, "Married", "", "yes", mc, "adds"))
        for l in f.children:
            c = matches.get(l.child, l.child)
            pars = [matches.get(x, x) for x in f.partners()]
            have = known is not None and known.link(c) is not None
            if have:
                continue
            already = c in tree.people and all(x in tree.people for x in pars) and pars and all(
                any(p == x for p, *_ in tree.parents(c)) for x in pars)
            if already:
                continue
            rels = {l.rel1, l.rel2} - {"birth"}
            word = " (" + "/".join(sorted(rels)) + ")" if rels else ""
            ptxt = " and ".join(frag.people[x].display() for x in f.partners()) or "unknown parents"
            rows.append(Row("child", fid, "Child" + word, "",
                            f"{frag.people[l.child].display()} — child of {ptxt}",
                            fam_cites + _child_cites(frag, fid, l.child), "adds", child=l.child))
    # sources, default ticks, dependencies
    for r in rows:
        r.sources = [_source_info(frag, c) for c in r.cites]
        people = []
        if r.kind in ("partner", "child", "marr-date", "marr-place", "marr-flag"):
            f = frag.families[r.sid]
            people = f.partners() + ([r.data["child"]] if r.kind == "child" else [])
        else:
            people = [r.sid]
        new = [x for x in people if x not in matches]
        r.depends = new[0] if r.kind != "person" and new else ""
        r.data["needs"] = new if r.kind != "person" else []
    for r in rows:
        if r.kind == "person":
            own = [x for x in rows if r.sid in x.data.get("needs", ())]
            r.checked = r.strong() or any(x.strong() for x in own)
        elif r.kind == "note":
            r.checked = False
        elif r.status == "differs":
            r.checked = False
        else:
            r.checked = r.strong() or (r.kind == "sex" and r.status in ("adds", "new"))
    if applied or reviewed:
        done = set(applied["rows"]) if applied else set()
        for r in rows:
            r.brought = r.key() in done or (r.status == "agrees" and (r.sid in made or not applied))
            r.checked = False                   # reviewed: the owner ticks anything more by hand
    return rows, matches


def _child_cites(frag, fid, child):
    return list(getattr(frag, "chil_cites", {}).get((fid, child), []))


# ---- bringing ticked findings in ---------------------------------------------------------
def _ensure_source(tree, frag, xref, smap):
    """copy fragment SOUR record xref into the tree once (reusing an identical one)"""
    if xref in smap:
        return smap[xref]
    rec = next((r for r in frag.records_extra if r.xref == xref and r.tag == "SOUR"), None)
    if rec is None:
        smap[xref] = ""
        return ""
    key = (rec.val("TITL").strip().lower(), (rec.val("WWW") or rec.val("_URL")).strip().lower())
    for r in tree.records_extra:
        if r.tag == "SOUR" and key[0] and (r.val("TITL").strip().lower(),
                                           (r.val("WWW") or r.val("_URL")).strip().lower()) == key:
            smap[xref] = r.xref
            return r.xref
    taken = {r.xref for r in tree.records_extra} | set(tree.people) | set(tree.families)
    new = tree._new_id("S", taken)
    nr = copy.deepcopy(rec)
    nr.xref = new
    tree.records_extra.append(nr)
    smap[xref] = new
    return new


def _copy_cites(tree, frag, cites, smap, research_sref):
    out = []
    for c in cites:
        n = copy.deepcopy(c)
        m = re.fullmatch(r"@([^@]+)@", n.value.strip())
        if m:
            new = _ensure_source(tree, frag, m.group(1), smap)
            if not new:
                continue
            n.value = f"@{new}@"
        out.append(n)
    if research_sref:
        out.append(Node("SOUR", f"@{research_sref}@"))
    return out


def _add_ev_cites(obj, tag, nodes):
    if not nodes:
        return
    for n in obj.extra:
        if n.tag == "_EVX" and n.value == tag:
            have = {(c.value, c.val("PAGE")) for c in n.children if c.tag == "SOUR"}
            n.children += [c for c in nodes if (c.value, c.val("PAGE")) not in have]
            return
    obj.extra.append(Node("_EVX", tag, children=list(nodes)))


def _note(obj, line):
    if line not in obj.note:
        obj.note = (obj.note + "\n" + line).strip()


def apply(tree, frag, rows, matches, research_title=""):
    """Bring the ticked rows into tree (never ones already brought in).
    Returns {added, facts, links, rows: keys brought in, people: {fragment id: new tree id}}."""
    from shrub_model import Family
    smap = {}
    rsref = ""
    if research_title:
        taken = {r.xref for r in tree.records_extra} | set(tree.people) | set(tree.families)
        rsref = tree._new_id("S", taken)
        tree.records_extra.append(Node("SOUR", xref=rsref, children=[
            Node("TITL", research_title),
            Node("NOTE", "Found by Claude (web search, in FamilyShrub's Research with Claude) and accepted "
                         "by the tree's owner. Each fact also cites the page Claude found it on.")]))
    pmap = dict(matches)
    stats = {"added": 0, "facts": 0, "links": 0, "rows": [], "people": {}}
    on = [r for r in rows if r.checked and not r.brought]
    for r in on:                                           # new people first
        if r.kind != "person":
            continue
        sp = frag.people[r.sid]
        np_ = tree.add_person()
        np_.names = [copy.deepcopy(sp.names[0])] if sp.names else [Name()]
        np_.names[0].type = "birth"
        np_.extra += _copy_cites(tree, frag, r.cites, smap, rsref)
        pmap[r.sid] = np_.id
        stats["added"] += 1
        stats["rows"].append(r.key())
        stats["people"][r.sid] = np_.id
    for r in on:
        if r.kind == "person" or any(x not in pmap for x in r.data.get("needs", ())):
            continue
        stats["rows"].append(r.key())
        cites = _copy_cites(tree, frag, r.cites, smap, rsref)
        if r.kind in ("partner", "child", "marr-date", "marr-place", "marr-flag"):
            f = frag.families[r.sid]
            a, b = pmap.get(f.partner1, ""), pmap.get(f.partner2, "")
            fam = tree.family_of(a, b) if a or b else None
            if fam is None and r.kind == "child" and len([x for x in (a, b) if x]) == 1:
                fam = tree.family_of(a or b, "")
            if fam is None:
                fam = tree.add_family(a, b)
            if r.kind == "partner":
                fam.extra += [c for c in cites if not any(c.value == x.value and c.tag == x.tag for x in fam.extra)]
                stats["links"] += 1
            elif r.kind == "child":
                l = f.link(r.data["child"])
                cid = pmap[r.data["child"]]
                rel1, rel2 = (l.rel1, l.rel2) if l else ("birth", "birth")
                if fam.partner1 != a:                       # partners stored the other way round
                    rel1, rel2 = rel2, rel1
                tree.add_child_link(fam, cid, rel1, rel2)
                if cites:
                    cnote = Node("NOTE", f"Child: {tree.people[cid].display()}")
                    for c in cites:
                        if c.value != f"@{rsref}@":
                            c.children.append(copy.deepcopy(cnote))
                    fam.extra += cites
                stats["links"] += 1
            else:
                fam.married = True
                if r.kind == "marr-date":
                    if r.mine and r.status == "differs":
                        _note(fam, f"Marriage date previously recorded as {r.mine}.")
                    fam.marriage.date = r.theirs
                elif r.kind == "marr-place":
                    if r.mine and r.status == "differs":
                        _note(fam, f"Marriage place previously recorded as {r.mine}.")
                    fam.marriage.place = r.theirs
                _add_ev_cites(fam, "MARR", cites)
                stats["facts"] += 1
            continue
        p = tree.people[pmap[r.sid]]
        sp = frag.people[r.sid]
        if r.kind == "name":
            n = copy.deepcopy(sp.names[r.data["idx"]])
            same = next((m for m in p.names if m.full().lower() == n.full().lower()), None)
            if same is None:
                if n.type in ("birth", "current") and any(m.type == n.type for m in p.names):
                    n.type = "aka"
                p.names.append(n)
                idx = len(p.names) - 1
            else:
                idx = p.names.index(same)
            if cites:
                ex = next((x for x in p.extra if x.tag == "_NAMEX" and x.value == str(idx)), None)
                if ex is None:
                    p.extra.append(Node("_NAMEX", str(idx), children=cites))
                else:
                    ex.children += cites
        elif r.kind == "sex":
            p.sex = sp.sex
        elif r.kind in ("birth-date", "birth-place", "death-date", "death-place"):
            ev, what = r.kind.split("-")
            e = getattr(p, ev)
            if r.mine and r.status == "differs":
                _note(p, f"{ev.capitalize()} {what} previously recorded as {r.mine}.")
            if r.status != "agrees":
                setattr(e, what, r.theirs)
            if ev == "death":
                p.deceased = True
            _add_ev_cites(p, "BIRT" if ev == "birth" else "DEAT", cites)
        elif r.kind == "death-flag":
            p.deceased = True
            _add_ev_cites(p, "DEAT", cites)
        elif r.kind == "event":
            n = r.data["node"]
            twin = next((x for x in p.extra if _same_fact(x, n)), None)
            if twin is None:
                nn = copy.deepcopy(n)
                nn.children = [c for c in nn.children if c.tag != "SOUR"] + cites
                p.extra.append(nn)
            else:
                twin.children += cites
        elif r.kind == "note":
            day = datetime.date.today().isoformat()
            _note(p, f"Claude's research ({day}): {r.theirs}")
            if rsref and not any(x.tag == "SOUR" and x.value == f"@{rsref}@" for x in p.extra):
                p.extra.append(Node("SOUR", f"@{rsref}@"))
        stats["facts"] += 1
    return stats


def _patch_chil_cites(frag, text):
    """FamilyShrub's reader drops sub-records of CHIL; keep their citations for review"""
    frag.chil_cites = {}
    for r in gedcom.parse_nodes(text):
        if r.tag != "FAM":
            continue
        for c in r.children:
            if c.tag == "CHIL":
                cs = _cites(c.children)
                if cs:
                    frag.chil_cites[(r.xref, c.value.strip().strip("@"))] = cs


def load(d):
    """(frag, report, rows, matches) for a research folder"""
    text = gedcom.read_text(str(result_path(d)))
    frag = gedcom.loads(text)
    if not frag.people:
        raise ValueError("Claude's person.ged has no people in it (yet).")
    _patch_chil_cites(frag, text)
    rp = report_path(d)
    return frag, (rp.read_text(encoding="utf-8") if rp.is_file() else "")
