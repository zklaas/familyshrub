"""Read and write GEDCOM 5.5.1 for FamilyShrub (Qt-free, standard library only).

How the parent relations are written, so other programs understand as much as
they can:

* FAMC.PEDI on the child (standard 5.5.1: birth / adopted / foster / sealing)
  holds the relation for the family as a whole.
* _FREL / _MREL under FAM.CHIL hold the relation to each partner separately
  (the convention used by Family Tree Maker, Legacy, RootsMagic and Gramps:
  Birth, Adopted, Stepchild, Foster, Guardian, Sealing, Unknown).  _FREL is
  the HUSB partner, _MREL the WIFE partner.
* An ADOP event on the child (standard 5.5.1) with FAMC @F@ and ADOP HUSB /
  WIFE / BOTH says which partner(s) adopted, with the adoption date.

Anything FamilyShrub does not edit (sources, media, other events, other
programs' own tags) is kept and written back unchanged.
"""
import datetime
import os
import re

from shrub_model import (Tree, Person, Family, Name, Event, ChildLink, NAME_TYPES, NameChange)

FREL_OUT = {"birth": "Birth", "adopted": "Adopted", "step": "Stepchild", "foster": "Foster",
            "guardian": "Guardian", "sealing": "Sealing", "unknown": "Unknown"}


def rel_in(text):
    t = (text or "").strip().lower()
    if t in ("birth", "natural", "biological", "bio", "born"):
        return "birth"
    if t.startswith("adopt"):
        return "adopted"
    if t.startswith("step"):
        return "step"
    if t.startswith("foster"):
        return "foster"
    if t in ("guardian", "sponsored", "legal guardian", "ward"):
        return "guardian"
    if t.startswith("seal"):
        return "sealing"
    return "unknown"


class Node:
    __slots__ = ("tag", "value", "xref", "children")

    def __init__(self, tag, value="", xref="", children=None):
        self.tag, self.value, self.xref = tag, value, xref
        self.children = children if children is not None else []

    def first(self, tag):
        for c in self.children:
            if c.tag == tag:
                return c
        return None

    def val(self, tag, default=""):
        c = self.first(tag)
        return c.value if c else default

    def text(self):
        """value with CONT/CONC folded in"""
        out = self.value
        for c in self.children:
            if c.tag == "CONT":
                out += "\n" + c.value
            elif c.tag == "CONC":
                out += c.value
        return out

    def __repr__(self):
        return f"Node({self.tag!r}, {self.value!r}, {self.xref!r}, {len(self.children)} kids)"


LINE = re.compile(r"\s*(\d+)\s+(?:(@[^@]+@)\s+)?(\S+)(?: (.*))?$")


PTR = re.compile(r"@[^@\s]+@")


def _unesc(v):
    """undo GEDCOM '@@' escaping in a text value; a bare pointer (@I1@) is left alone"""
    return v if PTR.fullmatch(v) else v.replace("@@", "@")


def parse_nodes(text):
    roots, stack = [], []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        m = LINE.match(raw)
        if not m:
            continue                           # garbage line: skip it
        lev = int(m.group(1))
        node = Node(m.group(3).upper(), _unesc(m.group(4) or ""), (m.group(2) or "").strip("@"))
        while stack and stack[-1][0] >= lev:
            stack.pop()
        if lev == 0 or not stack:
            roots.append(node)
        else:
            stack[-1][1].children.append(node)
        stack.append((lev, node))
    return roots


def _office_text(data):
    """GEDCOM text pasted into a Word (.docx) or LibreOffice (.odt) document: one line per paragraph."""
    import io
    import zipfile
    from xml.etree import ElementTree as ET
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if "word/document.xml" in names:
            W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            root = ET.fromstring(z.read("word/document.xml"))
            lines = []
            for p in root.iter(W + "p"):
                buf = ""
                for el in p.iter():
                    if el.tag == W + "t":
                        buf += el.text or ""
                    elif el.tag in (W + "br", W + "cr"):
                        buf += "\n"
                    elif el.tag == W + "tab":
                        buf += " "
                lines.append(buf)
            return "\n".join(lines)
        if "content.xml" in names:
            T = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
            root = ET.fromstring(z.read("content.xml"))
            lines = []
            for p in root.iter():
                if p.tag in (T + "p", T + "h"):
                    buf = ""
                    for el in p.iter():
                        if el.tag == T + "line-break":
                            buf += "\n"
                        elif el.tag == T + "s":
                            buf += " " * int(el.get(T + "c", "1"))
                        if el is not p and el.tail and el.tag in (T + "span", T + "line-break", T + "s", T + "a", T + "tab"):
                            pass
                    lines.append("".join(p.itertext()))
            return "\n".join(lines)
    raise ValueError("not a Word or LibreOffice document")


def read_text(path):
    data = open(path, "rb").read()
    if data[:2] == b"PK":                       # .docx / .odt holding GEDCOM text
        return _office_text(data).replace("\u00a0", " ")
    for enc in ("utf-8-sig", "utf-16"):
        try:
            if enc == "utf-16" and not data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                continue
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("cp1252", errors="replace")


# ---- reading -------------------------------------------------------------------------------
def _event(node):
    return Event(node.val("DATE"), node.val("PLAC")) if node else Event()


def _xref(v):
    return v.strip().strip("@")


def load(path):
    return loads(read_text(path))


def loads(text):
    tree = Tree()
    tree.outside_children = {}  # family id -> CHIL ids that are not in this file
    roots = parse_nodes(text)
    famc_pedi = {}          # (child, fam) -> pedi relation
    adop = {}               # (child, fam) -> (who: HUSB/WIFE/BOTH, date, note)
    for r in roots:
        if r.tag == "HEAD":
            for c in r.children:
                if c.tag == "_HOME":
                    tree.home = _xref(c.value)
                elif c.tag not in ("SOUR", "GEDC", "CHAR", "DATE", "SUBM", "FILE", "DEST"):
                    tree.header_extra.append(c)
        elif r.tag == "INDI":
            p = Person(r.xref)
            for c in r.children:
                if c.tag == "NAME":
                    given, surname = _split_name(c.value)
                    quoted = ""
                    m_q = re.search(r'\s*["“]([^"”]+)["”]', given)      # Peter Joseph "Pete"
                    if m_q:
                        quoted = m_q.group(1).strip()
                        given = (given[:m_q.start()] + given[m_q.end():]).strip()
                    g_tag = c.val("GIVN")
                    if g_tag and re.search(r'["“]', g_tag):
                        g_tag = re.sub(r'\s*["“][^"”]+["”]', "", g_tag).strip()
                    nm = Name(g_tag or given, c.val("SURN", surname) or surname,
                              _name_type(c.val("TYPE")), c.val("NICK") or quoted, c.val("NSFX"))
                    p.names.append(nm)
                    nm_index = len(p.names) - 1
                    nm.private = c.val("_PRIVATE").strip().upper() in ("Y", "YES")
                    for x in c.children:
                        if x.tag == "_MARNM" and x.value.strip():          # married surname (Ancestry, Gramps…)
                            p.names.append(Name(nm.given, x.value.strip(), "married"))
                        elif x.tag in ("_ALIA", "_AKA") and x.value.strip():
                            v = x.value.strip()
                            # "Given /Surname/" is GEDCOM form; otherwise "/" or ";" separate several names
                            alts = [v] if v.count("/") == 2 and re.search(r"/[^/]+/", v) else re.split(r"\s*[/;]\s*", v)
                            for alt in filter(None, alts):
                                if alt.count("/") == 2:
                                    g2, s2 = _split_name(alt)
                                else:
                                    g2, s2 = " ".join(alt.split()[:-1]), alt.split()[-1]
                                if not any(n.full() == f"{g2} {s2}".strip() for n in p.names):
                                    p.names.append(Name(g2, s2, "aka"))
                    kept = [x for x in c.children if x.tag not in ("GIVN", "SURN", "TYPE", "NICK", "NSFX",
                                                                   "_MARNM", "_ALIA", "_AKA", "_PRIVATE")]
                    if kept:
                        p.extra.append(Node("_NAMEX", str(nm_index), children=kept))
                elif c.tag == "SEX":
                    v = c.value.strip().upper()[:1]
                    p.sex = v if v in ("M", "F") else p.sex if p.sex == "I" else "U"
                elif c.tag == "FACT" and c.val("TYPE").strip().lower() in FACT_TYPES:
                    kind = FACT_TYPES[c.val("TYPE").strip().lower()]
                    if kind == "gender":
                        p.gender = c.value.strip()
                    elif kind == "pronouns":
                        p.pronouns = c.value.strip()
                    elif c.value.strip().lower() == "intersex":
                        p.sex = "I"
                elif c.tag == "BIRT" and p.birth.empty():
                    p.birth = _event(c)
                    _keep_rest(p, c, ("DATE", "PLAC"))
                elif c.tag == "DEAT" and p.death.empty() and not p.deceased:
                    p.death = _event(c)
                    p.deceased = True
                    _keep_rest(p, c, ("DATE", "PLAC"))
                elif c.tag == "EVEN" and re.sub(r"[^a-z]", "", c.val("TYPE").lower()) in ("namechange", "namechanged"):
                    nc_note = c.first("NOTE")
                    p.name_changes.append(NameChange(
                        c.val("DATE"), c.val("PLAC"), c.val("CAUS"),
                        nc_note.text() if nc_note is not None and not nc_note.value.startswith("@") else "",
                        [x for x in c.children if x.tag not in ("TYPE", "DATE", "PLAC", "CAUS")
                         and not (x is nc_note and not nc_note.value.startswith("@"))]))
                elif c.tag == "NOTE" and not c.value.startswith("@"):
                    p.note = (p.note + "\n\n" + c.text()).strip()
                elif c.tag == "REFN" and c.val("TYPE").lower() == "wikitree":
                    p.wikitree_id = c.value.strip()
                elif c.tag == "_WIKITREE":
                    p.wikitree_id = c.value.strip()
                elif c.tag == "FAMC":
                    famc_pedi[(p.id, _xref(c.value))] = rel_in(c.val("PEDI")) if c.first("PEDI") else ""
                elif c.tag == "FAMS":
                    pass                                   # rebuilt from FAM records
                elif c.tag == "ADOP" and c.first("FAMC"):
                    fc = c.first("FAMC")
                    adop[(p.id, _xref(fc.value))] = (fc.val("ADOP", "BOTH").upper(), c.val("DATE"),
                                                     c.val("NOTE"))
                elif c.tag == "CHAN" or (c.tag == "WWW" and "wikitree.com" in c.value):
                    pass                                   # rewritten on save
                else:
                    p.extra.append(c)
            _resolve_names(p)
            tree.people[p.id] = p
        elif r.tag == "FAM":
            f = Family(r.xref)
            for c in r.children:
                if c.tag == "HUSB":
                    f.partner1 = _xref(c.value)
                elif c.tag == "WIFE":
                    f.partner2 = _xref(c.value)
                elif c.tag == "CHIL":
                    l = ChildLink(_xref(c.value), "", "")
                    if c.first("PEDI") and not (c.first("_FREL") or c.first("_MREL")):
                        l.rel1 = l.rel2 = rel_in(c.val("PEDI"))      # non-standard, but seen in the wild
                    if c.first("_FREL"):
                        l.rel1 = rel_in(c.val("_FREL"))
                    if c.first("_MREL"):
                        l.rel2 = rel_in(c.val("_MREL"))
                    if c.first("_DATE"):
                        l.date = c.val("_DATE")
                    f.children.append(l)
                elif c.tag == "MARR":
                    f.married = True
                    f.marriage = _event(c)
                    _keep_rest(f, c, ("DATE", "PLAC"))       # sources, notes, TYPE… kept
                elif c.tag == "DIV":
                    f.divorced = True
                    f.divorce = _event(c)
                    _keep_rest(f, c, ("DATE", "PLAC"))
                elif c.tag == "NOTE" and not c.value.startswith("@"):
                    f.note = (f.note + "\n\n" + c.text()).strip()
                elif c.tag == "CHAN":
                    pass
                else:
                    f.extra.append(c)
            tree.families[f.id] = f
        elif r.tag == "SUBM":
            tree.submitter = tree.submitter or r.val("NAME")
            tree.records_extra.append(r)
        elif r.tag == "TRLR":
            pass
        else:
            tree.records_extra.append(r)
    # A child whose record points to a family (FAMC) that does not list them as CHIL still
    # belongs to it (some programs and hand-made files write only one side of the link).
    for (child, fid) in list(famc_pedi) + [k for k in adop if k not in famc_pedi]:
        f = tree.families.get(fid)
        if f is not None and child in tree.people and f.link(child) is None:
            f.children.append(ChildLink(child, "", ""))
    # Resolve each child's relations: per-parent tags first, then PEDI, then ADOP, else birth.
    for f in tree.families.values():
        for l in f.children:
            pedi = famc_pedi.get((l.child, f.id), "")
            a = adop.get((l.child, f.id))
            for slot in (1, 2):
                if l.rel_for(slot):
                    continue
                rel = pedi or "birth"
                if a:
                    who = a[0]
                    if who == "BOTH" or (who == "HUSB" and slot == 1) or (who == "WIFE" and slot == 2):
                        rel = "adopted"
                    elif rel == "adopted":
                        rel = "birth"          # PEDI adopted for the family, but ADOP names the other partner
                l.set_rel(slot, rel)
            if a:
                l.date = l.date or a[1]
                l.note = l.note or a[2]
    # drop links to people who are not in the file
    for f in tree.families.values():
        gone = [l.child for l in f.children if l.child not in tree.people]
        if gone:                    # kept so a merge can tell "children from an earlier fragment"
            tree.outside_children[f.id] = gone
        f.children = [l for l in f.children if l.child in tree.people]
        if f.partner1 and f.partner1 not in tree.people:
            f.partner1 = ""
        if f.partner2 and f.partner2 not in tree.people:
            f.partner2 = ""
    if tree.home not in tree.people:
        tree.home = next(iter(tree.people), "")
    return tree


def _keep_rest(p, ev_node, used):
    rest = [x for x in ev_node.children if x.tag not in used]
    if rest:
        p.extra.append(Node("_EVX", ev_node.tag, children=rest))


def _split_name(v):
    m = re.match(r"\s*([^/]*?)\s*/([^/]*)/\s*(.*)$", v)
    if m:
        return (m.group(1) + (" " + m.group(3) if m.group(3) else "")).strip(), m.group(2).strip()
    return v.strip(), ""


FACT_TYPES = {"gender identity": "gender", "gender": "gender", "pronouns": "pronouns",
              "sex at birth": "sex", "sex assigned at birth": "sex"}


def _name_type(t):
    t = (t or "").strip().lower()
    if not t:
        return ""                     # decided by _resolve_names
    if t == "maiden":
        return "birth"
    if t.startswith("adopt"):
        return "adoptive"
    return t


def _resolve_names(p):
    """Untyped NAMEs: the first is the current name when another NAME is typed 'birth'
    (or 'maiden'), otherwise it is the name at birth; further untyped names are 'aka'."""
    has_birth = any(n.type == "birth" for n in p.names)
    has_current = any(n.type == "current" for n in p.names)
    for n in p.names:
        if n.type:
            continue
        if not has_birth:
            n.type, has_birth = "birth", True
        elif not has_current:
            n.type, has_current = "current", True
        else:
            n.type = "aka"


# ---- writing -------------------------------------------------------------------------------
def _esc(v):
    # '@' in a value must be doubled (GEDCOM 5.5.1) unless it is a pointer
    return v.replace("@", "@@")


class _Out:
    def __init__(self):
        self.lines = []

    def add(self, lev, tag, value="", xref=""):
        head = f"{lev} @{xref}@ {tag}" if xref else f"{lev} {tag}"
        self.lines.append(head + (" " + value if value != "" else ""))

    def text(self, lev, tag, value):
        """write a value that may hold newlines / be long (CONT / CONC)"""
        parts = (value or "").split("\n")
        first = True
        for part in parts:
            chunks = [part[i:i + 200] for i in range(0, len(part), 200)] or [""]
            for k, ch in enumerate(chunks):
                if first:
                    self.add(lev, tag, _esc(ch))
                    first = False
                else:
                    self.add(lev + 1, "CONT" if k == 0 else "CONC", _esc(ch))

    def node(self, lev, n):
        self.add(lev, n.tag, n.value if PTR.fullmatch(n.value) else _esc(n.value), n.xref)
        for c in n.children:
            self.node(lev + 1, c)


def _ptr(x):
    return f"@{x}@"


def dumps(tree, privatize_living=False, program_version="1.0", hide_private=False, keep=()):
    """hide_private: leave out names marked private (for sharing and on-screen views);
    keep: ids written in full even when privatize_living would hide them"""
    o = _Out()
    now = datetime.datetime.now()
    o.add(0, "HEAD")
    o.add(1, "SOUR", "FAMILYSHRUB")
    o.add(2, "NAME", "FamilyShrub")
    o.add(2, "VERS", program_version)
    o.add(1, "DATE", now.strftime("%d %b %Y").upper())
    o.add(2, "TIME", now.strftime("%H:%M:%S"))
    o.add(1, "SUBM", "@SUBM1@")
    o.add(1, "GEDC")
    o.add(2, "VERS", "5.5.1")
    o.add(2, "FORM", "LINEAGE-LINKED")
    o.add(1, "CHAR", "UTF-8")
    if tree.home:
        o.add(1, "_HOME", _ptr(tree.home))
    for n in tree.header_extra:
        o.node(1, n)
    hidden = {p.id for p in tree.people.values()
              if privatize_living and p.probably_living() and p.id not in keep}
    fams_of = {}
    for f in tree.families.values():
        for pid in f.partners():
            fams_of.setdefault(pid, []).append(f.id)
    famc_of = {}
    for f in tree.families.values():
        for l in f.children:
            famc_of.setdefault(l.child, []).append((f, l))
    for pid in sorted(tree.people, key=_idkey):
        p = tree.people[pid]
        o.add(0, "INDI", xref=pid)
        if pid in hidden:
            o.add(1, "NAME", f"Living /{p.name.surname}/")
            o.add(1, "SEX", p.sex if p.sex in ("M", "F") else "U")
            for f, l in famc_of.get(pid, []):
                _write_famc(o, f, l)
            for fid in fams_of.get(pid, []):
                o.add(1, "FAMS", _ptr(fid))
            continue
        name_extras, ev_extras = {}, {}       # several holders for one name / event: all are written
        for n in p.extra:
            if n.tag in ("_NAMEX", "_EVX"):
                (name_extras if n.tag == "_NAMEX" else ev_extras).setdefault(n.value, []).extend(n.children)
        # preferred (current) name first, untyped; the name at birth next with TYPE birth
        order = list(enumerate(p.names or [Name()]))
        cur = [x for x in order if x[1].type == "current"][:1]
        order = cur + [x for x in order if x not in cur]
        if hide_private and any(not nm.private for _, nm in order):
            order = [x for x in order if not x[1].private]
        for pos, (k, nm) in enumerate(order):
            o.add(1, "NAME", f"{_esc(nm.given)} /{_esc(nm.surname)}/" + (f" {_esc(nm.suffix)}" if nm.suffix else ""))
            if nm.given:
                o.add(2, "GIVN", _esc(nm.given))
            if nm.surname:
                o.add(2, "SURN", _esc(nm.surname))
            if nm.suffix:
                o.add(2, "NSFX", _esc(nm.suffix))
            if nm.nickname:
                o.add(2, "NICK", _esc(nm.nickname))
            if nm.type and not (pos == 0 and nm.type in ("birth", "current")):
                o.add(2, "TYPE", nm.type)
            if nm.private:
                o.add(2, "_PRIVATE", "Y")
            for c in name_extras.get(str(k), []):
                o.node(2, c)
        o.add(1, "SEX", p.sex if p.sex in ("M", "F") else "U")
        if p.sex == "I":
            o.add(1, "FACT", "Intersex")
            o.add(2, "TYPE", "Sex at birth")
        if p.gender:
            o.add(1, "FACT", _esc(p.gender))
            o.add(2, "TYPE", "Gender identity")
        if p.pronouns:
            o.add(1, "FACT", _esc(p.pronouns))
            o.add(2, "TYPE", "Pronouns")
        for tag, ev, flag in (("BIRT", p.birth, False), ("DEAT", p.death, p.deceased)):
            if ev.empty() and not flag and tag not in ev_extras:
                continue
            o.add(1, tag, "" if (ev.date or ev.place or tag in ev_extras) else "Y")
            if ev.date:
                o.add(2, "DATE", _esc(ev.date))
            if ev.place:
                o.add(2, "PLAC", _esc(ev.place))
            for c in ev_extras.get(tag, []):
                o.node(2, c)
        for nc in p.name_changes:
            if nc.empty():
                continue
            o.add(1, "EVEN")
            o.add(2, "TYPE", "Name change")
            if nc.date:
                o.add(2, "DATE", _esc(nc.date))
            if nc.place:
                o.add(2, "PLAC", _esc(nc.place))
            if nc.reason:
                o.add(2, "CAUS", _esc(nc.reason))
            if nc.note:
                o.text(2, "NOTE", nc.note)
            for c in nc.extra:
                o.node(2, c)
        for f, l in famc_of.get(pid, []):
            _write_famc(o, f, l)
            who = [s for s in (1, 2) if f.partner_at(s) and l.rel_for(s) == "adopted"]
            if who:
                o.add(1, "ADOP")
                if l.date:
                    o.add(2, "DATE", _esc(l.date))
                o.add(2, "FAMC", _ptr(f.id))
                o.add(3, "ADOP", "BOTH" if len(who) == 2 else "HUSB" if who == [1] else "WIFE")
                if l.note:
                    o.text(2, "NOTE", l.note)
        for fid in fams_of.get(pid, []):
            o.add(1, "FAMS", _ptr(fid))
        if p.wikitree_id:
            o.add(1, "REFN", _esc(p.wikitree_id))
            o.add(2, "TYPE", "WikiTree")
        if p.note:
            o.text(1, "NOTE", p.note)
        for c in p.extra:
            if c.tag not in ("_NAMEX", "_EVX"):
                o.node(1, c)
    for fid in sorted(tree.families, key=_idkey):
        f = tree.families[fid]
        o.add(0, "FAM", xref=fid)
        if f.partner1:
            o.add(1, "HUSB", _ptr(f.partner1))
        if f.partner2:
            o.add(1, "WIFE", _ptr(f.partner2))
        private = privatize_living and any(x in hidden for x in f.partners())
        fev = {}
        for n in f.extra:
            if n.tag == "_EVX":
                fev.setdefault(n.value, []).extend(n.children)
        for tag, flag, ev in (("MARR", f.married, f.marriage), ("DIV", f.divorced, f.divorce)):
            if not flag:
                continue
            if private or (ev.empty() and not fev.get(tag)):
                o.add(1, tag, "Y")
            else:
                o.add(1, tag)
                if ev.date:
                    o.add(2, "DATE", _esc(ev.date))
                if ev.place:
                    o.add(2, "PLAC", _esc(ev.place))
                for c in fev.get(tag, []):
                    o.node(2, c)
        for l in f.children:
            o.add(1, "CHIL", _ptr(l.child))
            if l.rel1 != "birth" or l.rel2 != "birth":
                if f.partner1:
                    o.add(2, "_FREL", FREL_OUT[l.rel1])
                if f.partner2:
                    o.add(2, "_MREL", FREL_OUT[l.rel2])
            if l.date and not any(l.rel_for(s) == "adopted" for s in (1, 2)):
                o.add(2, "_DATE", _esc(l.date))         # placement date for step/foster links
        if f.note and not private:
            o.text(1, "NOTE", f.note)
        for c in f.extra:
            if c.tag != "_EVX":
                o.node(1, c)
    wrote_subm = False
    for r in tree.records_extra:
        if r.tag == "SUBM" and r.xref == "SUBM1":
            wrote_subm = True
        o.node(0, r)
    if not wrote_subm:
        o.add(0, "SUBM", xref="SUBM1")
        o.add(1, "NAME", _esc(tree.submitter or "Unknown"))
    o.add(0, "TRLR")
    return "\n".join(o.lines) + "\n"


def _write_famc(o, f, l):
    o.add(1, "FAMC", _ptr(f.id))
    rels = {l.rel_for(s) for s in (1, 2) if f.partner_at(s)} or {l.rel1}
    # One standard word for the family as a whole; step / guardian / unknown have no
    # standard PEDI value, so those are only in FAM.CHIL _FREL/_MREL.
    for r in ("adopted", "foster", "sealing"):
        if r in rels:
            o.add(2, "PEDI", r)
            return


def _idkey(x):
    m = re.match(r"([A-Za-z]*)(\d*)", x)
    return (m.group(1), int(m.group(2) or 0), x)


def save(tree, path, **kw):
    """Write atomically, keeping the previous version as <file>.bak"""
    text = dumps(tree, **kw)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    if os.path.exists(path):
        try:
            os.replace(path, path + ".bak")
        except OSError:
            pass
    os.replace(tmp, path)


def record_text(tree, pid, hide_private=True):
    """The GEDCOM lines for one person and the families they are in (for the 'GEDCOM' view)."""
    full = dumps(tree, hide_private=hide_private)
    blocks, cur = [], []
    for line in full.splitlines():
        if line.startswith("0 "):
            if cur:
                blocks.append(cur)
            cur = [line]
        else:
            cur.append(line)
    if cur:
        blocks.append(cur)
    fids = {f.id for f in tree.families.values()
            if pid in f.partners() or f.link(pid)}
    want = {f"0 @{pid}@ INDI"} | {f"0 @{x}@ FAM" for x in fids}
    return "\n".join("\n".join(b) for b in blocks if b[0] in want)


# ---- adding another file's people to a tree -------------------------------------------------
def _norm(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", "", t).strip()


def _score(sp, dp):
    """How strongly two people look the same: 0 = not a candidate; 1 = shared first and last
    name only; 2+ = a full name in common (initials allowed) and/or exact dates in common."""
    from shrub_model import year_of, _expands
    sg = {_norm(t) for n in sp.names for t in n.given.split()[:1]}
    dg = {_norm(t) for n in dp.names for t in n.given.split()[:1]}
    ss = {_norm(n.surname) for n in sp.names if n.surname}
    ds = {_norm(n.surname) for n in dp.names if n.surname}
    if not sg & dg:
        return 0
    if not ss & ds:
        # a woman known only by her first and married names in one file and her maiden name in
        # the other: a weak candidate, made strong only by family context (her matched husband)
        if not (sp.birth_name.surname and dp.birth_name.surname):
            return 1
        return 0
    if sp.sex in "MF" and dp.sex in "MF" and sp.sex != dp.sex:
        return 0
    from shrub_model import dates_conflict
    from shrub_model import off_by_a_year
    for a, b in ((sp.birth.date, dp.birth.date), (sp.death.date, dp.death.date)):
        if dates_conflict(a, b) and not off_by_a_year(a, b):
            return 0
    sfx = lambda p: {_norm(n.suffix) for n in p.names if n.suffix}
    if sfx(sp) and sfx(dp) and not (sfx(sp) & sfx(dp)):
        return 0                                            # Sr. is not Jr.
    score = 1
    if any(_norm(n.surname) == _norm(m.surname) and (_expands(n.given, m.given) or _prefix(n.given, m.given))
           for n in sp.names for m in dp.names):
        score += 1
    if any(_norm(n.full()) == _norm(m.full()) for n in sp.names for m in dp.names):
        score += 1                                          # identical, not just initials
    for a, b in ((sp.birth.date, dp.birth.date), (sp.death.date, dp.death.date)):
        if a and b and a.upper() == b.upper() and not re.fullmatch(r"\d{3,4}", a):
            score += 2                                      # same exact date
    return score


def _prefix(a, b):
    """'Oswin' / 'Oswin Eugene': one given name is the first word(s) of the other"""
    x, y = _norm(a).split(), _norm(b).split()
    if not x or not y or x == y:
        return False
    short, long_ = (x, y) if len(x) < len(y) else (y, x)
    return long_[:len(short)] == short


def suggest_matches(dest, src):
    """{src person id: [dest person ids, best first]} for people in src who may already be in dest."""
    out = {}
    for sid, sp in src.people.items():
        scored = sorted(((_score(sp, dp), did) for did, dp in dest.people.items()), reverse=True)
        cands = [did for s, did in scored if s > 0]
        if cands:
            out[sid] = cands
    return out


def confident_matches(dest, src, _known=None):
    """{src id: dest id} only where the best candidate is strong (score 2+) and clearly ahead,
    and no other src person claims the same dest person.  A second pass uses family context:
    a candidate who is the partner / parent / child of someone already matched counts more
    (so the father Gustav, married to the matched Greta, beats his son Gustav)."""
    if _known is None:                       # repeat until the matches stop changing
        known = {}
        for _ in range(6):
            nxt = confident_matches(dest, src, _known=known)
            if nxt == known:
                break
            known = nxt
        return known
    known = _known

    def context(sid, did):
        bonus = 0
        for f in src.families.values():
            if f.slot_of(sid):                                   # sid's partner, sid's children
                o = f.other(sid)
                if o in known and any(x == known[o] for x, _ in dest.partners(did)):
                    bonus += 2
                for l in f.children:
                    if l.child in known and any(p == did for p, *_ in dest.parents(known[l.child])):
                        bonus += 1
            if f.link(sid):                                      # sid's parents
                for par in f.partners():
                    if par in known and any(p == known[par] for p, *_ in dest.parents(did)):
                        bonus += 1
        return bonus
    best = {}
    for sid, sp in src.people.items():
        scored = sorted(((_score(sp, dp) + (context(sid, did) if _score(sp, dp) else 0), did)
                         for did, dp in dest.people.items()), reverse=True)
        if scored and scored[0][0] >= 2 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
            best[sid] = (scored[0][1], scored[0][0])
    claims = {}
    for sid, (did, sc) in best.items():
        claims.setdefault(did, []).append((sc, sid))
    out = {}
    for did, cl in claims.items():
        cl.sort(reverse=True)
        if len(cl) == 1 or cl[0][0] > cl[1][0]:          # the strongest claim wins; a tie = ask
            out[cl[0][1]] = did
    return out


def _walk(nodes):
    for n in nodes:
        yield n
        yield from _walk(n.children)


def merge_into(dest, src, matches=None, source_title=""):
    """Add src's people and families to dest.  matches = {src id: dest id} for people who are
    already in dest (their empty fields are filled, their links added).  Everyone new gets a
    citation of a SOUR record titled source_title.  Returns (added, matched) counts."""
    from shrub_model import Family, ChildLink
    matches = dict(matches or {})
    pmap = {}
    for sid, sp in src.people.items():
        if sid in matches and matches[sid] in dest.people:
            pmap[sid] = matches[sid]
        else:
            new = dest._new_id("I", set(dest.people) | set(pmap.values()))
            pmap[sid] = new
    # other records (sources, notes, media...) get fresh ids too
    rmap = {}
    taken = {r.xref for r in dest.records_extra} | set(dest.people) | set(dest.families)
    for r in src.records_extra:
        if r.tag in ("SUBM", "SUBN") or not r.xref:
            continue
        prefix = re.match(r"[A-Za-z]*", r.xref).group(0) or "X"
        new = dest._new_id(prefix, taken)
        taken.add(new)
        rmap[r.xref] = new
    fmap = {}
    skip = {fid for fid, f in src.families.items()        # empty "families": one partner, no children
            if len(f.partners()) < 2 and not f.children and not f.married and not f.extra}
    for fid, f in src.families.items():                  # one-parent families already covered
        if fid in skip or len(f.partners()) != 1:
            continue
        par = pmap[f.partners()[0]]
        if par in dest.people and f.children and all(
                pmap.get(l.child) in dest.people and any(p == par for p, *_ in dest.parents(pmap[l.child]))
                for l in f.children):
            skip.add(fid)
    for fid, f in src.families.items():
        if fid in skip:
            continue
        a, b = pmap.get(f.partner1, ""), pmap.get(f.partner2, "")
        existing = dest.family_of(a, b) if (a in dest.people or b in dest.people) and (a or b) else None
        if existing is None and a and b:
            # a one-parent family already in the tree with a shared child: put the other partner in it
            kids = {pmap.get(l.child) for l in f.children}
            for df in dest.families.values():
                known = a if df.slot_of(a) else b if df.slot_of(b) else ""
                if known and len(df.partners()) == 1 and kids & {l.child for l in df.children}:
                    newcomer = b if known == a else a
                    if df.partner1 == known:
                        df.partner2 = newcomer
                    else:
                        df.partner1 = newcomer
                    existing = df
                    break
        if existing is None and a and b and not f.children and getattr(src, "outside_children", {}).get(fid):
            # every child is a reference to someone outside this fragment (an earlier fragment's id),
            # so the children are already in the tree: if the known partner has exactly one
            # one-parent family with children, that is this family
            known = a if a in dest.people and b not in dest.people else b if b in dest.people and a not in dest.people else ""
            solo = [df for df in dest.families.values()
                    if known and df.partners() == [known] and df.children]
            if len(solo) == 1:
                df = solo[0]
                newcomer = b if known == a else a
                if df.partner1 == known:
                    df.partner2 = newcomer
                else:
                    df.partner1 = newcomer
                existing = df
        if existing is None:
            new = dest._new_id("F", set(dest.families) | set(fmap.values()))
            fmap[fid] = new
        else:
            fmap[fid] = existing.id
    allmap = {**pmap, **fmap, **rmap}

    def fix(nodes):
        for n in _walk(nodes):
            m = re.fullmatch(r"@([^@]+)@", n.value.strip())
            if m and m.group(1) in allmap:
                n.value = f"@{allmap[m.group(1)]}@"
    sref = ""
    if source_title:
        sref = dest._new_id("S", taken)
        dest.records_extra.append(Node("SOUR", xref=sref, children=[Node("TITL", source_title)]))
    added = matched = 0
    for sid, sp in src.people.items():
        fix(sp.extra)
        if sid in matches and matches[sid] in dest.people:
            dp = dest.people[matches[sid]]
            tmp_id = "__merge__"
            sp.id = tmp_id
            dest.people[tmp_id] = sp
            dest.merge_people(dp.id, tmp_id)
            matched += 1
        else:
            sp.id = pmap[sid]
            if sref:
                sp.extra.append(Node("SOUR", f"@{sref}@"))
            dest.people[sp.id] = sp
            added += 1
    for fid, f in src.families.items():
        if fid in skip:
            continue
        fix(f.extra)
        target = dest.families.get(fmap[fid])
        if target is None:
            target = Family(fmap[fid], pmap.get(f.partner1, ""), pmap.get(f.partner2, ""), f.married,
                            f.marriage, f.divorced, f.divorce, [], f.note, f.extra)
            dest.families[target.id] = target
        else:
            target.married = target.married or f.married
            if target.marriage.empty():
                target.marriage = f.marriage
            target.divorced = target.divorced or f.divorced
            target.extra += f.extra
        for l in f.children:
            c = pmap.get(l.child)
            if not c:
                continue
            have = target.link(c)
            if have is None:
                nl = ChildLink(c, l.rel1, l.rel2, l.date, l.note)
                if target.partner1 != pmap.get(f.partner1, "") and target.partner2 == pmap.get(f.partner1, ""):
                    nl.rel1, nl.rel2 = l.rel2, l.rel1        # partners stored the other way round
                target.children.append(nl)
    for r in src.records_extra:
        if r.tag in ("SUBM", "SUBN") or not r.xref:
            continue
        r.xref = rmap[r.xref]
        fix([r])
        dest.records_extra.append(r)
    return added, matched
