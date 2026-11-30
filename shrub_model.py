"""FamilyShrub data model (Qt-free).

A tree is a set of people and a set of families.  A family is one or two
partners plus their children, as in GEDCOM, but every child carries ONE
RELATION PER PARENT: the same child can be the birth child of one partner and
the adopted or step-child of the other, and can belong to any number of
families (a birth family, an adoptive family, a foster family...).
"""
import re
from dataclasses import dataclass, field

# Parent-child relation types, in the order they are offered.
REL_TYPES = ["birth", "adopted", "step", "foster", "guardian", "sealing", "unknown"]
REL_LABEL = {"birth": "Birth", "adopted": "Adoptive", "step": "Step", "foster": "Foster",
             "guardian": "Guardian", "sealing": "Sealing", "unknown": "Unknown"}
# Adjective used in front of a kinship term ("adoptive father", "step-mother").
REL_PREFIX = {"birth": "birth ", "adopted": "adoptive ", "step": "step-", "foster": "foster ",
              "guardian": "guardian ", "sealing": "sealed ", "unknown": "unconfirmed "}

NAME_TYPES = ["birth", "current", "married", "adoptive", "aka", "religious", "other"]

# Sex assigned at birth (GEDCOM SEX) and gender identity, kept apart.
SEX_AT_BIRTH = [("F", "Female"), ("M", "Male"), ("I", "Intersex"), ("U", "Unknown / not recorded")]
GENDERS = ["", "Woman", "Man", "Nonbinary", "Genderqueer", "Genderfluid", "Agender", "Bigender",
           "Two-Spirit", "Trans woman", "Trans man", "Questioning"]
PRONOUNS = ["", "she/her", "he/him", "they/them", "she/they", "he/they", "xe/xem", "ze/zir", "any pronouns"]
# What the program shows and bases relationship words on: "gender", "sex" or "both"
# (set from the View menu; "both" shows both and words follow gender).
VIEW = {"basis": "gender"}

_GENDER_WORDS = {"woman": "F", "trans woman": "F", "girl": "F", "female": "F",
                 "man": "M", "trans man": "M", "boy": "M", "male": "M"}


@dataclass
class Event:
    date: str = ""      # GEDCOM date text: "11 AUG 1798", "ABT 1850", "BET 1850 AND 1855"
    place: str = ""

    def empty(self):
        return not (self.date or self.place)


@dataclass
class Name:
    given: str = ""
    surname: str = ""
    type: str = "birth"
    nickname: str = ""
    suffix: str = ""
    private: bool = False   # shown only in the edit window; left out of shared exports

    def full(self):
        s = " ".join(x for x in (self.given, self.surname) if x)
        return (s + (" " + self.suffix if self.suffix else "")).strip()


NAME_CHANGE_REASONS = ["", "Legal name change", "Marriage", "Divorce", "Adoption", "Gender transition",
                       "Religious", "Other"]


@dataclass
class NameChange:
    """a recorded change of name (GEDCOM: EVEN / TYPE Name change)"""
    date: str = ""
    place: str = ""
    reason: str = ""        # written as CAUS
    note: str = ""
    extra: list = field(default_factory=list)   # other sub-records (sources…), kept as-is

    def empty(self):
        return not (self.date or self.place or self.reason or self.note or self.extra)


@dataclass
class Person:
    id: str
    names: list = field(default_factory=list)       # [Name]: one "birth", optionally one "current", others
    sex: str = "U"                                    # sex assigned at birth: M, F, I (intersex) or U
    gender: str = ""                                  # gender identity, free text ("" = not recorded)
    pronouns: str = ""
    birth: Event = field(default_factory=Event)
    death: Event = field(default_factory=Event)
    deceased: bool = False                            # dead even without a death date
    note: str = ""
    wikitree_id: str = ""                             # e.g. "Clemens-1"
    extra: list = field(default_factory=list)         # GEDCOM nodes FamilyShrub does not edit (kept as-is)
    name_changes: list = field(default_factory=list)  # [NameChange]

    @property
    def birth_name(self):
        for n in self.names:
            if n.type == "birth":
                return n
        return self.names[0] if self.names else Name()

    @property
    def current_name(self):
        """the name used now (falls back to the name at birth)"""
        for n in self.names:
            if n.type == "current":
                return n
        return self.birth_name

    @property
    def name(self):
        return self.current_name

    def set_names(self, birth, current=None, others=()):
        birth.type = "birth"
        self.names = [birth]
        if current is not None and (current.given, current.surname, current.suffix) != \
                (birth.given, birth.surname, birth.suffix) and (current.given or current.surname):
            current.type = "current"
            self.names.append(current)
        self.names += [n for n in others if n.given or n.surname]

    def display(self):
        n = self.name.full()
        return n or "(no name)"

    def born_as(self):
        """'born Alex Doe' when the name at birth differs from the current name"""
        b, c = self.birth_name, self.current_name
        if b is c or b.full() == c.full() or not b.full() or b.private:
            return ""
        return "born " + (b.surname if b.given == c.given and b.surname else b.full())

    def kin_sex(self, basis=None):
        """M / F for gendered kinship words, N for neutral words (nonbinary and other genders),
        U when nothing is known.  basis 'gender' (also used for 'both'): gender identity wins
        over sex at birth; basis 'sex': sex assigned at birth only.  Default = VIEW['basis']."""
        basis = basis or VIEW["basis"]
        g = self.gender.strip().lower()
        if g and basis != "sex":
            return _GENDER_WORDS.get(g, "N")
        return self.sex if self.sex in ("M", "F") else "U"

    def sex_gender_text(self, basis=None, long=False):
        """what to show for this person: gender, sex at birth, or both"""
        basis = basis or VIEW["basis"]
        sx = {"M": "Male", "F": "Female", "I": "Intersex"}.get(self.sex, "")
        if long and sx:
            sx = "assigned " + sx.lower() + " at birth"
        parts = []
        if basis in ("gender", "both") and self.gender:
            parts.append(self.gender)
        if basis in ("sex", "both") or (basis == "gender" and not self.gender):
            if sx:
                parts.append(sx if basis != "gender" or not long else sx)
        if basis in ("gender", "both") and self.pronouns:
            parts.append(self.pronouns)
        return " · ".join(parts)

    def years(self):
        def y(date):                    # "bef. 1965" / "aft. 1965": the year alone would read as exact
            v = year_of(date)
            if v is None:
                return None
            q = (date or "").strip().upper()
            return f"bef. {v}" if q.startswith("BEF") else f"aft. {v}" if q.startswith("AFT") else str(v)
        b, d = y(self.birth.date), y(self.death.date)
        if not b and not d:
            return ""
        return f"{b or '?'}–{d or '?'}" if (d or self.is_dead()) else f"b. {b}"

    def is_dead(self):
        return self.deceased or not self.death.empty()

    def probably_living(self, this_year=2026):
        if self.is_dead():
            return False
        b = year_of(self.birth.date)
        return b is None or this_year - b < 110


@dataclass
class ChildLink:
    child: str
    rel1: str = "birth"      # relation to partner1
    rel2: str = "birth"      # relation to partner2
    date: str = ""           # adoption / placement date (GEDCOM date text)
    note: str = ""

    def rel_for(self, slot):
        return self.rel1 if slot == 1 else self.rel2

    def set_rel(self, slot, rel):
        if slot == 1:
            self.rel1 = rel
        else:
            self.rel2 = rel


@dataclass
class Family:
    id: str
    partner1: str = ""       # written as HUSB
    partner2: str = ""       # written as WIFE
    married: bool = False
    marriage: Event = field(default_factory=Event)
    divorced: bool = False
    divorce: Event = field(default_factory=Event)
    children: list = field(default_factory=list)     # [ChildLink]
    note: str = ""
    extra: list = field(default_factory=list)

    def partners(self):
        return [p for p in (self.partner1, self.partner2) if p]

    def slot_of(self, pid):
        if pid and pid == self.partner1:
            return 1
        if pid and pid == self.partner2:
            return 2
        return 0

    def partner_at(self, slot):
        return self.partner1 if slot == 1 else self.partner2

    def other(self, pid):
        return self.partner2 if pid == self.partner1 else self.partner1 if pid == self.partner2 else ""

    def link(self, child):
        for c in self.children:
            if c.child == child:
                return c
        return None


class Tree:
    def __init__(self):
        self.people = {}
        self.families = {}
        self.home = ""              # the person relationships are measured from
        self.header_extra = []      # HEAD nodes from another program, kept
        self.records_extra = []     # whole records FamilyShrub does not edit (SOUR, OBJE, REPO...)
        self.submitter = ""

    # ---- ids ---------------------------------------------------------------------------
    def _new_id(self, prefix, taken):
        n = 1
        nums = [int(m.group(1)) for k in taken if (m := re.fullmatch(prefix + r"(\d+)", k))]
        if nums:
            n = max(nums) + 1
        while f"{prefix}{n}" in taken:
            n += 1
        return f"{prefix}{n}"

    def add_person(self, given="", surname="", sex="U", **kw):
        p = Person(self._new_id("I", self.people), names=[Name(given, surname)], sex=sex, **kw)
        self.people[p.id] = p
        if not self.home:
            self.home = p.id
        return p

    def add_family(self, partner1="", partner2=""):
        f = Family(self._new_id("F", self.families), partner1, partner2)
        self.families[f.id] = f
        return f

    # ---- lookups -----------------------------------------------------------------------
    def by_wikitree(self, wt):
        for p in self.people.values():
            if p.wikitree_id and p.wikitree_id.lower() == wt.lower():
                return p
        return None

    def families_as_partner(self, pid):
        return [f for f in self.families.values() if pid in (f.partner1, f.partner2)]

    def families_as_child(self, pid):
        return [(f, l) for f in self.families.values() for l in f.children if l.child == pid]

    def parents(self, pid):
        """[(parent_id, relation, family, link)] for every parent link of pid."""
        out = []
        for f, l in self.families_as_child(pid):
            for slot in (1, 2):
                par = f.partner_at(slot)
                if par:
                    out.append((par, l.rel_for(slot), f, l))
        return out

    def children(self, pid):
        """[(child_id, relation of pid to the child, family)]"""
        out = []
        for f in self.families_as_partner(pid):
            slot = f.slot_of(pid)
            for l in f.children:
                out.append((l.child, l.rel_for(slot), f))
        return out

    def partners(self, pid):
        return [(f.other(pid), f) for f in self.families_as_partner(pid) if f.other(pid)]

    def family_of(self, a, b):
        """The family whose partners are exactly a and b (either order; b may be '')."""
        for f in self.families.values():
            if {f.partner1, f.partner2} == {a, b} or (not b and f.partners() == [a]):
                return f
        return None

    # ---- edits -------------------------------------------------------------------------
    def add_child_link(self, fam, child, rel1="birth", rel2="birth", date="", note=""):
        l = fam.link(child)
        if l is None:
            l = ChildLink(child, rel1, rel2, date, note)
            fam.children.append(l)
        return l

    def add_parent(self, child, parent, rel, other_parent="", other_rel="birth"):
        """Link `parent` (and optionally `other_parent`) to `child`.  A parent added on
        their own joins the child's existing family with a free partner slot when the
        new link is the same kind (e.g. a birth father joins the birth-mother-only family);
        otherwise a new family is made, so birth and adoptive families stay apart."""
        if other_parent:
            fam = self.family_of(parent, other_parent) or self.add_family(parent, other_parent)
            link = self.add_child_link(fam, child)
            link.set_rel(fam.slot_of(parent), rel)
            link.set_rel(fam.slot_of(other_parent), other_rel)
            return fam, link
        for fam, link in self.families_as_child(child):
            if fam.slot_of(parent):
                link.set_rel(fam.slot_of(parent), rel)
                return fam, link
        for fam, link in self.families_as_child(child):
            free = 2 if not fam.partner2 else 1 if not fam.partner1 else 0
            if free and fam.partners() and link.rel_for(3 - free) == rel:
                if free == 1:
                    fam.partner1 = parent
                else:
                    fam.partner2 = parent
                link.set_rel(free, rel)
                return fam, link
        fam = self.family_of(parent, "") or self.add_family(parent, "")
        link = self.add_child_link(fam, child)
        link.set_rel(fam.slot_of(parent), rel)
        return fam, link

    def remove_person(self, pid):
        self.people.pop(pid, None)
        for f in list(self.families.values()):
            if f.partner1 == pid:
                f.partner1 = ""
            if f.partner2 == pid:
                f.partner2 = ""
            f.children = [l for l in f.children if l.child != pid]
            if not f.partners() and not f.children and not f.extra:
                del self.families[f.id]
            elif not f.partners() and len(f.children) <= 1 and not f.extra:
                del self.families[f.id]
        if self.home == pid:
            self.home = next(iter(self.people), "")

    def remove_parent_link(self, child, parent, fam):
        """Stop `parent` being a parent of `child` in `fam`.  If the family's other
        partner is also a parent there, the child moves to that partner's own
        one-parent family so that link survives."""
        slot, link = fam.slot_of(parent), fam.link(child)
        if not slot or not link:
            return
        fam.children.remove(link)
        other = fam.partner_at(3 - slot)
        if other:
            solo = self.family_of(other, "") or self.add_family(other, "")
            l2 = self.add_child_link(solo, child)
            l2.set_rel(solo.slot_of(other), link.rel_for(3 - slot))
            l2.date, l2.note = link.date, link.note
        self._drop_if_empty(fam)

    def _drop_if_empty(self, fam):
        if fam.id in self.families and not fam.children and not fam.extra and len(fam.partners()) < 2:
            del self.families[fam.id]

    def merge_people(self, keep, gone):
        """Fold person `gone` into `keep` (links follow, empty fields filled)."""
        a, b = self.people[keep], self.people[gone]
        bb = b.birth_name
        married = {n.surname.lower() for n in a.names + b.names if n.type == "married"}
        if a.names and not a.birth_name.surname and bb.surname and bb.type == "birth" \
                and bb.surname.lower() not in married \
                and bb.given.split()[:1] == a.birth_name.given.split()[:1]:
            old = a.birth_name                          # "Margarethe" -> "Margarethe Louise Stoltz"
            old.given = bb.given if len(bb.given) > len(old.given) else old.given
            old.surname = bb.surname
            old.nickname = old.nickname or bb.nickname
        name_map = {}                                  # b's name index -> a's, for name citations (_NAMEX)
        for j, n in enumerate(b.names):
            same = next((i for i, m in enumerate(a.names) if m.surname == n.surname and n.type == m.type
                         and (_expands(n.given, m.given) or _starts(n.given, m.given))), None)
            if same is not None:                       # "Oswin Eugene" fills out "Oswin E."
                m = a.names[same]
                if len(n.given) > len(m.given):
                    m.given = n.given
                m.nickname = m.nickname or n.nickname
                m.suffix = m.suffix or n.suffix
                name_map[j] = same
                continue
            twin = next((i for i, m in enumerate(a.names)
                         if n.full() == m.full() or (n.given, n.surname) == (m.given, m.surname)), None)
            if twin is None:
                kind = n.type
                if kind in ("birth", "current") and any(m.type == kind for m in a.names):
                    kind = "aka"           # keep one name at birth and one current name
                a.names.append(Name(n.given, n.surname, kind, n.nickname, n.suffix, n.private))
                twin = len(a.names) - 1
            name_map[j] = twin
        if a.sex == "U":
            a.sex = b.sex
        a.gender = a.gender or b.gender
        a.pronouns = a.pronouns or b.pronouns
        for ev in ("birth", "death"):
            ea, eb = getattr(a, ev), getattr(b, ev)
            if _more_exact(eb.date, ea.date):          # "6 JUL 2024" beats "2024"
                ea.date = eb.date
            elif ea.date and eb.date and (dates_conflict(ea.date, eb.date) or (
                    not APPROX.match(ea.date.upper()) and not APPROX.match(eb.date.upper())
                    and ea.date.upper() != eb.date.upper() and not _more_exact(ea.date, eb.date))):
                line = f"{ev.capitalize()} date also given as {eb.date}."
                if line not in a.note:                 # sources disagree: keep ours, note theirs
                    a.note = (a.note + "\n" + line).strip()
            ea.date = ea.date or eb.date
            if ea.place and eb.place and more_specific_place(eb.place, ea.place):
                ea.place = eb.place                    # "Lindau, …, Germany" beats "Germany"
            elif ea.place and eb.place and not same_place(ea.place, eb.place) \
                    and not more_specific_place(ea.place, eb.place):
                line = f"{ev.capitalize()} place also given as {eb.place}."
                if line not in a.note:
                    a.note = (a.note + "\n" + line).strip()
            ea.place = ea.place or eb.place
        a.deceased = a.deceased or b.deceased
        a.wikitree_id = a.wikitree_id or b.wikitree_id
        if b.note and b.note not in a.note:
            a.note = (a.note + "\n\n" + b.note).strip()
        for nc in b.name_changes:
            if not any((x.date, x.reason) == (nc.date, nc.reason) for x in a.name_changes):
                a.name_changes.append(nc)
        for node in b.extra:                           # the same fact twice -> one, details combined
            if node.tag in ("_NAMEX", "_EVX"):         # citations on a name / on birth or death
                value = node.value
                if node.tag == "_NAMEX":
                    value = str(name_map.get(int(value), 0) if value.isdigit() else 0)
                holder = next((x for x in a.extra if x.tag == node.tag and x.value == value), None)
                if holder is None:
                    a.extra.append(type(node)(node.tag, value, children=list(node.children)))
                else:
                    _add_new_children(holder, node.children)
                continue
            if node.value.startswith("@"):             # SOUR @S1@ with its own PAGE: a separate citation
                if not any(_node_key(x) == _node_key(node) for x in a.extra):
                    a.extra.append(node)
                continue
            twin = next((x for x in a.extra if _same_fact(x, node)), None)
            if twin is None:
                a.extra.append(node)
            else:
                _add_new_children(twin, [c for c in node.children if not (
                    c.tag in ("DATE", "PLAC", "TYPE") and twin.first(c.tag) is not None)])
                d_old, d_new = twin.first("DATE"), node.first("DATE")
                if d_old is not None and d_new is not None and _more_exact(d_new.value, d_old.value):
                    d_old.value = d_new.value              # 14 MAY 1868 beats 1868
                pl_old, pl_new = twin.first("PLAC"), node.first("PLAC")
                if pl_old is not None and pl_new is not None and more_specific_place(pl_new.value, pl_old.value):
                    pl_old.value = pl_new.value
                p1 = next((c.value for c in twin.children if c.tag == "PLAC"), "")
                p2 = next((c.value for c in node.children if c.tag == "PLAC"), "")
                noted = [c.value.split(":", 1)[-1].strip() for c in twin.children
                         if c.tag == "NOTE" and c.value.startswith("Place also given as")]
                if p1 and p2 and not same_place(p1, p2) and not more_specific_place(p1, p2) \
                        and not any(same_place(p2, x) for x in noted):
                    twin.children.append(type(node)("NOTE", "Place also given as: " + p2))
        for f in self.families.values():
            if f.partner1 == gone:
                f.partner1 = keep
            if f.partner2 == gone:
                f.partner2 = keep
            seen = set()
            kept = []
            for l in f.children:
                if l.child == gone:
                    l.child = keep
                if l.child not in seen:
                    kept.append(l)
                    seen.add(l.child)
            f.children = kept
        del self.people[gone]
        if self.home == gone:
            self.home = keep
        # two copies of one couple (each copy had its own family) -> one family
        mine = [f for f in self.families.values() if keep in (f.partner1, f.partner2)]
        for i, f in enumerate(mine):
            for g in mine[i + 1:]:
                if g.id in self.families and f.id in self.families \
                        and set(f.partners()) == set(g.partners()):
                    self._fold_family(f, g)

    def _fold_family(self, f, g):
        """Fold family g into f (same partners): children, marriage, divorce, notes, sources."""
        for l in g.children:
            if f.link(l.child) is None:
                f.children.append(l)
        for flag, ev, word in (("married", "marriage", "Marriage"), ("divorced", "divorce", "Divorce")):
            if not getattr(g, flag):
                continue
            setattr(f, flag, True)
            ef, eg = getattr(f, ev), getattr(g, ev)
            if _more_exact(eg.date, ef.date):
                ef.date = eg.date
            elif ef.date and eg.date and ef.date.upper() != eg.date.upper() and not _more_exact(ef.date, eg.date):
                line = f"{word} date also given as {eg.date}."
                if line not in f.note:
                    f.note = (f.note + "\n" + line).strip()
            ef.date = ef.date or eg.date
            if ef.place and eg.place and more_specific_place(eg.place, ef.place):
                ef.place = eg.place
            elif ef.place and eg.place and not same_place(ef.place, eg.place) \
                    and not more_specific_place(ef.place, eg.place):
                line = f"{word} place also given as {eg.place}."
                if line not in f.note:
                    f.note = (f.note + "\n" + line).strip()
            ef.place = ef.place or eg.place
        if g.note and g.note not in f.note:
            f.note = (f.note + "\n\n" + g.note).strip()
        for node in g.extra:
            holder = next((x for x in f.extra if node.tag == "_EVX" and x.tag == "_EVX"
                           and x.value == node.value), None)
            if holder is not None:
                _add_new_children(holder, node.children)
            elif not any(_node_key(x) == _node_key(node) for x in f.extra):
                f.extra.append(node)
        del self.families[g.id]


ONCE_EVENTS = {"BURI", "CREM", "CHR", "BAPM"}


def _node_key(n):
    """a GEDCOM node and everything under it, comparable"""
    return (n.tag, n.value, tuple(_node_key(c) for c in n.children))


def _add_new_children(node, kids):
    """append the sub-records of `kids` that `node` does not already hold word for word"""
    have = {_node_key(c) for c in node.children}
    for c in kids:
        if _node_key(c) not in have:
            node.children.append(c)
            have.add(_node_key(c))


def _same_fact(x, y):
    """Two GEDCOM nodes describing the same fact: same tag and value, and the same place
    (or one of them has no place).  Pointers (SOUR @S1@) only match exactly."""
    if x.tag != y.tag or x.tag.startswith("_"):
        return False
    if x.tag in ONCE_EVENTS:
        return True                                    # a person is buried once
    if x.value.strip().lower() != y.value.strip().lower():
        return False
    if x.value.startswith("@"):
        return True
    px = next((c.value for c in x.children if c.tag == "PLAC"), "")
    py = next((c.value for c in y.children if c.tag == "PLAC"), "")
    return not px or not py or same_place(px, py)


def place_key(p):
    """'Saint Joseph, St. Joseph County, Indiana, USA' and 'St. Joseph, St. Joseph,
    Indiana, USA' give the same key: Saint = St., County/Co./Township dropped, punctuation ignored"""
    s = (p or "").lower()
    s = re.sub(r"\bsaint\b|\bste?\.?(?=\s)", "st", s)
    s = re.sub(r"\b(county|co\.|parish|township|twp\.?)", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


def same_place(a, b):
    return place_key(a) == place_key(b)


def more_specific_place(new, old):
    """new adds detail in front of old: 'Lindau, Swabia, Germany' vs 'Germany'"""
    parts = lambda p: [place_key(x) for x in (p or "").split(",") if place_key(x)]
    n, o = parts(new), parts(old)
    return len(n) > len(o) > 0 and n[-len(o):] == o


def _starts(a, b):
    """'Rose' / 'Rose Adelheid Mathilde Clara': one given name is the first word(s) of the other"""
    x, y = a.lower().split(), b.lower().split()
    if not x or not y or x == y:
        return False
    short, long_ = (x, y) if len(x) < len(y) else (y, x)
    return long_[:len(short)] == short


def _expands(longer, shorter):
    """True when two given names are the same name, one perhaps with initials: 'Oswin Eugene' / 'Oswin E.'"""
    a, b = longer.replace(".", " ").split(), shorter.replace(".", " ").split()
    if not a or not b or len(a) != len(b):
        return a == b
    return all(x.lower() == y.lower() or (len(y) == 1 and x[:1].lower() == y.lower())
               or (len(x) == 1 and y[:1].lower() == x.lower()) for x, y in zip(a, b))


APPROX = re.compile(r"^(ABT|EST|CAL|BEF|AFT|BET|FROM|TO|\()")


def dates_conflict(a, b, slack=2):
    """True when two dates cannot be the same event: different years, unless either is
    approximate (ABT, EST, BET…), which allows a couple of years either way."""
    ya, yb = year_of(a), year_of(b)
    if not ya or not yb or ya == yb:
        return False
    if APPROX.match((a or "").strip().upper()) or APPROX.match((b or "").strip().upper()):
        return abs(ya - yb) > slack
    return True


def off_by_a_year(a, b):
    """'26 DEC 1758' / '26 DEC 1759': same day and month, years one apart (a likely slip)"""
    ma = re.fullmatch(r"(\d{1,2} [A-Z]{3}) (\d{3,4})", (a or "").strip().upper())
    mb = re.fullmatch(r"(\d{1,2} [A-Z]{3}) (\d{3,4})", (b or "").strip().upper())
    return bool(ma and mb and ma.group(1) == mb.group(1) and abs(int(ma.group(2)) - int(mb.group(2))) == 1)


def _more_exact(new, old):
    """new is a plain exact date and old is only a year / month + year in the same year,
    or old is approximate (ABT 1812) and new a plain date or year a year or two off"""
    if not new or not old:
        return False
    if APPROX.match(old.strip().upper()) and not APPROX.match(new.strip().upper()):
        return bool(re.fullmatch(r"(?:(?:\d{1,2} )?[A-Z]{3} )?\d{3,4}", new.strip().upper())) and \
            not dates_conflict(new, old)
    def detail(d):          # 3 = day month year, 2 = month year, 1 = year, 0 = anything else
        d = d.strip().upper()
        return 3 if re.fullmatch(r"\d{1,2} [A-Z]{3} \d{3,4}", d) else 2 if re.fullmatch(r"[A-Z]{3} \d{3,4}", d) \
            else 1 if re.fullmatch(r"\d{3,4}", d) else 0
    dn, do = detail(new), detail(old)
    if do == 0 or dn <= do or year_of(new) != year_of(old):
        return False
    return do == 1 or new.strip().upper().split()[-2:] == old.strip().upper().split()[-2:]   # same month too


# ---- dates -------------------------------------------------------------------------------
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


def year_of(date):
    """The first 3-4 digit number in a GEDCOM date (the earliest year)."""
    m = re.search(r"\b(\d{3,4})\b", date or "")
    return int(m.group(1)) if m else None


_QUAL = [(r"about|abt\.?|circa|ca\.?|c\.|approx\.?|~", "ABT"), (r"before|bef\.?", "BEF"),
         (r"after|aft\.?", "AFT"), (r"estimated|est\.?", "EST"), (r"calculated|cal\.?", "CAL"),
         (r"from", "FROM"), (r"to", "TO")]


def _one_date(t):
    t = t.strip()
    m = re.fullmatch(r"(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", t)
    if m:
        y, mo, d = m.group(1), int(m.group(2) or 0), int(m.group(3) or 0)
        if y == "0000":
            return ""
        out = y
        if 1 <= mo <= 12:
            out = f"{MONTHS[mo - 1]} {y}"
            if d:
                out = f"{d} {out}"
        return out
    m = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?,?\s+(\d{3,4})", t)       # 11 Aug 1798
    if m and m.group(2).upper() in MONTHS:
        return f"{int(m.group(1))} {m.group(2).upper()} {m.group(3)}"
    m = re.fullmatch(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{3,4})", t)      # Aug 11, 1798
    if m and m.group(1).upper() in MONTHS:
        return f"{int(m.group(2))} {m.group(1).upper()} {m.group(3)}"
    m = re.fullmatch(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{3,4})", t)                      # August 1798
    if m and m.group(1).upper() in MONTHS:
        return f"{m.group(1).upper()} {m.group(2)}"
    return t


def to_gedcom_date(text):
    """Turn what someone types ('1798-08-11', 'Aug 11, 1798', 'about 1850',
    'between 1850 and 1855', WikiTree's '1853-11-00') into GEDCOM date text.
    Anything not recognised is kept exactly as typed (GEDCOM allows a phrase)."""
    t = (text or "").strip()
    if not t:
        return ""
    m = re.fullmatch(r"(?i)(?:between|bet\.?)\s+(.+?)\s+(?:and|&)\s+(.+)", t)
    if m:
        return f"BET {_one_date(m.group(1))} AND {_one_date(m.group(2))}"
    m = re.fullmatch(r"(?i)from\s+(.+?)\s+to\s+(.+)", t)
    if m:
        return f"FROM {_one_date(m.group(1))} TO {_one_date(m.group(2))}"
    for pat, tag in _QUAL:
        m = re.fullmatch(r"(?i)(?:%s)\s*(.+)" % pat, t)
        if m:
            return f"{tag} {_one_date(m.group(1))}"
    r = _one_date(t)
    if not r:
        return ""
    return r if _VALID.fullmatch(r) or r.startswith("(") else f"({r})"


_D = r"(?:(?:\d{1,2} )?(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC) )?\d{3,4}(?:/\d{2})?(?: B\.C\.)?"
_VALID = re.compile(rf"(?:(?:ABT|CAL|EST|BEF|AFT|FROM|TO|INT) )?{_D}|BET {_D} AND {_D}|FROM {_D} TO {_D}"
                    rf"|INT {_D} \(.*\)")


def date_sort_key(date):
    y = year_of(date)
    return y if y is not None else 9999
