"""Headless checks for FamilyShrub:  familyshrub --check  [--online]"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shrub_gedcom as g      # noqa: E402
from html import escape as html_escape   # noqa: E402
import shrub_kin as k         # noqa: E402
import shrub_wikitree as w    # noqa: E402
from shrub_model import Tree, to_gedcom_date   # noqa: E402

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print(f"FAIL {name}" + (f": {detail}" if detail else ""))


def sample():
    """An invented family: Alex has a birth father and an adoptive father."""
    t = Tree()
    P = lambda gv, s, x: t.add_person(gv, s, x).id
    ids = dict(me=P("Alex", "Doe", "M"), mom=P("Mary", "Roe", "F"), bob=P("Bob", "Doe", "M"),
               carl=P("Carl", "Poe", "M"), bgf=P("Bert", "Doe", "M"), cgf=P("Cyril", "Poe", "M"),
               ben=P("Ben", "Doe", "M"), bea=P("Bea", "Doe", "F"), dana=P("Dana", "Poe", "F"),
               eve=P("Eve", "Ash", "F"), finn=P("Finn", "Poe", "M"), gil=P("Gil", "Doe", "M"),
               hana=P("Hana", "Ito", "F"), stan=P("Stan", "Lee", "M"), sid=P("Sid", "Lee", "M"),
               tess=P("Tess", "Doe", "F"))
    i = ids
    t.add_parent(i["me"], i["bob"], "birth", i["mom"], "birth")
    _f, l = t.add_parent(i["me"], i["carl"], "adopted", i["mom"], "birth")
    l.date = "12 MAR 1992"
    t.add_parent(i["bob"], i["bgf"], "birth")
    t.add_parent(i["carl"], i["cgf"], "birth")
    t.add_parent(i["ben"], i["bgf"], "birth")
    t.add_parent(i["bea"], i["ben"], "birth")
    t.add_parent(i["dana"], i["carl"], "birth", i["eve"], "birth")
    t.add_parent(i["finn"], i["carl"], "birth", i["mom"], "birth")
    t.add_parent(i["gil"], i["bob"], "birth", i["hana"], "birth")
    t.add_family(i["stan"], i["mom"]).married = True
    t.add_parent(i["sid"], i["stan"], "birth")
    t.add_parent(i["tess"], i["me"], "foster")
    t.home = i["me"]
    return t, ids


def platforms():
    """Research with Claude on Linux, Windows and macOS: FamilyShrub and its launcher must
    agree on where the launcher keeps its sign-in and where it is installed, and Claude's
    window must open the right way on each."""
    import importlib.machinery
    import importlib.util
    import shutil
    import subprocess
    from pathlib import Path
    import shrub_research as rs
    tmp = Path(tempfile.mkdtemp(prefix="familyshrub-platforms-"))
    lpath = rs.HERE / rs.LAUNCHER / rs.LAUNCHER
    loader = importlib.machinery.SourceFileLoader("fs_launcher_under_test", str(lpath))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    L = importlib.util.module_from_spec(spec)
    loader.exec_module(L)
    saved = (rs.WINDOWS, rs.MACOS, L.WINDOWS, L.MACOS, rs.launcher, subprocess.Popen)
    env = dict(os.environ)
    os.environ.update(APPDATA=str(tmp / "Roaming"), LOCALAPPDATA=str(tmp / "Local"))
    started = []

    class FakePopen:
        def __init__(self, argv, **kw):
            started.append((list(argv), kw))
    try:
        for name, win, mac in (("Linux", False, False), ("Windows", True, False), ("macOS", False, True)):
            rs.WINDOWS, rs.MACOS, L.WINDOWS, L.MACOS = win, mac, win, mac
            check(f"{name}: FamilyShrub and its launcher agree on the launcher's sign-in folder",
                  rs._launcher_data() == L._folders()[1], (rs._launcher_data(), L._folders()))
            check(f"{name}: FamilyShrub looks for the launcher where it is installed",
                  rs.bin_dir() == L.bin_dir(), (rs.bin_dir(), L.bin_dir()))
        rs.launcher = lambda: "/x/claude-familyshrub-docker"
        rs.WINDOWS, rs.MACOS = False, True
        check("macOS: the launcher runs with this Python (a Finder app may find no python3)",
              rs.launcher_argv() == [sys.executable, "/x/claude-familyshrub-docker"], rs.launcher_argv())
        rs.WINDOWS, rs.MACOS = False, False
        check("Linux: the launcher runs by itself", rs.launcher_argv() == ["/x/claude-familyshrub-docker"])
        # Claude's window, per OS (nothing is started: Popen is a stand-in)
        subprocess.Popen = FakePopen
        d = tmp / "research" / "I1-a person"
        (d / "out").mkdir(parents=True)
        for name, win, mac in (("Linux", False, False), ("Windows", True, False), ("macOS", False, True)):
            rs.WINDOWS, rs.MACOS = win, mac
            started.clear()
            rs.launch(d, ["www.wikitree.com"])
            argv, kw = started[0]
            if name == "Linux":
                ok = argv[:2] == ["/x/claude-familyshrub-docker", "--gui"] and "--allow-host" in argv
            elif name == "Windows":
                ok = argv[0] == sys.executable and "--gui" not in argv and "creationflags" in kw
            else:
                ok = (argv[0] == "osascript" and "--gui" not in argv[-1] and "'" + str(d.resolve()) + "'" in argv[-1]
                      and "busy of t" in argv[2])
            check(f"{name}: the research opens Claude's window the {name} way", ok, (argv, kw))
        rs.launcher = saved[4]
        subprocess.Popen = saved[5]
        L.WINDOWS, L.MACOS = False, True
        for bad in ("/Users", "/Volumes/Backup", str(Path.home()), "/"):
            check(f"macOS: {bad} refused as a launch folder", L.refused_workspace(Path(bad)) is not None)
        check("macOS: a research folder is accepted", L.refused_workspace(d) is None, L.refused_workspace(d))
    finally:
        rs.WINDOWS, rs.MACOS, L.WINDOWS, L.MACOS, rs.launcher, subprocess.Popen = saved
        os.environ.clear()
        os.environ.update(env)
    # --install, into a throwaway home; a Windows checkout's CRLF must not reach the containers
    src = tmp / "launcher-src"
    shutil.copytree(rs.HERE / rs.LAUNCHER, src)
    (src / "proxy" / "squid.conf").write_bytes((src / "proxy" / "squid.conf").read_bytes().replace(b"\n", b"\r\n"))
    home = tmp / "home"
    home.mkdir()
    r = subprocess.run([sys.executable, str(src / rs.LAUNCHER), "--install"], capture_output=True, text=True,
                       env=dict(os.environ, HOME=str(home), USERPROFILE=str(home)), timeout=60)
    conf = home / ".config" / rs.LAUNCHER
    check("--install installs the launcher and its build files", r.returncode == 0
          and (home / ".local" / "bin" / rs.LAUNCHER).is_file() and (conf / "Dockerfile").is_file()
          and (conf / "policy" / "managed-settings.json").is_file(), r.stdout + r.stderr)
    check("--install gives the containers Linux line endings",
          b"\r" not in (conf / "proxy" / "squid.conf").read_bytes())
    check("--install sets the research folder as the default launch folder",
          (conf / "default-workspace").read_text().strip() == str(home / "Documents" / "FamilyShrub" / "research"))
    shutil.rmtree(tmp, ignore_errors=True)


def main():
    online = "--online" in sys.argv
    # ---- dates
    for a, b in [("1798-08-11", "11 AUG 1798"), ("1853-11-00", "NOV 1853"), ("0000-00-00", ""),
                 ("about 1850", "ABT 1850"), ("between 1850 and 1855", "BET 1850 AND 1855"),
                 ("Aug 11, 1798", "11 AUG 1798"), ("spring 1850", "(spring 1850)"), ("BEF 1900", "BEF 1900")]:
        check(f"date {a!r}", to_gedcom_date(a) == b, to_gedcom_date(a))
    # ---- relationships
    t, i = sample()
    rel = lambda who: (k.relationship(t, i["me"], i[who]) or k.Kin("—")).term
    expect = {"mom": "mother", "bob": "birth father", "carl": "adoptive father", "bgf": "grandfather",
              "cgf": "adoptive grandfather", "ben": "uncle", "bea": "first cousin",
              "dana": "adoptive sister", "gil": "half-brother", "sid": "mother's husband's son",
              "eve": "adoptive father's partner", "hana": "birth father's partner",
              "tess": "foster daughter", "finn": "half-brother (and adoptive brother)"}
    for who, term in expect.items():
        check(f"kin {who}", rel(who) == term, rel(who))
    check("kin stan", rel("stan") == "mother's husband", rel("stan"))
    t.families[[f.id for f in t.families_as_partner(i["stan"]) if f.slot_of(i["mom"])][0]].divorced = True
    check("former husband", rel("stan") == "mother's former husband", rel("stan"))
    t.add_parent(i["me"], i["stan"], "step")
    check("explicit step link = step-father", rel("stan") == "step-father", rel("stan"))
    t.remove_parent_link(i["me"], i["stan"], [f for f, l in t.families_as_child(i["me"]) if f.slot_of(i["stan"])][0])
    check("step link removed again", rel("stan") == "mother's former husband", rel("stan"))
    side = lambda who: k.relationship(t, i["me"], i[who]).side
    check("side birth father's father", side("bgf") == i["bob"])
    check("side adoptive father's father", side("cgf") == i["carl"])
    check("side cousin", side("bea") == i["bob"])
    # two families for Alex, mother in both
    fams = t.families_as_child(i["me"])
    check("two parent families", len(fams) == 2, len(fams))
    check("mother in both", all(f.slot_of(i["mom"]) for f, _ in fams))
    # ---- GEDCOM round trip
    text = g.dumps(t)
    t2 = g.loads(text)
    check("round trip stable", g.dumps(t2).splitlines()[6:] == text.splitlines()[6:])
    t3 = g.loads(text)
    t3.people[i["mom"]].note = "see @I14@ and a@b.com"
    for _ in range(3):
        t3 = g.loads(g.dumps(t3))
    t4 = g.loads("0 HEAD\n0 @I1@ INDI\n1 NAME Jake /Case/\n1 FAMS @F1@\n0 @I2@ INDI\n1 NAME Ann /Case/\n1 FAMC @F1@\n"
                 "0 @F1@ FAM\n1 HUSB @I1@\n1 CHIL @I2@\n0 TRLR\n")
    frag = g.loads("0 HEAD\n0 @I9@ INDI\n1 NAME Jake /Case/\n1 FAMS @F9@\n0 @I8@ INDI\n1 NAME Nora /Case/\n"
                   "1 FAMS @F9@\n0 @F9@ FAM\n1 HUSB @I9@\n1 WIFE @I8@\n1 CHIL @I77@\n0 TRLR\n")
    g.merge_into(t4, frag, {"I9": "I1"})
    check("fragment wife joins the one-parent family of an earlier fragment's child",
          len(t4.families) == 1 and len(t4.families["F1"].partners()) == 2, [vars(f) for f in t4.families.values()])
    from shrub_model import _more_exact
    check("more exact dates", _more_exact("FEB 1892", "1892") and _more_exact("3 FEB 1892", "FEB 1892")
          and _more_exact("3 FEB 1892", "1892") and not _more_exact("3 MAR 1892", "FEB 1892")
          and not _more_exact("1892", "FEB 1892") and not _more_exact("FEB 1893", "1892"))
    # an unconfirmed father: words say so, but siblings through the confirmed mother stay plain
    t5 = Tree()
    P5 = lambda gv, s, x: t5.add_person(gv, s, x).id
    dr, ma, h1, h2, kid = P5("Ernst", "E", "M"), P5("Aug", "L", "F"), P5("Herm", "E", "M"), P5("Alv", "E", "M"), P5("Al", "E", "M")
    for c in (h1, h2):
        t5.add_parent(c, dr, "unknown", ma, "birth")
    t5.add_parent(kid, h1, "birth")
    check("unknown link worded as unconfirmed", k.relationship(t5, kid, dr).term == "unconfirmed grandfather"
          and k.relationship(t5, h1, dr).term == "unconfirmed father", k.relationship(t5, kid, dr).term)
    check("uncle through the confirmed parent stays plain", k.relationship(t5, kid, h2).term == "uncle",
          k.relationship(t5, kid, h2).term)
    # WikiTree check, with a fake API (no network)
    class FakeWT:
        def __init__(self, matches, profiles):
            self.matches, self.profiles, self.calls = matches, profiles, []

        def call(self, action, **kw):
            self.calls.append((action, kw))
            return {"matches": self.matches, "total": len(self.matches)}

        def profile(self, key, relatives=True, bio=False):
            return self.profiles[key]
    t6 = Tree()
    old = t6.add_person("Thomas", "Ashdown", "M")
    old.birth.date, old.death.date, old.birth.place = "1 NOV 1652", "1719", "Westbury, Litchfield, Connecticut, USA"
    dad = t6.add_person("John", "Ashdown", "M")
    nod = t6.add_person("Pierre", "Beaupré", "M")
    t6.add_parent(old.id, dad.id, "birth")
    t6.add_parent(dad.id, nod.id, "birth")
    dad.birth.date = "1624"
    good = {"Id": 1, "Name": "Ashdown-164", "FirstName": "Thomas", "LastNameAtBirth": "Ashdown", "Gender": "Male",
            "BirthDate": "1652-11-01", "DeathDate": "1719-09-20", "BirthLocation": "Westbury, Litchfield, Connecticut",
            "Father": 2, "Parents": {"2": {"Id": 2, "Name": "Ashdown-99", "FirstName": "John",
                                           "LastNameAtBirth": "Ashdown"}}}
    wrong = {"Id": 3, "Name": "Ashdown-9", "FirstName": "Thomas", "LastNameAtBirth": "Ashdown", "Gender": "Male",
             "BirthDate": "1700-00-00", "BirthLocation": "Maine"}
    fk = FakeWT([wrong, good, {"Id": 4}], {"Ashdown-164": good})
    r = w.check_person(fk, t6, old)
    check("wikitree check picks the fitting profile", (r.status, r.key) == ("Likely match", "Ashdown-164"), (r.status, r.key))
    check("wikitree check: same year, more exact date is listed", r.diffs == [("Death date", "1719", "20 SEP 1719")], r.diffs)
    check("wikitree check: parents agree, places with/without USA agree", r.parents == [], r.parents)
    check("wikitree check searches with a date window", fk.calls[0][1].get("dateSpread") == 2
          and fk.calls[0][1].get("BirthDate") == "1652", fk.calls[0])
    check("no dates but a child born long ago: not living", not w.maybe_living(t6, nod))
    check("wikitree check is read-only", old.wikitree_id == "" and old.death.date == "1719")
    fk2 = FakeWT([wrong], {})
    r2 = w.check_person(fk2, t6, old)
    check("wikitree check: misfit is not found", r2.status == "Not found", (r2.status, r2.score))
    young = dict(good, Name="Ashdown-7", DeathDate="1660-00-00")
    t6.add_parent(t6.add_person("Sam", "Ashdown", "M").id, old.id, "birth")
    [x for x in t6.people.values() if x.birth_name.given == "Sam"][0].birth.date = "1690"
    check("wikitree check rejects a profile who died before their child's birth",
          w.check_person(FakeWT([young], {}), t6, old).status == "Not found")
    check("spelling variants and fuller places count as the same",
          w._given_ok("Caroline", "Karoline") and not w._given_ok("John", "Mary")
          and w.same_place("Beaubassin, Acadia", "Notre-Dame, Beaubassin, Acadie, Colony of Nova Scotia")
          and not w.same_place("Washington, Ohio, USA", "Kittery, York, Maine"))
    check("sources: counted, other trees flagged, unsourced recognised",
          w.assess_sources("== Sources ==\n<references />\n* Kent parish registers\n* 1850 census") == ("cited", 2, False)
          and w.assess_sources("x<ref>Ancestry Public Member Trees</ref>\n== Sources ==\n<references />")[2]
          and w.assess_sources("{{Unsourced|Ashdown}} text")[0] == "unsourced"
          and not w.assess_sources("<ref>[http://freepages.rootsweb.com/~x/1686cens.htm 1686 census]</ref>")[2]
          and w.assess_sources("== Biography ==\nhi\n== Sources ==\n<references />")[0] == "none")
    check("more exact date only adds detail; a different value disagrees",
          not r.disagrees and w.CheckResult("x", "Likely match", "K-1", diffs=[("Birth date", "1643", "1650")]).disagrees
          and w.CheckResult("x", "Likely match", "K-1", diffs=[("Birth place", "", "England")]).adds_only
          and not w.CheckResult("x", "Likely match", "K-1", diffs=[("Birth date", "ABT 1600", "2 OCT 1598")]).disagrees
          and w.CheckResult("x", "Likely match", "K-1", diffs=[("Birth date", "ABT 1570", "1565")]).disagrees)
    check("comparison is worded neutrally", "you: 1719 · WikiTree: 20 SEP 1719" in r.comparison()
          and w.CheckResult("x", "Likely match", "K-1").comparison() == "Agrees")
    # bringing in a confirmed match: only empty fields, only this person, no relatives
    t7 = Tree()
    mine = t7.add_person("Thomas", "Ashdown", "M")
    mine.birth.date = "1652"
    prof7 = dict(good, Spouses={"9": {"Id": 9, "Name": "Lathrop-140", "FirstName": "Abigail", "LastNameAtBirth": "Lathrop"}},
                 IsLiving="0")
    before7 = len(t7.people)
    filled = w.accept_match(t7, mine, prof7)
    check("bring in: fills empty fields, keeps yours, links, adds nobody",
          mine.wikitree_id == "Ashdown-164" and mine.birth.date == "1652" and mine.death.date == "20 SEP 1719"
          and mine.birth.place.startswith("Westbury") and len(t7.people) == before7
          and ("Death date", "20 SEP 1719") in filled and not any(f[0] == "Birth date" for f in filled), filled)
    other7 = t7.add_person("Tom", "Ashdown", "M")
    try:
        w.accept_match(t7, other7, prof7)
        dup_ok = False
    except w.WikiTreeError:
        dup_ok = True
    check("bring in: one WikiTree profile cannot be linked to two people", dup_ok)
    # WikiTree's "current last name" never replaces the name at birth
    wife = {"Id": 11, "Name": "Pemberly-6", "FirstName": "Hannah", "LastNameAtBirth": "Pemberly",
            "LastNameCurrent": "Ashdown", "Gender": "Female", "BirthDate": "1699-02-07", "IsLiving": "0"}
    dit = {"Id": 12, "Name": "Thibodeau-7", "FirstName": "Charles", "LastNameAtBirth": "Thibodeau",
           "LastNameCurrent": "Thibodeau dit Lafleur", "Gender": "Male", "IsLiving": "0"}
    t8 = Tree()
    w.import_into(t8, [wife, dit])
    e8 = t8.by_wikitree("Pemberly-6")
    c8 = t8.by_wikitree("Thibodeau-7")
    check("WikiTree import: married name is an other name, birth name shown",
          e8.display() == "Hannah Pemberly" and [(n.surname, n.type) for n in e8.names] == [("Pemberly", "birth"), ("Ashdown", "married")]
          and c8.display() == "Charles Thibodeau" and c8.names[1].type == "aka", (e8.names, c8.names))
    e9 = t8.add_person("Abigail", "Lathrop", "F")
    w.apply_field(e9, "Later surname", "Ashdown")
    check("WikiTree compare: copying a later surname adds a married name, not a current one",
          e9.display() == "Abigail Lathrop" and e9.names[-1].type == "married")
    check("WikiTree compare: a married name you have is not a difference",
          not [d for d in w.diff(e8, wife) if d[0] == "Later surname"])
    # adding WikiTree parents: one generation, joins the existing family, no further relatives
    t9 = Tree()
    kid9 = t9.add_person("William", "Hartwell", "M")
    kid9.wikitree_id = "Hartwell-1"
    dad9 = t9.add_person("Ambrose", "Hartwell", "M")
    dad9.wikitree_id = "Hartwell-2"
    t9.add_parent(kid9.id, dad9.id, "birth")
    kprof = {"Id": 1, "Name": "Hartwell-1", "FirstName": "William", "LastNameAtBirth": "Hartwell", "Father": 2, "Mother": 3,
             "Parents": {"2": {"Id": 2, "Name": "Hartwell-2", "FirstName": "Ambrose", "LastNameAtBirth": "Hartwell"},
                         "3": {"Id": 3, "Name": "Unknown-3", "FirstName": "Elizabeth", "LastNameAtBirth": "Unknown"}}}
    mom9 = {"Id": 3, "Name": "Unknown-3", "FirstName": "Elizabeth", "LastNameAtBirth": "Unknown",
            "LastNameCurrent": "Hartwell", "Gender": "Female", "BirthDate": "1760-00-00", "IsLiving": "0",
            "Father": 8, "Parents": {"8": {"Id": 8, "Name": "X-8", "FirstName": "Grandpa", "LastNameAtBirth": "X"}}}
    mp9 = w.missing_parents(t9, kid9, kprof)
    check("missing parents: father is yours, mother is new", [(a, (l.id if l else None)) for a, _x, l in mp9]
          == [("Father", dad9.id), ("Mother", None)], mp9)
    w.add_parents(t9, kid9, kprof, [mom9])
    pars9 = {t9.people[x].display(): r for x, r, *_ in t9.parents(kid9.id)}
    fams9 = [f for f in t9.families.values() if f.link(kid9.id)]
    check("add parents: mother joins the father's family, surname 'Unknown' dropped, nobody else added",
          pars9 == {"Ambrose Hartwell": "birth", "Elizabeth": "birth"} and len(fams9) == 1 and len(t9.people) == 3
          and t9.by_wikitree("Unknown-3").names[-1].type == "married", (pars9, len(fams9), len(t9.people)))
    living = t6.add_person("Kim", "Ashdown", "F")
    living.birth.date = "1990"
    check("wikitree check skips living people without calling WikiTree",
          w.check_person(fk2, t6, living).status == "Skipped" and len(fk2.calls) == 1)
    check("'@' in a note survives saves unchanged", t3.people[i["mom"]].note == "see @I14@ and a@b.com",
          t3.people[i["mom"]].note[:80])
    fam_ad = [f for f, l in t2.families_as_child(i["me"]) if f.slot_of(i["carl"])][0]
    l2 = fam_ad.link(i["me"])
    check("adoptive link survives", (l2.rel_for(fam_ad.slot_of(i["carl"])), l2.rel_for(fam_ad.slot_of(i["mom"])))
          == ("adopted", "birth"))
    check("adoption date survives", l2.date == "12 MAR 1992", l2.date)
    check("PEDI written", "2 PEDI adopted" in text)
    check("ADOP HUSB written", "3 ADOP HUSB" in text)
    check("_FREL written", "2 _FREL Adopted" in text and "2 _MREL Birth" in text)
    check("home kept", t2.home == i["me"])
    # ---- reading another program's GEDCOM (PEDI only, ADOP only, unknown tags kept)
    other = """0 HEAD
1 SOUR OTHERPROG
1 CHAR UTF-8
0 @P1@ INDI
1 NAME Jo /Kid/
1 SEX F
1 BIRT
2 DATE 1 JAN 1980
2 SOUR @S1@
1 FAMC @FA@
2 PEDI adopted
1 FAMC @FB@
1 _CUSTOM keep me
1 OCCU Baker
0 @P2@ INDI
1 NAME Ann /Kid/
1 SEX F
0 @P3@ INDI
1 NAME Ray /Kid/
1 SEX M
1 ADOP
2 FAMC @FB@
3 ADOP WIFE
0 @FA@ FAM
1 HUSB @P9@
1 WIFE @P2@
1 CHIL @P1@
0 @FB@ FAM
1 WIFE @P2@
1 CHIL @P1@
1 CHIL @P3@
0 @S1@ SOUR
1 TITL Birth register
0 TRLR
"""
    t3 = g.loads(other)
    fa, fb = t3.families["FA"], t3.families["FB"]
    check("PEDI applies to both partners", fa.link("P1").rel2 == "adopted")
    check("missing partner dropped", fa.partner1 == "")
    check("ADOP WIFE", fb.link("P3").rel2 == "adopted")
    check("plain FAMC = birth", fb.link("P1").rel2 == "birth")
    out = g.dumps(t3)
    check("unknown tags kept", "1 _CUSTOM keep me" in out and "1 OCCU Baker" in out)
    check("source record kept", "0 @S1@ SOUR" in out and "1 TITL Birth register" in out)
    check("event sub-tags kept", "2 SOUR @S1@" in out)
    # ---- names at birth / now, sex at birth vs gender
    from shrub_model import Name
    t4 = Tree()
    q = t4.add_person("Sam", "Doe", "F")
    q.set_names(Name("Sam", "Doe"), Name("Sam", "Poe"), [Name("Sam", "Smith", "married")])
    q.gender, q.pronouns = "Nonbinary", "they/them"
    r = t4.add_person("Ray", "Doe", "M")
    r.sex = "I"
    t4.add_parent(r.id, q.id, "adopted")
    txt4 = g.dumps(t4)
    check("current name written first", txt4.index("1 NAME Sam /Poe/") < txt4.index("1 NAME Sam /Doe/"))
    check("birth name typed", "1 NAME Sam /Doe/\n2 GIVN Sam\n2 SURN Doe\n2 TYPE birth" in txt4)
    check("gender + pronouns as FACT", "1 FACT Nonbinary\n2 TYPE Gender identity" in txt4
          and "1 FACT they/them\n2 TYPE Pronouns" in txt4)
    check("intersex as FACT, SEX U", "1 SEX U\n1 FACT Intersex\n2 TYPE Sex at birth" in txt4)
    t5 = g.loads(txt4)
    q5 = t5.people[q.id]
    check("names round trip", (q5.birth_name.surname, q5.current_name.surname, q5.display(), q5.born_as())
          == ("Doe", "Poe", "Sam Poe", "born Doe"), (q5.birth_name.surname, q5.current_name.surname, q5.born_as()))
    check("other name kept", [n.type for n in q5.names] == ["current", "birth", "married"]
          or sorted(n.type for n in q5.names) == ["birth", "current", "married"])
    check("sex/gender round trip", (q5.sex, q5.gender, q5.pronouns, t5.people[r.id].sex) == ("F", "Nonbinary", "they/them", "I"))
    check("neutral kin words", (k.relationship(t5, r.id, q.id) or k.Kin("—")).term == "adoptive parent",
          (k.relationship(t5, r.id, q.id) or k.Kin("—")).term)
    check("neutral child word", (k.relationship(t5, q.id, r.id) or k.Kin("—")).term == "adoptive child")
    other_prog = "0 @A@ INDI\n1 NAME Jo /Wed/\n1 NAME Jo /Born/\n2 TYPE maiden\n1 SEX F\n0 TRLR\n"
    pj = g.loads(other_prog).people["A"]
    check("untyped first + maiden = current + birth", (pj.current_name.surname, pj.birth_name.surname) == ("Wed", "Born"))
    pk = g.loads("0 @A@ INDI\n1 NAME Jo /Only/\n0 TRLR\n").people["A"]
    check("single untyped name = birth name", pk.birth_name.type == "birth" and pk.current_name is pk.birth_name)
    tt, ii = sample()
    tt.people[ii["ben"]].gender = "Nonbinary"
    check("pibling", k.relationship(tt, ii["me"], ii["ben"]).term == "pibling", k.relationship(tt, ii["me"], ii["ben"]).term)
    tt.people[ii["ben"]].gender = "Woman"
    check("gender wins over sex at birth", k.relationship(tt, ii["me"], ii["ben"]).term == "aunt")
    # ---- adding another file (incl. GEDCOM text inside a .docx)
    import zipfile, io
    with tempfile.TemporaryDirectory() as d:
        other_ged = ("0 HEAD\n0 @X1@ INDI\n1 NAME Alex /Doe/\n1 SEX M\n1 FAMC @Y1@\n"
                     "0 @X2@ INDI\n1 NAME Oma /Doe/\n1 SEX F\n1 SOUR @S9@\n1 FAMS @Y1@\n"
                     "0 @Y1@ FAM\n1 WIFE @X2@\n1 CHIL @X1@\n0 @S9@ SOUR\n1 TITL Letters\n0 TRLR\n")
        body = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{html_escape(l)}</w:t></w:r></w:p>"
                       for l in other_ged.splitlines())
        doc = ('<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
               f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
        dp = os.path.join(d, "x.docx")
        with zipfile.ZipFile(dp, "w") as z:
            z.writestr("word/document.xml", doc)
        src = g.load(dp)
        check("GEDCOM text read from .docx", len(src.people) == 2 and "Y1" in src.families)
        tm, im = sample()
        sug = g.suggest_matches(tm, src)
        check("match suggested", sug.get("X1") == [im["me"]], sug)
        cm = g.confident_matches(tm, src)
        check("confident match", cm.get("X1") == im["me"], cm)
        added, matched = g.merge_into(tm, src, {"X1": im["me"]}, "x.docx")
        check("merge counts", (added, matched) == (1, 1))
        oma = [p for p in tm.people.values() if p.display() == "Oma Doe"][0]
        check("merged person linked", any(par == oma.id for par, *_ in tm.parents(im["me"])))
        out_m = g.dumps(tm)
        check("source records renumbered + cited", "1 TITL Letters" in out_m and "1 TITL x.docx" in out_m
              and "@S9@" not in out_m)
        check("merged tree reloads", len(g.loads(out_m).people) == len(tm.people))
    # ---- one-sided FAMC, _MARNM, filling an empty partner slot on merge
    one = g.loads("0 @A@ INDI\n1 NAME Kid /X/\n1 FAMC @F@\n0 @M@ INDI\n1 NAME Mo /Y/\n2 _MARNM Z\n1 SEX F\n"
                  "0 @F@ FAM\n1 WIFE @M@\n0 TRLR\n")
    check("FAMC without CHIL still links", one.families["F"].link("A") is not None)
    check("_MARNM -> married name", [(n.surname, n.type) for n in one.people["M"].names] == [("Y", "birth"), ("Z", "married")])
    d1 = Tree()
    kid = d1.add_person("Kid", "X", "M")
    dad = d1.add_person("Dad", "X", "M")
    d1.add_parent(kid.id, dad.id, "birth")
    s1 = g.loads("0 @K@ INDI\n1 NAME Kid /X/\n1 SEX M\n0 @D@ INDI\n1 NAME Dad /X/\n1 SEX M\n"
                 "0 @M@ INDI\n1 NAME Mom /Y/\n1 SEX F\n0 @F@ FAM\n1 HUSB @D@\n1 WIFE @M@\n1 CHIL @K@\n0 TRLR\n")
    g.merge_into(d1, s1, {"K": kid.id, "D": dad.id})
    fams1 = d1.families_as_child(kid.id)
    check("merge fills the empty partner slot", len(fams1) == 1 and len(fams1[0][0].partners()) == 2,
          [(f.id, f.partners()) for f, _ in fams1])
    # ---- merging fills out names and dates
    d2 = Tree()
    e1 = d2.add_person("Oswin E.", "Vandermeer", "M")
    e1.death.date = "2019"
    s2 = g.loads("0 @E@ INDI\n1 NAME Oswin Eugene /Vandermeer/\n2 NICK Oz\n1 SEX M\n1 DEAT\n2 DATE 11 FEB 2019\n"
                 "0 @Z@ INDI\n1 NAME Zed /Vandermeer/\n1 FAMS @F2@\n0 @F2@ FAM\n1 HUSB @Z@\n"
                 "0 @F1@ FAM\n1 HUSB @E@\n1 CHIL @Z@\n2 PEDI adopted\n0 TRLR\n")
    check("CHIL.PEDI read", s2.families["F1"].link("Z").rel1 == "adopted")
    g.merge_into(d2, s2, {"E": e1.id})
    check("fuller given name kept", [n.full() for n in e1.names] == ["Oswin Eugene Vandermeer"] and e1.name.nickname == "Oz",
          [n.full() for n in e1.names])
    check("more exact date wins", e1.death.date == "11 FEB 2019")
    check("empty one-partner family skipped", len(d2.families) == 1, len(d2.families))
    # ---- matching: weak name-only matches are not pre-selected; Sr. is not Jr.; covered one-parent families
    d3 = Tree()
    unc = d3.add_person("Albert M.", "Brandauer", "M")
    gpa = d3.add_person("Merrit A.", "Brandauer", "M")
    gpa.death.date = "4 MAY 1981"
    gpa.names[0].suffix = ""
    kid3 = d3.add_person("Jo", "Brandauer", "F")
    d3.add_parent(kid3.id, gpa.id, "birth")
    s3 = g.loads("0 @G@ INDI\n1 NAME Albert Merrit /Brandauer/\n2 NSFX Jr.\n2 _ALIA Merrit A. Brandauer\n1 SEX M\n"
                 "1 DEAT\n2 DATE 4 MAY 1981\n0 @S@ INDI\n1 NAME Albert Merrit /Brandauer/\n2 NSFX Sr.\n1 SEX M\n"
                 "1 BIRT\n2 DATE 1879\n0 @U@ INDI\n1 NAME Albert M. /Brandauer/\n1 SEX M\n"
                 "0 @J@ INDI\n1 NAME Jo /Brandauer/\n1 SEX F\n0 @F1@ FAM\n1 HUSB @G@\n1 CHIL @J@\n0 TRLR\n")
    cm3 = g.confident_matches(d3, s3)
    check("alias + same death date -> grandfather", cm3.get("G") == gpa.id, cm3)
    check("Sr. born 1879 not pre-matched to uncle", "S" not in cm3, cm3)
    check("same full name -> uncle", cm3.get("U") == unc.id, cm3)
    nf = len(d3.families)
    g.merge_into(d3, s3, {"G": gpa.id, "U": unc.id, "J": kid3.id})
    check("covered one-parent family not duplicated", len(d3.families) == nf, len(d3.families))
    # ---- quoted nicknames, given-name prefixes, the same fact from two files
    q1 = g.loads('0 @J@ INDI\n1 NAME Peter Joseph "Pete" /Vandermeer/\n1 SEX M\n0 TRLR\n').people["J"]
    check("quoted nickname", (q1.name.given, q1.name.nickname) == ("Peter Joseph", "Pete"), (q1.name.given, q1.name.nickname))
    d4 = Tree()
    er = d4.add_person("Oswin Eugene", "Vandermeer", "M")
    lu = d4.add_person("Doris", "Kessler", "F")
    lu.birth.date = "3 JUN 1915"
    from shrub_gedcom import Node
    lu.extra.append(Node("BURI", "", children=[Node("PLAC", "Saint Agnes's Catholic Church, Millbrook, Fairfield, Ohio, USA")]))
    s4 = g.loads("0 @E@ INDI\n1 NAME Oswin /Vandermeer/\n1 SEX M\n0 @L@ INDI\n1 NAME Doris /Kessler/\n1 SEX F\n"
                 "1 BIRT\n2 DATE 3 JUN 1915\n1 BURI\n2 DATE 9 NOV 2004\n2 PLAC Saint Agnes's Cemetery, Millbrook\n"
                 "1 OCCU Teacher\n0 TRLR\n")
    cm4 = g.confident_matches(d4, s4)
    check("Oswin -> Oswin Eugene", cm4.get("E") == er.id, cm4)
    g.merge_into(d4, s4, cm4)
    buris = [x for x in lu.extra if x.tag == "BURI"]
    check("one burial, other place noted", len(buris) == 1 and any("Cemetery" in x.value for x in buris[0].children
          if x.tag == "NOTE") and buris[0].first("DATE"), [(x.tag, x.value) for b in buris for x in b.children])
    s5 = g.loads("0 @L@ INDI\n1 NAME Doris /Kessler/\n1 SEX F\n1 BIRT\n2 DATE 3 JUN 1915\n"
                 "1 BURI\n2 DATE 9 NOV 2004\n2 PLAC Saint Agnes's Catholic Church, Millbrook, Fairfield County, Ohio, USA\n0 TRLR\n")
    g.merge_into(d4, s5, g.confident_matches(d4, s5))
    buris = [x for x in lu.extra if x.tag == "BURI"]
    check("same burial again: still one", len(buris) == 1, len(buris))
    # ---- family context separates father and son of the same name; fuller names; split aliases
    d5 = Tree()
    fe = d5.add_person("Gustav", "Lindqvist", "M")
    greta = d5.add_person("Greta", "Hollinger", "F")
    d5.add_family(fe.id, greta.id)
    s6 = g.loads("0 @H@ INDI\n1 NAME Gustav Henry /Lindqvist/\n1 SEX M\n0 @E@ INDI\n1 NAME Gustav Ernst /Lindqvist/\n1 SEX M\n"
                 "0 @I@ INDI\n1 NAME Greta Louise /Hollinger/\n2 _ALIA Greta L. Hollinger / Greta Holinger\n1 SEX F\n"
                 "0 @F@ FAM\n1 HUSB @H@\n1 WIFE @I@\n1 CHIL @E@\n0 TRLR\n")
    check("split alias names", sorted(n.full() for n in s6.people["I"].names) ==
          ["Greta Holinger", "Greta L. Hollinger", "Greta Louise Hollinger"], [n.full() for n in s6.people["I"].names])
    cm6 = g.confident_matches(d5, s6)
    check("father matched by his wife, son left new", cm6 == {"H": fe.id, "I": greta.id}, cm6)
    g.merge_into(d5, s6, cm6)
    check("fuller given name replaces", fe.name.full() == "Gustav Henry Lindqvist" and len(fe.names) == 1,
          [n.full() for n in fe.names])
    # ---- an "about" year matches an exact date a year or two off, and gives way to it
    d6 = Tree()
    jl = d6.add_person("Silas Reed", "Hartwell", "M")
    jl.birth.date = "ABT 1812"
    s7 = g.loads("0 @J@ INDI\n1 NAME Silas Reed /Hartwell/\n1 SEX M\n1 BIRT\n2 DATE 5 JUN 1811\n"
                 "0 @K@ INDI\n1 NAME Silas Reed /Hartwell/\n1 SEX M\n1 BIRT\n2 DATE 5 JUN 1833\n0 TRLR\n")
    check("ABT 1812 ~ 5 JUN 1811", g._score(s7.people["J"], jl) >= 2)
    check("ABT 1812 != 1833", g._score(s7.people["K"], jl) == 0)
    g.merge_into(d6, s7, {"J": jl.id})
    check("exact date replaces estimate", jl.birth.date == "5 JUN 1811", jl.birth.date)
    # ---- same day and month, years one apart: a candidate, and the other year is noted
    d7 = Tree()
    tm_ = d7.add_person("Josiah B.", "Pruitt", "M")
    tm_.birth.date = "12 MAR 1762"
    s8 = g.loads("0 @T@ INDI\n1 NAME Josiah B. /Pruitt/\n1 SEX M\n1 BIRT\n2 DATE 12 MAR 1761\n0 TRLR\n")
    check("off-by-a-year is a candidate", g.confident_matches(d7, s8) == {"T": tm_.id})
    g.merge_into(d7, s8, {"T": tm_.id})
    s9 = g.loads("0 @T@ INDI\n1 NAME Josiah B. /Pruitt/\n1 SEX M\n1 BIRT\n2 PLAC Hanover County, Virginia\n0 TRLR\n")
    tm_.birth.place = "Virginia, USA"
    g.merge_into(d7, s9, {"T": tm_.id})
    check("disagreeing place noted", "Birth place also given as Hanover County, Virginia." in tm_.note, tm_.note)
    check("disagreeing date noted", tm_.birth.date == "12 MAR 1762" and "Birth date also given as 12 MAR 1761." in tm_.note,
          (tm_.birth.date, tm_.note))
    # ---- same place spelled differently; a plain year replaces an estimate without a note
    from shrub_model import same_place
    check("Saint = St., County dropped", same_place("Saint Joseph, St. Joseph County, Indiana, USA",
                                                    "St. Joseph, St. Joseph, Indiana, USA"))
    check("different places differ", not same_place("Tacoma, Washington", "Olympia, Washington"))
    d8 = Tree()
    em = d8.add_person("Otto", "Vandermeer", "M")
    em.birth.date, em.death.place = "ABT 1906", "Saint Joseph, St. Joseph County, Indiana, USA"
    s10 = g.loads("0 @E@ INDI\n1 NAME Otto /Vandermeer/\n1 SEX M\n1 BIRT\n2 DATE 1906\n1 DEAT\n2 PLAC St. Joseph, St. Joseph, Indiana, USA\n0 TRLR\n")
    g.merge_into(d8, s10, {"E": em.id})
    check("plain year replaces ABT, no notes", em.birth.date == "1906" and em.note == "", (em.birth.date, em.note))
    # ---- more detailed places and dates win inside facts; suffix-only name variants not added
    from shrub_model import more_specific_place
    check("more specific place", more_specific_place("Lindau, Swabia, Bavaria, Germany", "Germany")
          and not more_specific_place("Germany", "Lindau, Germany"))
    d9 = Tree()
    jw = d9.add_person("John William", "Vandermeer", "M")
    jw.names[0].suffix = "Sr."
    jw.birth.place = "Germany"
    jw.extra.append(Node("IMMI", "", children=[Node("DATE", "1868")]))
    s11 = g.loads("0 @J@ INDI\n1 NAME Johann Wilhelm /Vandermeer/\n1 NAME John William /Vandermeer/\n2 TYPE aka\n1 SEX M\n"
                  "1 BIRT\n2 PLAC Lindau, Swabia, Germany\n1 IMMI\n2 DATE 14 MAY 1868\n2 PLAC Baltimore\n0 TRLR\n")
    g.merge_into(d9, s11, {"J": jw.id})
    imm = [x for x in jw.extra if x.tag == "IMMI"]
    check("specific birthplace replaces, no note", jw.birth.place == "Lindau, Swabia, Germany" and not jw.note, (jw.birth.place, jw.note))
    check("exact date wins inside a fact", len(imm) == 1 and imm[0].first("DATE").value == "14 MAY 1868")
    check("suffix-only variant not added", [n.full() for n in jw.names] == ["John William Vandermeer Sr.", "Johann Wilhelm Vandermeer"],
          [n.full() for n in jw.names])
    # ---- wife without a maiden name matched through her husband
    d10 = Tree()
    au = d10.add_person("Friedrich", "Kessler", "M")
    li = d10.add_person("Margarethe", "", "F")
    li.names.append(Name("Margarethe", "Kessler", "married"))
    d10.add_family(au.id, li.id)
    s12 = g.loads("0 @A@ INDI\n1 NAME Friedrich Karl /Kessler/\n1 SEX M\n0 @L@ INDI\n1 NAME Margarethe Louise /Stoltz/\n1 SEX F\n"
                  "0 @F@ FAM\n1 HUSB @A@\n1 WIFE @L@\n0 @X@ INDI\n1 NAME Margarethe /Stoltz/\n1 SEX F\n0 TRLR\n")
    cm12 = g.confident_matches(d10, s12)
    check("maiden-name-less wife matched via husband", cm12 == {"A": au.id, "L": li.id}, cm12)
    aj = d10.add_person("Friedrich", "Kessler", "M")
    aj.names[0].suffix = "Jr."
    d10.add_parent(aj.id, au.id, "birth", li.id, "birth")
    au.birth.date = "8 SEP 1879"                     # evidence for the father, as Doris's dates were
    s13 = g.loads("0 @A@ INDI\n1 NAME Friedrich Karl /Kessler/\n1 SEX M\n1 BIRT\n2 DATE 8 SEP 1879\n0 @L@ INDI\n1 NAME Margarethe Louise /Stoltz/\n1 SEX F\n"
                  "0 @J@ INDI\n1 NAME Friedrich Karl /Kessler/\n2 NSFX Jr.\n1 SEX M\n"
                  "0 @F@ FAM\n1 HUSB @A@\n1 WIFE @L@\n1 CHIL @J@\n0 TRLR\n")
    cm13 = g.confident_matches(d10, s13)
    g.merge_into(d10, s12, {"A": au.id, "L": li.id})
    check("maiden name fills an empty birth surname", li.birth_name.full() == "Margarethe Louise Stoltz"
          and [n.full() for n in li.names].count("Margarethe Louise Stoltz") == 1, [n.full() for n in li.names])
    check("father then son settled by repeated passes", cm13 == {"A": au.id, "L": li.id, "J": aj.id}, cm13)
    # ---- a married name given as the birth name does not become the maiden name
    d11 = Tree()
    fv = d11.add_person("Mildred V.", "", "F")
    fv.names.append(Name("Mildred V.", "Brandauer", "married"))
    s14 = g.loads("0 @F@ INDI\n1 NAME Mildred V. /Brandauer/\n1 SEX F\n0 TRLR\n")
    g.merge_into(d11, s14, {"F": fv.id})
    check("married surname not taken as maiden name", fv.birth_name.surname == "", [(n.full(), n.type) for n in fv.names])
    # ---- privatised export
    t.people[i["me"]].note = "secret"
    priv = g.dumps(t, privatize_living=True)
    check("living hidden", "secret" not in priv and "1 NAME Living /Doe/" in priv)
    # ---- save / backup
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "x.ged")
        g.save(t, p)
        g.save(t, p)
        check("save + .bak", os.path.exists(p) and os.path.exists(p + ".bak"))
        check("load saved", len(g.load(p).people) == len(t.people))
    # ---- WikiTree conversion (offline, invented profiles)
    profs = [{"Id": 10, "Name": "Kid-1", "FirstName": "Kim", "LastNameAtBirth": "Kid", "Gender": "Female",
              "BirthDate": "1990-05-00", "Father": 11, "Mother": 12, "BioFather": 13, "BioMother": None,
              "DataStatus": {"Father": "5", "Mother": "20"}, "IsLiving": 1,
              "Parents": {"11": {"Id": 11, "Name": "Adop-1", "FirstName": "Al", "LastNameAtBirth": "Adop", "Gender": "Male"},
                          "12": {"Id": 12, "Name": "Mom-1", "FirstName": "Mo", "LastNameAtBirth": "Mom", "Gender": "Female"}}},
             {"Id": 13, "Name": "Bio-1", "FirstName": "Bo", "LastNameAtBirth": "Bio", "Gender": "Male", "IsLiving": 0}]
    tw = Tree()
    rep, local = w.import_into(tw, profs)
    kid = local[10]
    rels = sorted((tw.people[par].name.given, r) for par, r, *_ in tw.parents(kid))
    check("WikiTree non-biological father -> adopted, BioFather -> birth family",
          rels == [("Al", "adopted"), ("Bo", "birth"), ("Mo", "birth"), ("Mo", "birth")], rels)
    check("WikiTree date", tw.people[kid].birth.date == "MAY 1990")
    check("WikiTree deceased flag", tw.people[local[13]].deceased)
    rep2, _ = w.import_into(tw, profs)
    check("re-import adds nothing", not rep2.added and rep2.links == 0, rep2.text())
    tw.people[kid].birth.date = "1 MAY 1990"
    w.import_into(tw, profs)
    check("import never overwrites", tw.people[kid].birth.date == "1 MAY 1990")
    check("diff sees difference", any(d[0] == "Birth date" for d in w.diff(tw.people[kid], profs[0])))
    # ---- GUI smoke test
    from PyQt6.QtWidgets import QApplication
    import familyshrub as app_mod
    import shrub_paths
    with tempfile.TemporaryDirectory() as d:
        os.environ["XDG_CONFIG_HOME"] = d
        os.environ["FAMILYSHRUB_CONFIG"] = os.path.join(d, "familyshrub")
        app = QApplication.instance() or QApplication(sys.argv)
        path = os.path.join(d, "fam.ged")
        g.save(t, path)
        win = app_mod.Main(path)
        check("GUI loads people", win.people.topLevelItemCount() == len(t.people), win.people.topLevelItemCount())
        check("side filter lists both fathers", win.side.count() >= 4, win.side.count())
        win.select(i["me"])
        html_ = win._person_html(i["me"])
        check("person page shows adoptive father", "adoptive father" in html_)
        check("person page shows two families", html_.count("<u>") == 2, html_.count("<u>"))
        mom_html = win._person_html(i["mom"])
        check("child listed once on mother's page", mom_html.count('href="p:%s"' % i["me"]) == 1,
              mom_html.count('href="p:%s"' % i["me"]))
        check("other partner's relation noted", "adoptive son of Carl Poe" in mom_html)
        win.tabs.setCurrentIndex(1)
        app.processEvents()
        check("shrub draws", len(win.shrub.items) >= 6, len(win.shrub.items))
        win.shrub.show_person(win.tree, i["mom"])
        boxes = [it for it in win.shrub.scene_.items() if it.data(0) == i["me"]]
        check("child drawn once under mother", len(boxes) == 1, len(boxes))
        win.tabs.setCurrentIndex(2)
        check("GEDCOM tab", "INDI" in win.ged.toPlainText())
        # side filter: only the adoptive father's side
        win.side.setCurrentIndex(win.side.findData(i["carl"]))
        shown = {win.people.topLevelItem(n).data(0, 0x0100) for n in range(win.people.topLevelItemCount())}
        check("side filter", i["cgf"] in shown and i["bgf"] not in shown, shown)
        # dialogs build without error
        pdlg = app_mod.PersonDialog(win, win.tree, win.tree.people[i["me"]])
        pdlg.same.setChecked(False)
        pdlg.c_sur.setText("Poe")
        pdlg.gender.setCurrentText("Genderfluid")
        pdlg.pron.setCurrentText("he/they")
        pdlg.apply()
        me_ = win.tree.people[i["me"]]
        check("dialog sets current name", (me_.display(), me_.born_as()) == ("Alex Poe", "born Doe"), me_.born_as())
        check("dialog sets gender", (me_.gender, me_.pronouns, me_.sex) == ("Genderfluid", "he/they", "M"))
        pdlg = app_mod.PersonDialog(win, win.tree, me_)
        pdlg.same.setChecked(True)
        pdlg.apply()
        me_.gender, me_.sex = "Genderfluid", "M"
        win.set_view("sex")
        check("view sex: words from sex at birth", (k.relationship(win.tree, i["tess"], i["me"]) or k.Kin("-")).term == "foster father")
        check("view sex: page hides gender", "Genderfluid" not in win._person_html(i["me"]) and "Male" in win._person_html(i["me"]))
        win.set_view("both")
        h2 = win._person_html(i["me"])
        check("view both: page shows both", "Genderfluid" in h2 and "Male" in h2)
        check("view both: words follow gender", (k.relationship(win.tree, i["tess"], i["me"]) or k.Kin("-")).term == "foster parent")
        win.set_view("gender")
        check("view gender: page hides sex", "Male" not in win._person_html(i["me"]))
        check("view setting saved", app_mod.paths.load_settings().get("show") == "gender")
        check("dialog: same as birth", me_.current_name is me_.birth_name and me_.display() == "Alex Doe")
        # name change + private name at birth (a child who changed name)
        tess = win.tree.people[i["tess"]]
        pdlg = app_mod.PersonDialog(win, win.tree, tess)
        check("name change box off while same name", not pdlg.gch.isEnabled() and not pdlg.private.isEnabled())
        pdlg.same.setChecked(False)
        pdlg.c_given.setText("Theo")
        pdlg.private.setChecked(True)
        pdlg.nc_date.edit.setText("4 May 2021")
        pdlg.nc_reason.setCurrentText("Gender transition")
        pdlg.nc_place.setText("General Register Office")
        pdlg.apply()
        tess = win.tree.people[i["tess"]]
        check("dialog: private birth name", tess.birth_name.private and tess.display() == "Theo Doe", tess.names)
        check("dialog: name change saved", tess.name_changes and tess.name_changes[0].reason == "Gender transition"
              and tess.name_changes[0].place == "General Register Office", tess.name_changes)
        win.refresh()
        page = win._person_html(i["tess"])
        check("page hides private name", "Tess" not in page and "kept private" in page and "Gender transition" in page)
        win.search.setText("tess")
        check("search skips private name", win.people.topLevelItemCount() == 0)
        win.search.setText("")
        check("record view hides private name", "Tess" not in app_mod.gedcom.record_text(win.tree, i["tess"]))
        shared = app_mod.gedcom.dumps(win.tree, hide_private=True)
        own = app_mod.gedcom.dumps(win.tree)
        check("own file keeps private name", "Tess /Doe/" in own and "_PRIVATE Y" in own)
        check("shared export leaves it out", "Tess /Doe/" not in shared and "Theo /Doe/" in shared)
        rt = app_mod.gedcom.loads(own).people[i["tess"]]
        check("private + name change survive a save", rt.birth_name.private and rt.birth_name.given == "Tess"
              and rt.name_changes[0].reason == "Gender transition" and rt.born_as() == "", (rt.names, rt.name_changes))
        check("name change written as EVEN/TYPE", "1 EVEN\n2 TYPE Name change" in own and "2 CAUS Gender transition" in own)
        # WikiTree check window: ticking a row and bringing it in
        cd = app_mod.WTCheckDialog(win)
        tgt = win.tree.people[i["bgf"]]
        prof8 = {"Id": 5, "Name": "Doe-5", "FirstName": "Bert", "LastNameAtBirth": "Doe", "Gender": "Male",
                 "BirthDate": "1901-02-03", "BirthLocation": "Leeds", "IsLiving": "0",
                 "Parents": {"6": {"Id": 6, "Name": "Doe-6", "FirstName": "Zed", "LastNameAtBirth": "Doe"}}}
        cd.results[tgt.id] = w.CheckResult(tgt.id, "Likely match", "Doe-5", "Bert Doe", 9, prof8)
        cd.results[i["bob"]] = w.CheckResult(i["bob"], "Likely match", "Doe-7", "Bob Doe", 9, dict(prof8, Name="Doe-7"))
        cd.fill()
        rows = {cd.table.item(n, 0).data(0x0100): n for n in range(cd.table.rowCount())}
        check("check window: nothing ticked to start", not cd.b_take.isEnabled())
        cd.table.item(rows[tgt.id], 0).setCheckState(app_mod.Qt.CheckState.Checked)
        check("check window: ticking enables Bring in", cd.b_take.isEnabled() and "(1)" in cd.b_take.text())
        n_before = len(win.tree.people)
        orig_exec = app_mod.QMessageBox.exec
        app_mod.QMessageBox.exec = lambda self_: app_mod.QMessageBox.StandardButton.Ok
        try:
            cd.bring_in()
        finally:
            app_mod.QMessageBox.exec = orig_exec
        tgt = win.tree.people[i["bgf"]]
        check("check window: only the ticked person is filled and linked",
              tgt.wikitree_id == "Doe-5" and tgt.birth.place == "Leeds" and win.tree.people[i["bob"]].wikitree_id == ""
              and len(win.tree.people) == n_before, (tgt.wikitree_id, tgt.birth, len(win.tree.people), n_before))
        # WikiTree parents… on the now-linked row: offers the new father, adds only him
        rr = cd.results[tgt.id]
        rr.profile = dict(prof8, Father=6)
        cd.fill()
        cd.table.selectRow([n for n in range(cd.table.rowCount()) if cd.table.item(n, 0).data(0x0100) == tgt.id][0])
        check("check window: parents button on a linked row", cd.b_par.isEnabled())
        orig_prof = win.wt.profile
        win.wt.profile = lambda key, relatives=True, bio=False: {"Id": 6, "Name": "Doe-6", "FirstName": "Zed",
                                                                  "LastNameAtBirth": "Doe", "Gender": "Male",
                                                                  "IsLiving": "0", "bio": "== Sources ==\n* census"}
        orig_dexec = app_mod.QDialog.exec

        def tick_all(dlg):
            for cb in dlg.findChildren(app_mod.QCheckBox):
                cb.setChecked(True)
            return app_mod.QDialog.DialogCode.Accepted
        app_mod.QDialog.exec = tick_all
        n_before = len(win.tree.people)
        try:
            cd.parents()
        finally:
            app_mod.QDialog.exec = orig_dexec
            win.wt.profile = orig_prof
        tgt = win.tree.people[i["bgf"]]
        check("check window: WikiTree parents adds just the ticked parent",
              len(win.tree.people) == n_before + 1
              and any(win.tree.people[x].display() == "Zed Doe" for x, *_ in win.tree.parents(tgt.id)))
        win.undo()
        win.undo()
        cd.close()
        # Add child… with a name changed since birth
        ad = app_mod.AddRelativeDialog(win, win.tree, win.tree.people[i["me"]], "child")
        pk = next(w for w in ad.findChildren(app_mod.PersonPicker))
        check("new-person form hides name change until asked", pk.change_box.isHidden())
        pk.given.setText("Robin")
        pk.surname.setText("Doe")
        pk.changed.setChecked(True)
        check("name change form starts from the name at birth", (pk.c_given.text(), pk.c_sur.text()) == ("Robin", "Doe"))
        pk.c_given.setText("Rowan")
        pk.private.setChecked(True)
        pk.nc_reason.setCurrentText("Legal name change")
        pk.bplace.setText("Leeds, Yorkshire, England")
        kid = win.tree.people[pk.resolve()]
        check("new person: birth place", kid.birth.place == "Leeds, Yorkshire, England", kid.birth)
        check("new person: current name, private birth name, name change",
              kid.display() == "Rowan Doe" and kid.birth_name.private and kid.birth_name.given == "Robin"
              and kid.name_changes[0].reason == "Legal name change", (kid.names, kid.name_changes))
        win.tree.remove_person(kid.id)
        for kind in ("parent", "partner", "child", "sibling"):
            app_mod.AddRelativeDialog(win, win.tree, win.tree.people[i["me"]], kind)
        app_mod.PersonDialog(win, win.tree, win.tree.people[i["me"]])
        rd = app_mod.RelationsDialog(win, win.tree, win.tree.people[i["me"]])
        check("relations dialog rows", len(rd.rows) == 4, len(rd.rows))
        # undo
        win.checkpoint()
        win.tree.remove_person(i["gil"])
        win.changed()
        win.undo()
        check("undo restores", i["gil"] in win.tree.people)
        check("settings written in config dir", os.path.exists(shrub_paths.settings_path()))
        win.close()
    # ---- Research with Claude (no container: a made-up result)
    import shrub_research as rs
    base = """0 HEAD
0 @I1@ INDI
1 NAME Ben /Ostrander/
1 SEX M
1 BIRT
2 DATE ABT 1834
2 PLAC Kansas, USA
1 DEAT
1 FAMS @F1@
0 @I2@ INDI
1 NAME Ann /Tolliver/
1 SEX F
1 DEAT
1 FAMS @F1@
0 @I3@ INDI
1 NAME Living /Ostrander/
1 BIRT
2 DATE 1990
1 FAMC @F2@
0 @F1@ FAM
1 HUSB @I1@
1 WIFE @I2@
1 MARR
2 DATE 1856
2 SOUR @S9@
3 PAGE p. 1
0 @F2@ FAM
1 HUSB @I1@
1 CHIL @I3@
0 @S9@ SOUR
1 TITL Old register
0 TRLR
"""
    rt = g.loads(base)
    check("marriage sources kept on load and save", "2 SOUR @S9@" in g.dumps(rt) and
          "3 PAGE p. 1" in g.dumps(g.loads(g.dumps(rt))))
    with tempfile.TemporaryDirectory() as tmp:
        d = rs.prepare(rt, "I1", tmp, ["www.findagrave.com"], "Look in Kansas.")
        b = (d / "brief.md").read_text(encoding="utf-8")
        check("research brief names the person, sites and the user's note",
              "`I1`" in b and "www.findagrave.com" in b and "Look in Kansas." in b and "Kansas, USA" in b)
        check("research brief withholds a living relative", "a living person (details withheld)" in b)
        known = (d / "known.ged").read_text(encoding="utf-8")
        check("known.ged hides the living relative", "1990" not in known and "Living" in known)
        check("research folder: out/ only writable place exists", (d / "out").is_dir())
        (d / "out" / "person.ged").write_text("""0 HEAD
0 @A@ INDI
1 REFN I1
2 TYPE FamilyShrub
1 NAME Ben /Ostrander/
1 BIRT
2 DATE 1835
2 PLAC Marion County, Ohio, USA
2 SOUR @T@
3 PAGE tree
1 DEAT
2 DATE 17 JUL 1902
2 SOUR @G@
3 PAGE Memorial 1
1 OCCU Farmer
0 @B@ INDI
1 REFN I2
2 TYPE FamilyShrub
1 NAME Ann /Tolliver/
0 @N1@ INDI
1 NAME Sarah /Ostrander/
1 SEX F
1 BIRT
2 DATE ABT 1861
2 SOUR @C@
3 PAGE line 12
0 @F@ FAM
1 HUSB @A@
1 WIFE @B@
1 MARR
2 DATE 12 MAY 1852
2 SOUR @C@
1 CHIL @N1@
2 SOUR @C@
3 PAGE household
0 @G@ SOUR
1 TITL Find a Grave memorial
1 WWW https://www.findagrave.com/memorial/1
1 _TYPE grave
0 @T@ SOUR
1 TITL Someone's tree
1 _TYPE tree
0 @C@ SOUR
1 TITL 1880 census
1 _TYPE transcription
0 TRLR
""", encoding="utf-8")
        frag, rep = rs.load(d)
        rows, m = rs.build_review(rt, frag)
        by = {(r.sid, r.label): r for r in rows}
        check("research: tree people matched by REFN", m == {"A": "I1", "B": "I2"}, m)
        check("research: tree-only source not ticked", not by[("A", "Birth date")].checked)
        check("research: differing place not ticked", by[("A", "Birth place")].status == "differs"
              and not by[("A", "Birth place")].checked)
        check("research: sourced death date ticked", by[("A", "Death date")].checked)
        check("research: unsourced fact not ticked", not by[("A", "Occupation")].checked)
        check("research: differing marriage date not ticked", not by[("F", "Marriage date")].checked)
        check("research: sourced new person ticked", by[("N1", "New person")].checked)
        child = next(r for r in rows if r.kind == "child")
        check("research: child link needs the new person", child.data["needs"] == ["N1"] and child.checked)
        n_before = len(rt.people)
        st = rs.apply(rt, frag, rows, m, "Claude research test")
        check("research: applied counts", st["added"] == 1 and st["links"] == 1, st)
        ben = rt.people["I1"]
        check("research: death date in, birth untouched", ben.death.date == "17 JUL 1902"
              and ben.birth.date == "ABT 1834" and ben.birth.place == "Kansas, USA")
        sarah = next(p for p in rt.people.values() if p.display() == "Sarah Ostrander")
        check("research: new child linked to both parents", {x for x, *_ in rt.parents(sarah.id)} == {"I1", "I2"})
        out = g.dumps(rt)
        check("research: sources copied, research source cited", "Find a Grave memorial" in out
              and "Claude research test" in out and "Someone's tree" not in out and len(rt.people) == n_before + 1)
        sarah_src = [x.value for x in sarah.extra if x.tag == "SOUR"]
        check("research: no duplicate citation on a new person", len(sarah_src) == len(set(sarah_src)), sarah_src)
        rs.mark_reviewed(d)
        check("research: marked reviewed", rs.is_reviewed(d))
        # opening the findings again (reviewed before records were kept): nothing twice
        rows_l, m_l = rs.build_review(rt, frag, None, "I1", True)
        check("research again (no record): new person found in the tree", m_l.get("N1") == sarah.id, m_l)
        check("research again (no record): nothing ticked, no new-person row",
              not any(r.checked for r in rows_l) and not any(r.kind == "person" for r in rows_l))
        check("research again (no record): what is in the tree is greyed",
              by[("A", "Death date")].key() in {r.key() for r in rows_l if r.brought})
        # with the record Bring in keeps
        rs.record_applied(d, st["rows"], st["people"])
        ap = rs.read_applied(d)
        check("research: record of what was brought in", ap["people"] == {"N1": sarah.id}
              and by[("A", "Death date")].key() in ap["rows"], ap)
        rows_a, m_a = rs.build_review(rt, frag, ap, "I1", True)
        check("research again: brought-in rows greyed, differing ones still open",
              next(r for r in rows_a if r.key() == by[("A", "Death date")].key()).brought
              and not next(r for r in rows_a if r.label == "Birth place" and r.sid == "A").brought)
        for r in rows_a:
            r.checked = True                          # even if every row were ticked by hand
        n_before = len(rt.people)
        txt_before = g.dumps(rt)
        st2 = rs.apply(rt, frag, rows_a, m_a, "")
        check("research again: bringing in adds no one twice", len(rt.people) == n_before
              and st2["added"] == 0 and st2["links"] == 0, st2)
        check("research again: brought-in citations not repeated",
              g.dumps(rt).count("Memorial 1") == txt_before.count("Memorial 1"))
        # a tree id reused by someone else after a merge is not taken for the researched person
        rt2 = g.loads(g.dumps(rt))
        ben2 = rt2.people.pop("I1")
        other = rt2.add_person("Rosalind", "Kessler", "F")
        rt2.people.pop(other.id)
        other.id = "I1"
        rt2.people["I1"] = other
        keep = rt2.add_person(ben2.birth_name.given, ben2.birth_name.surname, "M")
        keep.birth.date = ben2.birth.date
        _r3, m3 = rs.build_review(rt2, frag, None, keep.id, False)
        check("research: a reused id is not matched to a different person", m3.get("A") == keep.id, m3)
        import json as _json
        (d / "out" / "sites.json").write_text(_json.dumps({"wanted": [
            {"host": "archives.example.gov", "why": "death index", "urls": ["https://archives.example.gov/x", "javascript:alert(1)"]},
            {"host": "www.findagrave.com", "why": "blocked anyway"},
            {"host": "archive.org", "why": "already allowed"},
            {"host": "not a host; rm -rf /", "why": "junk"},
            {"host": "https://www.example-genweb.org/county/", "why": "marriages"}]}), encoding="utf-8")
        ws = rs.wanted_sites(d, ["archive.org"])
        check("sites Claude wants: listed, blocked/allowed/junk left out",
              [w["host"] for w in ws] == ["archives.example.gov", "www.example-genweb.org"], ws)
        check("sites Claude wants: only web links kept", ws[0]["urls"] == ["https://archives.example.gov/x"], ws[0])
        (d / "out" / "sites.json").unlink()
        (d / "out" / "report.md").write_text("# R\n\n## Sites that were refused\n- `www.example-family-pages.com`: the main "
                                              "source.\n- www.findagrave.com is allowed but blocked automated access "
                                              "(`www.findagrave.com`)\n\n## Other\n`x.example.org`\n", encoding="utf-8")
        ws = rs.wanted_sites(d)
        check("sites Claude wants: read from an older report", [w["host"] for w in ws] == ["www.example-family-pages.com"]
              and ws[0]["why"] == "The main source.", ws)
        d2 = rs.prepare(rt, "I1", tmp, ["archive.org", "www.example-family-pages.com"], "Look in Kansas.",
                        new_hosts=["www.example-family-pages.com"])
        prev = [x.name for x in d2.iterdir() if x.name.startswith("out-")]
        b2 = (d2 / "brief.md").read_text(encoding="utf-8")
        check("follow-up keeps the previous round", len(prev) == 1 and (d2 / prev[0] / "person.ged").exists()
              and not rs.has_result(d2), prev)
        check("follow-up brief points at the previous round and new sites",
              f"/workspace/{prev[0]}/" in b2 and "`www.example-family-pages.com`" in b2 and "only new findings" in b2)
        check("follow-up keeps the user's instructions", rs.last_instructions(d2) == "Look in Kansas.")
    # ---- Merge two copies of one person: name and event citations, duplicate couples
    mg = g.loads("""0 HEAD
0 @A1@ INDI
1 NAME Hedda Lorraine /Vandermeer/
2 TYPE birth
1 NAME Hedda Lorraine /Ostrander/
2 TYPE married
1 SEX F
1 BIRT
2 DATE 3 MAY 1851
2 SOUR @S1@
3 PAGE p. 4
1 BURI
2 PLAC Elm Cemetery, Ashdown, Kent County, Ontario
1 SOUR @S1@
2 PAGE p. 4
0 @A2@ INDI
1 NAME Hedda /Ostrander/
2 TYPE married
2 SOUR @S2@
3 PAGE census: Hedda Ostrander
1 NAME Hedda /Vandermeer/
2 SOUR @S3@
3 PAGE marriage: Hedda Vandermeer
1 SEX F
1 BIRT
2 DATE 3 MAY 1851
2 SOUR @S2@
3 PAGE stone: 3 May 1851
1 DEAT
2 DATE 9 JUN 1910
2 SOUR @S2@
3 PAGE stone: 9 Jun 1910
1 BURI
2 PLAC Elm Cemetery, Kent County, Ontario
2 SOUR @S2@
3 PAGE stone
1 SOUR @S1@
2 PAGE p. 7
0 @B1@ INDI
1 NAME Rudolf /Ostrander/
1 SEX M
0 @B2@ INDI
1 NAME Rudolf /Ostrander/
1 SEX M
0 @C1@ INDI
1 NAME Ida /Ostrander/
1 SEX F
0 @F1@ FAM
1 HUSB @B1@
1 WIFE @A1@
1 MARR
2 DATE 1870
0 @F2@ FAM
1 HUSB @B2@
1 WIFE @A2@
1 MARR
2 DATE 14 FEB 1870
2 PLAC Ashdown, Kent County, Ontario
2 SOUR @S3@
3 PAGE marriage register
1 CHIL @C1@
0 @S1@ SOUR
1 TITL Book
0 @S2@ SOUR
1 TITL Stone
0 @S3@ SOUR
1 TITL Register
0 TRLR
""")
    mg.merge_people("A1", "A2")
    mg.merge_people("B1", "B2")
    hed = g.dumps(mg).split("\n0 @A1@ INDI")[1].split("\n0 ")[0]
    check("merge: name citations stay on the matching name",
          "SURN Ostrander\n2 TYPE married\n2 SOUR @S2@\n3 PAGE census: Hedda Ostrander" in hed
          and "SURN Vandermeer\n2 SOUR @S3@\n3 PAGE marriage: Hedda Vandermeer" in hed, hed)
    check("merge: both birth citations kept",
          "3 PAGE p. 4" in hed.split("1 BIRT")[1].split("\n1 ")[0]
          and "3 PAGE stone: 3 May 1851" in hed.split("1 BIRT")[1].split("\n1 ")[0], hed)
    check("merge: death citation kept", "stone: 9 Jun 1910" in hed)
    check("merge: burial source kept with the fuller place",
          hed.count("1 BURI") == 1 and "3 PAGE stone\n" in hed + "\n", hed)
    check("merge: separate citations of one source both kept", "2 PAGE p. 4" in hed and "2 PAGE p. 7" in hed, hed)
    fm = [f for f in mg.families.values() if f.partner1 == "B1"]
    fam_txt = g.dumps(mg).split("\n0 @F1@ FAM")[1].split("\n0 ")[0] if fm else ""
    check("merge: the couple's two families become one", len(fm) == 1 and fm[0].id == "F1"
          and fm[0].link("C1") is not None, [f.id for f in fm])
    check("merge: marriage details and citation kept", fm and fm[0].marriage.date == "14 FEB 1870"
          and fm[0].marriage.place == "Ashdown, Kent County, Ontario" and "PAGE marriage register" in fam_txt, fam_txt)
    # ---- Research with Claude on each OS
    platforms()
    # ---- WikiTree live
    if online:
        api = w.WikiTree()
        p = api.profile("Clemens-1")
        tl = Tree()
        rep, local = w.import_into(tl, [p] + api.ancestors("Clemens-1", 2))
        me = local[p["Id"]]
        terms = {kk.term for kk in k.all_relationships(tl, me).values()}
        check("online: wife, father, grandmother", {"wife", "father", "grandmother"} <= terms, terms)
        m, total = api.search(first="Samuel", last="Clemens", limit=5)
        check("online: search", total > 0 and m)
    print(f"{passed} passed, {failed} failed" + ("" if online else " (add --online for live WikiTree checks)"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
