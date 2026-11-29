"""WikiTree API client and import into a FamilyShrub tree (standard library only).

API: https://api.wikitree.com/api.php  (docs: github.com/wikitree/wikitree-api)
Every call carries appId=FamilyShrub, as the API asks.  Signing in (needed to see
private profiles you are on the Trusted List of) is the API's clientLogin with
email + password; the password is used once and never stored, the session lives
in a cookie for this run only.

WikiTree keeps one Father and one Mother per profile; DataStatus 5 on either
means "non-biological", and BioFather / BioMother name the biological parents
when they differ.  FamilyShrub turns that into separate birth and adoptive
families.
"""
import http.cookiejar
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from shrub_model import Name, to_gedcom_date

API = "https://api.wikitree.com/api.php"
APP_ID = "FamilyShrub"
UA = "FamilyShrub/1.0 (desktop genealogy app; WikiTree API client)"
PERSON_FIELDS = ("Id,Name,FirstName,MiddleName,LastNameAtBirth,LastNameCurrent,Nicknames,Suffix,"
                 "BirthDate,DeathDate,BirthLocation,DeathLocation,Gender,IsLiving,Privacy,"
                 "Father,Mother,BioFather,BioMother,DataStatus")


class WikiTreeError(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class WikiTree:
    def __init__(self, timeout=30):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.noredir = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), _NoRedirect)
        self.timeout = timeout
        self.user = ""           # WikiTree ID of the signed-in member
        self.last_private = 0    # private matches hidden from the last search
        self.cache = {}

    # ---- transport -----------------------------------------------------------------------
    def call(self, action, **params):
        params = {k: v for k, v in params.items() if v not in (None, "")}
        params.update(action=action, appId=APP_ID)
        body = urllib.parse.urlencode(params).encode()
        key = body if not self.user else None
        if key and key in self.cache:
            return self.cache[key]
        req = urllib.request.Request(API, data=body, headers={"User-Agent": UA})
        try:
            with self.opener.open(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.URLError as e:
            raise WikiTreeError(f"Could not reach WikiTree: {getattr(e, 'reason', e)}")
        except ValueError:
            raise WikiTreeError("WikiTree sent back something that is not JSON.")
        res = data[0] if isinstance(data, list) and data else data
        if not isinstance(res, dict):
            raise WikiTreeError("Unexpected answer from WikiTree.")
        st = res.get("status", 0)
        if st not in (0, "0", ""):
            raise WikiTreeError(f"WikiTree: {st}")
        if key:
            self.cache[key] = res
        return res

    def login(self, email, password):
        body = urllib.parse.urlencode({"action": "clientLogin", "doLogin": 1, "wpEmail": email,
                                       "wpPassword": password, "appId": APP_ID}).encode()
        req = urllib.request.Request(API, data=body, headers={"User-Agent": UA})
        try:
            r = self.noredir.open(req, timeout=self.timeout)
            loc = r.headers.get("Location", "")
        except urllib.error.HTTPError as e:     # the 302 arrives as an HTTPError with no redirect handler
            loc = e.headers.get("Location", "") if e.code in (301, 302, 303) else ""
        except urllib.error.URLError as e:
            raise WikiTreeError(f"Could not reach WikiTree: {getattr(e, 'reason', e)}")
        m = re.search(r"authcode=([^&]+)", loc or "")
        if not m:
            raise WikiTreeError("WikiTree did not accept that email and password.")
        body = urllib.parse.urlencode({"action": "clientLogin", "authcode": urllib.parse.unquote(m.group(1)),
                                       "appId": APP_ID}).encode()
        req = urllib.request.Request(API, data=body, headers={"User-Agent": UA})
        try:
            self.noredir.open(req, timeout=self.timeout).read()
        except urllib.error.HTTPError as e:
            if e.code >= 400:
                raise WikiTreeError(f"WikiTree sign-in failed ({e.code}).")
        cookies = {c.name: c.value for c in self.jar}
        name = cookies.get("wikidb_wtb_UserName", "")
        if not any(k.endswith("_session") for k in cookies):
            raise WikiTreeError("WikiTree sign-in did not complete.")
        self.user = urllib.parse.unquote(name) or "(signed in)"
        self.cache.clear()
        return self.user

    def logout(self):
        self.jar.clear()
        self.user = ""
        self.cache.clear()

    # ---- actions -------------------------------------------------------------------------
    def profile(self, key, relatives=True, bio=False):
        fields = PERSON_FIELDS + (",Parents,Spouses,Children,Siblings" if relatives else "") + (",Bio" if bio else "")
        res = self.call("getProfile", key=key, fields=fields, resolveRedirect=1,
                        bioFormat="wiki" if bio else None)
        p = res.get("profile") or {}
        if not p.get("Name"):
            raise WikiTreeError(f"No WikiTree profile {key!r} (or it is private to you).")
        return p

    def people(self, key, ancestors=0, descendants=0):
        """getPeople (replaces the retired getAncestors / getDescendants)."""
        res = self.call("getPeople", keys=key, ancestors=ancestors or None, descendants=descendants or None,
                        fields=PERSON_FIELDS, resolveRedirect=1)
        ppl = res.get("people") or {}
        return [p for p in ppl.values() if isinstance(p, dict) and p.get("Name")]

    def ancestors(self, key, depth=3):
        return self.people(key, ancestors=depth)

    def descendants(self, key, depth=2):
        return self.people(key, descendants=depth)

    def relatives(self, keys):
        res = self.call("getRelatives", keys=",".join(keys), fields=PERSON_FIELDS,
                        getParents=1, getSpouses=1, getChildren=1, getSiblings=1)
        return [it.get("person") or {} for it in res.get("items") or []]

    def search(self, first="", last="", birth="", death="", place="", limit=25):
        res = self.call("searchPerson", FirstName=first, LastName=last,
                        BirthDate=_iso(birth), DeathDate=_iso(death), BirthLocation=place,
                        limit=limit, fields=PERSON_FIELDS)
        allm = res.get("matches") or []
        # private profiles you are not on the Trusted List of come back as just an Id
        self.last_private = sum(1 for m in allm if not m.get("Name"))
        return [m for m in allm if m.get("Name")], res.get("total", 0)


def _iso(t):
    t = (t or "").strip()
    if re.fullmatch(r"\d{4}", t):
        return f"{t}-00-00"
    return t


# ---- converting -----------------------------------------------------------------------------
def wt_names(p):
    given = " ".join(x for x in (p.get("FirstName"), p.get("MiddleName")) if x)
    last = p.get("LastNameAtBirth") or ""
    if last.strip().lower() == "unknown":         # WikiTree's placeholder for a surname nobody knows
        last = ""
    birth = Name(given, last, "birth", p.get("Nicknames") or "", p.get("Suffix") or "")
    names = [birth]
    cur = p.get("LastNameCurrent") or ""
    if cur and cur != birth.surname:
        # WikiTree's one "current last name" is usually a married name (or a dit name).  FamilyShrub
        # keeps people under their name at birth, so it becomes an other name, never the current one.
        names.append(Name(given, cur, _later_kind(p, cur)))
    return names


def _later_kind(p, surname):
    """'married' when a spouse was born with that surname or the person is a woman, else 'aka'"""
    sp = p.get("Spouses")
    subs = sp.values() if isinstance(sp, dict) else sp if isinstance(sp, list) else []
    if any(isinstance(x, dict) and (x.get("LastNameAtBirth") or "") == surname for x in subs):
        return "married"
    return "married" if p.get("Gender") == "Female" and " dit " not in f" {surname} " else "aka"


def wt_sex(p):
    return {"Male": "M", "Female": "F"}.get(p.get("Gender") or "", "U")


def wt_date(v):
    return to_gedcom_date(v) if v and v != "0000-00-00" else ""


def describe(p):
    """one line for search results"""
    n = " ".join(x for x in (p.get("FirstName"), p.get("MiddleName"), p.get("LastNameAtBirth")) if x)
    cur = p.get("LastNameCurrent")
    if cur and cur != p.get("LastNameAtBirth"):
        n += f" ({cur})"
    b, d = wt_date(p.get("BirthDate")), wt_date(p.get("DeathDate"))
    life = f"{b or '?'} – {d}" if d else (f"b. {b}" if b else "")
    where = p.get("BirthLocation") or ""
    return " · ".join(x for x in (n or "(private)", life, where, p.get("Name", "")) if x)


def _pid(v):
    try:
        v = int(v)
    except (TypeError, ValueError):
        return 0
    return v if v > 0 else 0


def _status(p, who):
    ds = p.get("DataStatus") or {}
    return str(ds.get(who, "") or "") if isinstance(ds, dict) else ""


def flatten(profiles):
    """{numeric Id: person dict} from a mix of profiles with nested Parents/Spouses/Children/
    Siblings dicts.  Nested copies never replace a fuller top-level copy.  Spouse marriage
    facts are kept as _marriages: {spouseId: (date, place)}."""
    pool = {}

    def put(p, top):
        i = _pid(p.get("Id"))
        if not i:
            return
        if i not in pool or top:
            merged = dict(pool.get(i, {}))
            merged.update({k: v for k, v in p.items() if v not in (None, "") or k not in merged})
            pool[i] = merged

    for p in profiles:
        put(p, True)
        for key in ("Parents", "Spouses", "Children", "Siblings"):
            rel = p.get(key)
            subs = rel.values() if isinstance(rel, dict) else rel if isinstance(rel, list) else []
            if subs:
                for sub in subs:
                    if isinstance(sub, dict):
                        put(sub, False)
                        if key == "Spouses":
                            md = sub.get("marriage_date") or ""
                            pool[_pid(p["Id"])].setdefault("_marriages", {})[_pid(sub.get("Id"))] = (
                                wt_date(md), sub.get("marriage_location") or "")
                            pool[_pid(sub.get("Id"))].setdefault("_marriages", {})[_pid(p["Id"])] = (
                                wt_date(md), sub.get("marriage_location") or "")
    return pool


class ImportReport:
    def __init__(self):
        self.added, self.updated, self.links, self.kept = [], [], 0, []

    def text(self):
        out = [f"{len(self.added)} people added, {len(self.updated)} filled in, {self.links} links added."]
        if self.kept:
            out.append("Kept your own entries where WikiTree differs: " + ", ".join(self.kept[:12])
                       + (" …" if len(self.kept) > 12 else "") + " (use Compare with WikiTree to review).")
        return " ".join(out)


def import_into(tree, profiles, attach=None):
    """Merge WikiTree person dicts into tree.  `attach` = {WikiTree ID: local person id}
    links profiles to people already in the tree.  Local data is never overwritten:
    only empty fields are filled and missing links added."""
    rep = ImportReport()
    pool = flatten(profiles)
    attach = {k.lower(): v for k, v in (attach or {}).items()}
    local = {}
    for i, p in pool.items():
        wt = p.get("Name") or ""
        if not wt:
            continue
        lp = tree.people.get(attach.get(wt.lower(), "")) or tree.by_wikitree(wt)
        if lp is None:
            names = wt_names(p)
            lp = tree.add_person(names[0].given, names[0].surname, wt_sex(p))
            lp.names = names
            lp.birth.date, lp.birth.place = wt_date(p.get("BirthDate")), p.get("BirthLocation") or ""
            lp.death.date, lp.death.place = wt_date(p.get("DeathDate")), p.get("DeathLocation") or ""
            lp.deceased = str(p.get("IsLiving", "")) == "0"
            lp.wikitree_id = wt
            if p.get("Bio"):
                lp.note = "From WikiTree:\n" + p["Bio"]
            rep.added.append(lp.display())
        else:
            changed = _fill(lp, p)
            lp.wikitree_id = lp.wikitree_id or wt
            if changed:
                rep.updated.append(lp.display())
            if diff(lp, p):
                rep.kept.append(lp.display())
        local[i] = lp.id
    # parent links
    for i, p in pool.items():
        if i not in local:
            continue
        child = local[i]
        slots = []          # (parent local id, relation, group) ; group 'main' or 'bio'
        f, m = _pid(p.get("Father")), _pid(p.get("Mother"))
        bf, bm = _pid(p.get("BioFather")), _pid(p.get("BioMother"))
        frel = "adopted" if _status(p, "Father") == "5" or (bf and bf != f) else "birth"
        mrel = "adopted" if _status(p, "Mother") == "5" or (bm and bm != m) else "birth"
        main = [(local[x], r) for x, r in ((f, frel), (m, mrel)) if x in local]
        bio = []
        if bf and bf != f and bf in local:
            bio.append((local[bf], "birth"))
            if not bm and m in local and mrel == "birth":
                bio.append((local[m], "birth"))
        if bm and bm != m and bm in local:
            bio.append((local[bm], "birth"))
            if not bf and f in local and frel == "birth":
                bio.append((local[f], "birth"))
        for group in (main, bio):
            rep.links += _link_parents(tree, child, group)
    # marriages
    for i, p in pool.items():
        for sp, (date, place) in (p.get("_marriages") or {}).items():
            if i in local and sp in local and i < sp:
                a, b = local[i], local[sp]
                fam = tree.family_of(a, b)
                if fam is None:
                    pa = tree.people[a]
                    fam = tree.add_family(*((a, b) if pa.kin_sex("gender") != "F" else (b, a)))
                    rep.links += 1
                if not fam.married:
                    fam.married = True
                if not fam.marriage.date and date:
                    fam.marriage.date = date
                if not fam.marriage.place and place:
                    fam.marriage.place = place
    return rep, local


def _link_parents(tree, child, group):
    """Add the parents in group [(pid, rel)] to child, as one family when both are new."""
    have = {par for par, *_ in tree.parents(child)}
    new = [(p, r) for p, r in group if p not in have]
    if not new:
        return 0
    if len(group) == 2 and len(new) == 2:
        (p1, r1), (p2, r2) = group
        if tree.people[p1].kin_sex("gender") == "F" and tree.people[p2].kin_sex("gender") != "F":
            (p1, r1), (p2, r2) = (p2, r2), (p1, r1)
        fam = tree.family_of(p1, p2) or tree.add_family(p1, p2)
        link = tree.add_child_link(fam, child)
        link.set_rel(fam.slot_of(p1), r1)
        link.set_rel(fam.slot_of(p2), r2)
        return 2
    if len(group) == 2 and len(new) == 1:
        # one parent already linked: join that parent's family with this one if it has room
        (pn, rn), = new
        other = [p for p, _ in group if p != pn][0]
        for fam, link in tree.families_as_child(child):
            slot = fam.slot_of(other)
            if slot and not fam.partner_at(3 - slot):
                if fam.partner1 == other:
                    fam.partner2 = pn
                else:
                    fam.partner1 = pn
                link.set_rel(fam.slot_of(pn), rn)
                existing = tree.family_of(other, pn)
                if existing is not None and existing is not fam:
                    # the couple already has a family: move the child there
                    l2 = tree.add_child_link(existing, child)
                    l2.set_rel(existing.slot_of(other), link.rel_for(slot))
                    l2.set_rel(existing.slot_of(pn), rn)
                    fam.children.remove(link)
                    if fam.partner1 == pn:
                        fam.partner1 = ""
                    else:
                        fam.partner2 = ""
                    tree._drop_if_empty(fam)
                return 1
        # the known parent's families are all full (e.g. mother + adoptive father):
        # make the couple's own family for this child
        (p1, r1), (p2, r2) = group
        if tree.people[p1].kin_sex("gender") == "F" and tree.people[p2].kin_sex("gender") != "F":
            (p1, r1), (p2, r2) = (p2, r2), (p1, r1)
        fam = tree.family_of(p1, p2) or tree.add_family(p1, p2)
        link = tree.add_child_link(fam, child)
        link.set_rel(fam.slot_of(p1), r1)
        link.set_rel(fam.slot_of(p2), r2)
        return 1
    tree.add_parent(child, new[0][0], new[0][1])
    return 1


FIELDS = [("Given names", lambda lp: lp.birth_name.given, lambda p: wt_names(p)[0].given),
          ("Surname at birth", lambda lp: lp.birth_name.surname, lambda p: wt_names(p)[0].surname),
          ("Later surname", lambda lp: ", ".join(sorted({n.surname for n in lp.names
                                                        if n is not lp.birth_name and n.surname})),
           lambda p: wt_names(p)[1].surname if len(wt_names(p)) > 1 else ""),
          ("Sex at birth", lambda lp: lp.sex, wt_sex),
          ("Birth date", lambda lp: lp.birth.date, lambda p: wt_date(p.get("BirthDate"))),
          ("Birth place", lambda lp: lp.birth.place, lambda p: p.get("BirthLocation") or ""),
          ("Death date", lambda lp: lp.death.date, lambda p: wt_date(p.get("DeathDate"))),
          ("Death place", lambda lp: lp.death.place, lambda p: p.get("DeathLocation") or "")]


def diff(lp, p):
    """[(field label, local value, WikiTree value)] where both have a value and they differ,
    or only WikiTree has one."""
    out = []
    for label, lget, wget in FIELDS:
        a, b = (lget(lp) or "").strip(), (wget(p) or "").strip()
        if label == "Sex at birth" and (b == "U" or a == "I"):
            continue
        if b and a != b and not (label.endswith("date") and a.upper() == b.upper()):
            out.append((label, a, b))
    return out


def apply_field(lp, label, value):
    if not lp.names:
        lp.names.append(Name())
    if label == "Given names":
        lp.birth_name.given = value
    elif label == "Surname at birth":
        lp.birth_name.surname = value
    elif label == "Later surname":
        # an other name (married / aka), never the current name: people stay under their name at birth
        b = lp.birth_name
        if not any(n.surname == value for n in lp.names):
            kind = "married" if lp.sex == "F" and " dit " not in f" {value} " else "aka"
            lp.names.append(Name(b.given, value, kind, suffix=b.suffix))
    elif label == "Sex at birth":
        lp.sex = value
    elif label == "Birth date":
        lp.birth.date = value
    elif label == "Birth place":
        lp.birth.place = value
    elif label == "Death date":
        lp.death.date = value
        lp.deceased = True
    elif label == "Death place":
        lp.death.place = value
        lp.deceased = True


def _fill(lp, p):
    changed = False
    for label, lget, wget in FIELDS:
        a, b = (lget(lp) or "").strip(), (wget(p) or "").strip()
        if not a and b and not label.startswith("Sex"):
            apply_field(lp, label, b)
            changed = True
    if lp.sex == "U" and wt_sex(p) != "U":
        lp.sex = wt_sex(p)
        changed = True
    if not lp.deceased and str(p.get("IsLiving", "")) == "0":
        lp.deceased = True
        changed = True
    return changed


# ---- checking a whole tree against WikiTree (read-only) ---------------------------------------
def _norm(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", " ", t).split()


def _year(d):
    m = re.search(r"\b(\d{3,4})\b", d or "")
    return int(m.group(1)) if m else None


def _approx(d):
    return bool(re.match(r"\s*(ABT|EST|CAL|BEF|AFT|BET|FROM|TO)\b", (d or "").upper()))


def _place_key(pl):
    """'Westbury, Litchfield, Connecticut, USA' -> ['westbury', 'litchfield', 'connecticut']"""
    parts = [" ".join(_norm(x)) for x in (pl or "").split(",")]
    drop = {"usa", "united states", "united states of america", "us", "america"}
    return [x for x in parts if x and x not in drop]


def same_place(a, b):
    """one place is the other with more or less detail ('Lindau, Germany' ~ 'Lindau, Swabia, …')"""
    ka, kb = _place_key(a), _place_key(b)
    if not ka or not kb:
        return False
    return ka[0] == kb[0] or ka[0] in kb or kb[0] in ka or set(ka) <= set(kb) or set(kb) <= set(ka)


def _given_ok(mine, theirs):
    """same first given name, allowing spelling variants (Caroline / Karoline, Katharina / Catharina)"""
    import difflib
    a, b = _norm(mine), _norm(theirs)
    if not (a and b):
        return False
    return a[0] == b[0] or a[0] in b or b[0] in a or difflib.SequenceMatcher(None, a[0], b[0]).ratio() >= 0.8


def _surnames(lp):
    return {" ".join(_norm(n.surname)) for n in lp.names if n.surname and not n.private}


def _life_events(tree, lp):
    """years by which lp must still have been alive: own children's births (−1) and marriages"""
    ys = []
    if tree is None:
        return ys
    for c, *_ in tree.children(lp.id):
        y = _year(tree.people[c].birth.date)
        if y:
            ys.append(y - 1)
    for f in tree.families_as_partner(lp.id):
        y = _year(f.marriage.date)
        if y:
            ys.append(y)
    return ys


def score_candidate(lp, p, tree=None):
    """how well WikiTree profile p fits local person lp (higher is better)"""
    s = 0
    dy = _year(wt_date(p.get("DeathDate")))
    if dy and any(y > dy + 1 for y in _life_events(tree, lp)):
        return -99                       # died before their own child was born or before marrying
    given = " ".join(x for x in (p.get("FirstName"), p.get("MiddleName")) if x)
    if not _given_ok(lp.birth_name.given if not lp.birth_name.private else lp.current_name.given, given):
        return -99
    s += 3
    theirs = {" ".join(_norm(p.get(k) or "")) for k in ("LastNameAtBirth", "LastNameCurrent")} - {""}
    if _surnames(lp) & theirs:
        s += 2
    for mine, key, w in ((lp.birth.date, "BirthDate", 3), (lp.death.date, "DeathDate", 3)):
        a, b = _year(mine), _year(wt_date(p.get(key)))
        if a and b:
            gap = abs(a - b)
            slack = 3 if _approx(mine) else 0
            s += w if gap <= slack else 2 if gap <= 2 + slack else 1 if gap <= 5 + slack else -4
    for mine, key in ((lp.birth.place, "BirthLocation"), (lp.death.place, "DeathLocation")):
        if mine and p.get(key):
            s += 1 if same_place(mine, p[key]) else -2
    if lp.sex in ("M", "F") and wt_sex(p) not in ("U", lp.sex):
        s -= 5
    return s



_TREE_SOURCES = re.compile(r"public member trees?|ancestry (?:family|member) trees?|familysearch (?:family )?tree|"
                           r"family ?search tree|\bgeni\b|geni\.com|myheritage|worldconnect|one ?world ?tree|"
                           r"ancestral file|pedigree resource file|wc\.rootsweb", re.I)   # not freepages.rootsweb: transcriptions


def assess_sources(bio):
    """What a WikiTree biography cites: ('cited' | 'unsourced' | 'none', count, cites other trees?).
    A rough count of citations, not a judgement of their quality."""
    bio = bio or ""
    if re.search(r"\{\{\s*unsourced|\[\[\s*category\s*:\s*unsourced|source will be added", bio, re.I):
        return ("unsourced", 0, False)
    defined = len(re.findall(r"<ref(?:\s+name\s*=\s*[^>/]*)?>", bio, re.I))      # not <ref name=x />
    m = re.search(r"==\s*Sources\s*==(.*)", bio, re.S | re.I)
    tail = m.group(1) if m else ""
    tail = re.split(r"\n==[^=]", tail)[0]
    bullets = [ln for ln in tail.splitlines()
               if ln.strip().startswith("*") and not re.match(r"\*\s*Repository:", ln.strip(), re.I)
               and len(re.sub(r"[*\s]", "", ln)) > 3]
    n = max(defined, len(bullets))
    trees = bool(_TREE_SOURCES.search(tail)) or bool(_TREE_SOURCES.search(" ".join(re.findall(r"<ref[^>]*>(.*?)</ref>", bio, re.S))))
    return ("cited" if n else "none", n, trees)


class CheckResult:
    """What WikiTree says about one person in your tree."""
    LINKED, LIKELY, POSSIBLE, NONE, SKIPPED = "Linked", "Likely match", "Possible match", "Not found", "Skipped"

    def __init__(self, pid, status, key="", desc="", score=0, profile=None, diffs=(), parents=(), note="",
                 sources=None):
        self.pid, self.status, self.key, self.desc, self.score = pid, status, key, desc, score
        self.profile = profile          # full WikiTree profile (with relatives) of the match
        self.diffs = list(diffs)        # [(field, yours, WikiTree)]
        self.parents = list(parents)    # ["WikiTree father: X (you have Y)", …]
        self.note = note
        self.sources = sources          # assess_sources() of the WikiTree profile, or None

    @property
    def url(self):
        return f"https://www.wikitree.com/wiki/{self.key}" if self.key else ""

    def lines(self):
        """what WikiTree says differently, one item per line"""
        return [f"{a} — you: {b or 'nothing'} · WikiTree: {c}" for a, b, c in self.diffs] + self.parents

    def comparison(self, sep="\n"):
        if not self.key:
            return self.note
        return sep.join(self.lines()) if self.lines() else "Agrees"

    def summary(self):
        return self.comparison("; ")

    def sources_text(self):
        if not self.sources:
            return ""
        kind, n, trees = self.sources
        if kind == "unsourced":
            return "Unsourced (marked on WikiTree)"
        if kind == "none":
            return "None listed"
        return f"{n} cited" + (" — some are other family trees" if trees else "")

    @property
    def disagrees(self):
        """WikiTree has something different where you have something (not just extra detail)"""
        def differs(label, mine, theirs):
            if not mine:
                return False                              # they add, you had nothing
            if label.endswith("date") and _year(mine) and _year(theirs):
                gap = abs(_year(mine) - _year(theirs))
                if gap == 0 or (_approx(mine) and gap <= 3):
                    return False                          # same year, or within your "about"
            return True
        return any(differs(*d) for d in self.diffs) or any("you: nobody" not in x for x in self.parents)

    @property
    def adds_only(self):
        return bool(self.key and (self.diffs or self.parents) and not self.disagrees)

    @property
    def sourced(self):
        return bool(self.sources and self.sources[0] == "cited")


def compare_profile(tree, lp, prof):
    """differences worth a look: dates and places that really differ, names, parents"""
    diffs = []
    for label, a, b in diff(lp, prof):
        if label.endswith("place") and a and same_place(a, b):
            continue
        if label.endswith("date") and a and _year(a) == _year(b) and (_approx(a) or len(b) <= len(a)):
            continue                                    # same year, theirs no more exact
        if label in ("Given names", "Surname at birth", "Later surname") and a and \
                _norm(a) == _norm(b):
            continue
        if label == "Sex at birth":
            continue
        if label == "Later surname" and _norm(b) and " ".join(_norm(b)) in _surnames(lp):
            continue                                    # e.g. their married name, which you have
        diffs.append((label, a, b))
    pool = flatten([prof])
    wt_par = {}
    for who in ("Father", "Mother"):
        i = _pid(prof.get(who))
        if i and i in pool:
            wt_par[who] = pool[i]
    mine = {}
    for par, rel, *_ in tree.parents(lp.id):
        if rel in ("birth", "unknown"):
            mine.setdefault("Father" if tree.people[par].sex == "M" else "Mother", tree.people[par])
    notes = []
    for who in ("Father", "Mother"):
        w, m = wt_par.get(who), mine.get(who)
        if w and not w.get("Name"):
            continue
        if w and m:
            wn = " ".join(x for x in (w.get("FirstName"), w.get("LastNameAtBirth")) if x)
            if not (_given_ok(m.birth_name.given, w.get("FirstName") or "") and
                    (_surnames(m) & {" ".join(_norm(w.get(k) or "")) for k in ("LastNameAtBirth", "LastNameCurrent")})):
                notes.append(f"{who} — you: {m.display()} · WikiTree: {wn} ({w.get('Name')})")
        elif w:
            notes.append(f"{who} — you: nobody · WikiTree: {describe(w)}")
    return diffs, notes


def maybe_living(tree, lp, this_year=2026):
    """probably_living, but someone with no dates whose child or parent was born long ago is not"""
    if not lp.probably_living(this_year):
        return False
    if _year(lp.birth.date):
        return True
    kids = [_year(tree.people[c].birth.date) for c, *_ in tree.children(lp.id)]
    pars = [_year(tree.people[x].birth.date) for x, *_ in tree.parents(lp.id)]
    return not (any(y and this_year - y >= 100 for y in kids) or any(y and this_year - y >= 130 for y in pars))


def check_person(api, tree, lp):
    """Find lp on WikiTree and compare.  Read-only: never changes the tree."""
    if maybe_living(tree, lp):
        return CheckResult(lp.id, CheckResult.SKIPPED, note="may be living")
    if lp.birth_name.private:
        return CheckResult(lp.id, CheckResult.SKIPPED, note="private name")
    if lp.wikitree_id:
        prof = api.profile(lp.wikitree_id, relatives=True, bio=True)
        d, n = compare_profile(tree, lp, prof)
        return CheckResult(lp.id, CheckResult.LINKED, prof["Name"], describe(prof), 99, prof, d, n,
                           sources=assess_sources(prof.get("bio")))
    bn = lp.birth_name
    given = (bn.given or "").split(" ")[0]
    if not given or not bn.surname:
        return CheckResult(lp.id, CheckResult.SKIPPED, note="needs a first and last name")
    params = dict(FirstName=given, LastName=bn.surname, limit=8, fields=PERSON_FIELDS)
    by, dy = _year(lp.birth.date), _year(lp.death.date)
    if by:
        params.update(BirthDate=str(by), dateSpread=5 if _approx(lp.birth.date) else 2)
    elif dy:
        params.update(DeathDate=str(dy), dateSpread=5 if _approx(lp.death.date) else 2)
    res = api.call("searchPerson", **params)
    cands = [m for m in (res.get("matches") or []) if m.get("Name")]
    hidden = len(res.get("matches") or []) - len(cands)
    scored = sorted(((score_candidate(lp, c, tree), c) for c in cands), key=lambda x: -x[0])
    scored = [x for x in scored if x[0] > 0]
    if not scored:
        note = "no public profile" + (f" ({hidden} private)" if hidden else "")
        return CheckResult(lp.id, CheckResult.NONE, note=note)
    best_s, best = scored[0]
    margin = best_s - (scored[1][0] if len(scored) > 1 else 0)
    dated = bool(by or dy)
    status = CheckResult.LIKELY if (dated and best_s >= 8 and margin >= 2) else CheckResult.POSSIBLE
    prof = api.profile(best["Name"], relatives=True, bio=True)
    d, n = compare_profile(tree, lp, prof)
    note = "" if len(scored) == 1 else f"{len(scored) - 1} other candidate(s)"
    return CheckResult(lp.id, status, prof["Name"], describe(prof), best_s, prof, d, n, note,
                       sources=assess_sources(prof.get("bio")))


def check_order(tree):
    """everyone worth checking, oldest first (they are the likeliest to be on WikiTree)"""
    ppl = [p for p in tree.people.values()]
    return sorted(ppl, key=lambda p: (_year(p.birth.date) or _year(p.death.date) or 9999, p.display()))


# ---- bringing in matches the user has confirmed ------------------------------------------------
def fill_preview(lp, prof):
    """[(field, WikiTree value)] that accepting this match would fill in: only fields that are
    empty in your tree.  Nothing you have is replaced."""
    out = []
    for label, lget, wget in FIELDS:
        a, b = (lget(lp) or "").strip(), (wget(prof) or "").strip()
        if not a and b and not label.startswith("Sex"):
            out.append((label, b))
    if lp.sex == "U" and wt_sex(prof) != "U":
        out.append(("Sex at birth", {"M": "Male", "F": "Female"}[wt_sex(prof)]))
    if not lp.is_dead() and str(prof.get("IsLiving", "")) == "0" and not any(x[0].startswith("Death") for x in out):
        out.append(("Has died", "yes"))
    return out


def accept_match(tree, lp, prof):
    """Link lp to this WikiTree profile and fill lp's empty fields from it.  Only this one person:
    the profile's parents, spouses and children are NOT added (a wrong match must not bring in a
    family).  Returns the fields filled."""
    other = tree.by_wikitree(prof["Name"])
    if other is not None and other.id != lp.id:
        raise WikiTreeError(f"{prof['Name']} is already linked to {other.display()}.")
    filled = fill_preview(lp, prof)
    _fill(lp, prof)
    lp.wikitree_id = prof["Name"]
    return filled


_RELATIVE_KEYS = ("Parents", "Spouses", "Children", "Siblings")


def _own(prof):
    """the profile without its nested relatives: bringing it in can add only this person"""
    return {k: v for k, v in prof.items() if k not in _RELATIVE_KEYS}


def missing_parents(tree, lp, prof):
    """[(\"Father\"/\"Mother\", WikiTree person dict, local person or None)] for each parent named on
    lp's WikiTree profile.  local = someone already in the tree who is that parent (linked by
    WikiTree ID, or lp's own parent of that sex with a matching first name), else None (new)."""
    pool = flatten([prof])
    mine = {}
    for par, rel, *_ in tree.parents(lp.id):
        mine.setdefault("Father" if tree.people[par].sex == "M" else "Mother", tree.people[par])
    out = []
    for who in ("Father", "Mother"):
        i = _pid(prof.get(who))
        wp = pool.get(i) if i else None
        if not wp or not wp.get("Name"):
            continue
        local = tree.by_wikitree(wp["Name"])
        have = mine.get(who)
        if local is None and have is not None and _given_ok(have.birth_name.given, wp.get("FirstName") or ""):
            local = have
        if have is not None and local is not have:
            continue                      # you have a different parent there: never add a second
        out.append((who, wp, local))
    return out


def add_parents(tree, lp, prof, parent_profs):
    """Add WikiTree parents (full profiles, fetched separately) as lp's birth parents.  Only those
    people are added: no grandparents, spouses or siblings.  Returns the ImportReport."""
    pool = [_own(prof)] + [_own(pp) for pp in parent_profs]
    pool[0]["Father"] = prof.get("Father") if any(_pid(pp.get("Id")) == _pid(prof.get("Father")) for pp in parent_profs) else 0
    pool[0]["Mother"] = prof.get("Mother") if any(_pid(pp.get("Id")) == _pid(prof.get("Mother")) for pp in parent_profs) else 0
    for who in ("Father", "Mother"):                # keep a parent you already have in the link
        par = next((tree.people[x] for x, *_ in tree.parents(lp.id)
                    if (tree.people[x].sex == "M") == (who == "Father") and tree.people[x].wikitree_id), None)
        if par is not None and not pool[0][who]:
            pid = _pid(prof.get(who))
            if pid:
                pool[0][who] = pid
                pool.append({"Id": pid, "Name": par.wikitree_id})
    rep, _local = import_into(tree, pool, {prof["Name"]: lp.id})
    return rep
