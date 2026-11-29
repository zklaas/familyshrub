"""How two people are related, keeping birth, adoptive, step and foster lines apart.

relationship(tree, a, b) -> Kin(term, side, path), e.g.
    Kin("adoptive grandfather", side=<a's parent the line goes through>, ...)
"""
from collections import deque
from dataclasses import dataclass, field

from shrub_model import REL_PREFIX

MAX_GEN = 14


@dataclass
class Kin:
    term: str
    side: str = ""            # person id of `a`'s parent the relationship runs through ("" = none)
    side_rel: str = ""        # a's relation to that parent
    rels: set = field(default_factory=set)   # non-birth relation types along the way
    sort: tuple = (99, 99)


def ancestors(tree, pid, max_gen=MAX_GEN):
    """{ancestor: (generations, [(person, rel) path from pid's parent upward])} — shortest
    path to each ancestor, preferring paths with fewer non-birth links."""
    best = {}
    q = deque([(pid, 0, [])])
    while q:
        cur, g, path = q.popleft()
        if g >= max_gen:
            continue
        for par, rel, _f, _l in tree.parents(cur):
            np = path + [(par, rel)]
            score = (g + 1, sum(r != "birth" for _, r in np))
            if par == pid:
                continue
            old = best.get(par)
            if old is None or score < (old[0], sum(r != "birth" for _, r in old[1])):
                best[par] = (g + 1, np)
                q.append((par, g + 1, np))
    return best


def _g(sex, m, f, n, u=None):
    """gendered word: M / F, neutral n for nonbinary and other genders (N), u (default n) when unknown"""
    return m if sex == "M" else f if sex == "F" else n if sex == "N" or u is None else u


def _qual(rels):
    """'adoptive ', 'step-', 'foster ' ... for a set of non-birth relations along a line"""
    rels = [r for r in ("step", "adopted", "foster", "guardian", "sealing", "unknown") if r in rels]
    if not rels:
        return ""
    return REL_PREFIX[rels[0]] if len(rels) == 1 else "/".join(REL_PREFIX[r].strip(" -") for r in rels) + " "


def _greats(n):
    return "" if n <= 0 else "great-" if n == 1 else f"{n}× great-" if n > 2 else "great-great-"


def _ordinal(n):
    return {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth",
            7: "seventh", 8: "eighth", 9: "ninth", 10: "tenth"}.get(n, f"{n}th")


def _ancestor_term(gen, sex):
    if gen == 1:
        return _g(sex, "father", "mother", "parent")
    base = _g(sex, "grandfather", "grandmother", "grandparent")
    return _greats(gen - 2) + base


def _descendant_term(gen, sex):
    if gen == 1:
        return _g(sex, "son", "daughter", "child")
    return _greats(gen - 2) + _g(sex, "grandson", "granddaughter", "grandchild")


def blood(tree, a, b, anc_a=None, anc_b=None):
    """Relationship through parent links only (no marriages).  None if unrelated."""
    sb = tree.people[b].kin_sex()
    anc_a = anc_a if anc_a is not None else ancestors(tree, a)
    if b in anc_a:
        gen, path = anc_a[b]
        rels = {r for _, r in path if r != "birth"}
        q = _qual(rels)
        if gen == 1:
            q = REL_PREFIX[path[0][1]]
            q = "" if q == "birth " and not _has_other_parent_of_sex(tree, a, b) else q
        return Kin(q + _ancestor_term(gen, sb), path[0][0], path[0][1], rels, (0, gen))
    anc_b = anc_b if anc_b is not None else ancestors(tree, b)
    if a in anc_b:
        gen, path = anc_b[a]
        rels = {r for _, r in path if r != "birth"}
        q = _qual(rels)
        return Kin(q + _descendant_term(gen, sb), "", "", rels, (-3, -gen))
    common = set(anc_a) & set(anc_b)
    if not common:
        return None
    # nearest shared ancestor; among equally near ones, the one reached through confirmed links
    best = min(common, key=lambda c: (anc_a[c][0] + anc_b[c][0], anc_a[c][0],
                                      sum(r != "birth" for _, r in anc_a[c][1] + anc_b[c][1])))
    ga, gb = anc_a[best][0], anc_b[best][0]
    # the other ancestors at the same distance (the common ancestor's partner) -> full vs half
    same = [c for c in common if anc_a[c][0] == ga and anc_b[c][0] == gb]
    path_a, path_b = anc_a[best][1], anc_b[best][1]
    rels = {r for _, r in path_a + path_b if r != "birth"}
    side, side_rel = path_a[0]
    if ga == 1 and gb == 1:
        return _sibling(tree, a, b, side, side_rel)
    # half- only when the shared ancestor's partner is known to be an ancestor of just one of them
    half = ""
    if len(same) == 1 and not rels:
        for o, _f in tree.partners(best):
            if (o in anc_a and anc_a[o][0] == ga) != (o in anc_b and anc_b[o][0] == gb):
                half = "half-"
    q = _qual(rels)
    if ga == 1:            # b descends from a's parent: niece / nephew
        term = _greats(gb - 2) + _g(sb, "nephew", "niece", "nibling", "niece/nephew")
        if gb > 2:
            term = _greats(gb - 3) + "grand-" + _g(sb, "nephew", "niece", "nibling", "niece/nephew")
        return Kin(q + half + term, side, side_rel, rels, (3, gb))
    if gb == 1:            # b is a's ancestor's child: aunt / uncle
        term = _g(sb, "uncle", "aunt", "pibling", "aunt/uncle")
        if ga > 2:
            term = _greats(ga - 3) + "grand-" + term if ga > 3 else "great-" + term
        return Kin(q + half + term, side, side_rel, rels, (2, ga))
    deg, removed = min(ga, gb) - 1, abs(ga - gb)
    term = f"{_ordinal(deg)} cousin" + ("" if not removed else
                                       " once removed" if removed == 1 else
                                       " twice removed" if removed == 2 else f" {removed}× removed")
    return Kin(q + half + term, side, side_rel, rels, (4 + deg, removed))


def _has_other_parent_of_sex(tree, a, b):
    """True when `a` has another parent of b's sex, so 'birth father' says something useful."""
    sb = tree.people[b].kin_sex()
    return any(par != b and tree.people[par].kin_sex() == sb for par, *_ in tree.parents(a))


def _sibling(tree, a, b, side, side_rel):
    pa = {par: rel for par, rel, *_ in tree.parents(a)}
    pb = {par: rel for par, rel, *_ in tree.parents(b)}
    sb = tree.people[b].kin_sex()
    common = set(pa) & set(pb)
    birth_common = [c for c in common if pa[c] == "birth" and pb[c] == "birth"]
    word = _g(sb, "brother", "sister", "sibling")
    if len(birth_common) >= 2:
        return Kin(word, side, side_rel, set(), (-2, 0))
    if len(birth_common) == 1:
        also = {pa[c] for c in common if c not in birth_common} | {pb[c] for c in common if c not in birth_common}
        also.discard("birth")
        extra = f" (and {_qual(also)}{word})" if also and _qual(also) else ""
        return Kin("half-" + word + extra, birth_common[0], pa[birth_common[0]], set(), (-2, 0))
    rels = {pa[c] for c in common if pa[c] != "birth"} | {pb[c] for c in common if pb[c] != "birth"}
    return Kin(_qual(rels) + word, side, side_rel, rels, (-2, 0))


def relationship(tree, a, b, anc_a=None):
    """The relationship of b to a in words, or None."""
    if a == b:
        return Kin("self", sort=(-1, 0))
    if a not in tree.people or b not in tree.people:
        return None
    anc_a = anc_a if anc_a is not None else ancestors(tree, a)
    k = blood(tree, a, b, anc_a)
    if k:
        return k
    sb = tree.people[b].kin_sex()
    # partner of a
    for other, f in tree.partners(a):
        if other == b:
            word = (_g(sb, "husband", "wife", "spouse") if f.married else "partner")
            if f.divorced:
                word = "former " + word
            return Kin(word, sort=(-2, 0))
    # partner of a's parent who is not a's parent.  Only an explicit Step link (above) makes
    # someone a step-parent; otherwise say how they are connected: "father's wife".
    parents_of_a = {par for par, *_ in tree.parents(a)}
    for par, rel, *_ in tree.parents(a):
        for other, f in tree.partners(par):
            if other == b and b not in parents_of_a:
                return Kin(f"{parent_word(tree, a, par, rel)}'s {partner_word(tree, b, f)}",
                           par, rel, {"partner"}, (0.9, 0))
    # their children: "father's wife's son"
    for par, rel, *_ in tree.parents(a):
        for other, f in tree.partners(par):
            if other in parents_of_a:
                continue
            for ch, crel, _f in tree.children(other):
                if ch == b:
                    cw = (REL_PREFIX.get(crel, "") if crel not in ("birth", "unknown") else "") + \
                        _g(sb, "son", "daughter", "child")
                    return Kin(f"{parent_word(tree, a, par, rel)}'s {partner_word(tree, other, f)}'s {cw}",
                               par, rel, {"partner"}, (1.8, 0))
    # in-laws: blood relative of a's partner, or partner of a's blood relative
    for other, f in tree.partners(a):
        k = blood(tree, other, b)
        if k:
            return Kin(f"{tree.people[other].display()}'s {k.term}", "", "", k.rels, (20,) + k.sort[1:])
    for other, f in tree.partners(b):
        k = blood(tree, a, other, anc_a)
        if k and k.term != "self":
            base = k.term.split(" (")[0]                 # "half-brother (and adoptive brother)" -> "half-brother"
            return Kin(f"{base}'s {partner_word(tree, b, f)}", k.side, k.side_rel, k.rels, (21,) + k.sort[1:])
    return None


def parent_word(tree, a, par, rel):
    """'father', 'birth father', 'adoptive mother'… — 'birth' only when a has another parent of that sex"""
    sx = tree.people[par].kin_sex()
    pref = REL_PREFIX.get(rel, "")
    if rel == "birth" and not _has_other_parent_of_sex(tree, a, par):
        pref = ""
    return pref + _g(sx, "father", "mother", "parent")


def partner_word(tree, pid, fam):
    """what pid is to the other partner of fam: wife / husband / spouse / partner, 'former' if ended"""
    if fam.married:
        w = _g(tree.people[pid].kin_sex(), "husband", "wife", "spouse")
    else:
        w = "partner"
    return ("former " + w) if fam.divorced else w


def side_label(tree, a, kin):
    """'via Bob Doe (birth father)' for the Side column"""
    if not kin or not kin.side:
        return ""
    par = tree.people.get(kin.side)
    if not par:
        return ""
    who = _g(par.kin_sex(), "father", "mother", "parent")
    pref = REL_PREFIX.get(kin.side_rel, "")
    if kin.side_rel == "birth" and not _has_other_parent_of_sex(tree, a, kin.side):
        pref = ""
    return f"{par.display()} ({pref}{who})"


def all_relationships(tree, a):
    """{pid: Kin} for everyone related to a (blood, adoptive, step, by partnership)."""
    if a not in tree.people:
        return {}
    anc_a = ancestors(tree, a)
    out = {}
    for pid in tree.people:
        k = relationship(tree, a, pid, anc_a)
        if k:
            out[pid] = k
    return out
