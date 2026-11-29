#!/usr/bin/env python3
"""FamilyShrub — a family tree that keeps birth, adoptive, step and foster families separately tracked.

Your tree is a GEDCOM 5.5.1 file (saved after every change), filled in by hand
and/or from WikiTree.  Every child has its own relation to each parent, so a
birth father's side and an adoptive father's side can both be shown in full.
"""
import html
import os
import sys

from PyQt6.QtCore import Qt, QThread, pyqtSignal, QRectF, QPointF, QTimer
from PyQt6.QtGui import (QAction, QKeySequence, QIcon, QPen, QBrush, QColor, QFont, QPainter,
                         QPainterPath, QFontMetrics)
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QSplitter, QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout,
    QLineEdit, QTreeWidget, QTreeWidgetItem, QTabWidget, QTextBrowser, QPlainTextEdit, QPushButton,
    QLabel, QComboBox, QDialog, QDialogButtonBox, QCheckBox, QSpinBox, QMessageBox, QFileDialog,
    QTableWidget, QTableWidgetItem, QHeaderView, QGraphicsScene, QGraphicsView, QGraphicsRectItem,
    QGraphicsSimpleTextItem, QGraphicsPathItem, QListWidget, QListWidgetItem, QGroupBox, QScrollArea,
    QAbstractItemView, QRadioButton, QButtonGroup, QMenu, QSizePolicy, QFrame, QProgressBar)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import shrub_gedcom as gedcom                                   # noqa: E402
import shrub_kin as kin                                         # noqa: E402
import shrub_paths as paths                                     # noqa: E402
import shrub_wikitree as wikitree                               # noqa: E402
import shrub_research as research                               # noqa: E402
from shrub_model import (VIEW, Tree, Name, REL_TYPES, REL_LABEL, REL_PREFIX, NAME_TYPES,   # noqa: E402
                         SEX_AT_BIRTH, GENDERS, PRONOUNS, to_gedcom_date, date_sort_key,
                         NameChange, NAME_CHANGE_REASONS, year_of)

VERSION = "1.0"

# line style + colour for each relation (diagram and legend)
REL_STYLE = {
    "birth": (Qt.PenStyle.SolidLine, "#2e6b34"),
    "adopted": (Qt.PenStyle.DashLine, "#1f5fa8"),
    "step": (Qt.PenStyle.DotLine, "#a0522d"),
    "foster": (Qt.PenStyle.DashDotLine, "#7b3fa0"),
    "guardian": (Qt.PenStyle.DashDotDotLine, "#6b6b6b"),
    "sealing": (Qt.PenStyle.DashLine, "#8a6d1f"),
    "unknown": (Qt.PenStyle.DotLine, "#999999"),
}
SEX_FILL = {"M": "#dde9f7", "F": "#f7e1ea", "N": "#f6efc8", "U": "#ececec"}   # by kin_sex()


def rel_word(rel, sex):
    base = {"M": "father", "F": "mother"}.get(sex, "parent")
    return (REL_PREFIX.get(rel, "") + base).strip()


def child_word(rel, sex):
    base = {"M": "son", "F": "daughter"}.get(sex, "child")
    return base if rel == "birth" else (REL_PREFIX.get(rel, "") + base).strip()


# =============================================================================================
# Small widgets
# =============================================================================================
class DateEdit(QWidget):
    """A line edit that shows the GEDCOM form of what you type."""

    def __init__(self, value=""):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(value)
        self.edit.setPlaceholderText("e.g. 1950-06-14, Jun 14 1950, about 1950, between 1948 and 1952")
        self.hint = QLabel()
        self.hint.setStyleSheet("color: #666;")
        lay.addWidget(self.edit, 3)
        lay.addWidget(self.hint, 1)
        self.edit.textChanged.connect(self._show)
        self._show()

    def _show(self):
        g = to_gedcom_date(self.edit.text())
        self.hint.setText(f"→ {g}" if g and g != self.edit.text().strip() else "")

    def value(self):
        return to_gedcom_date(self.edit.text())


class PersonPicker(QWidget):
    """Choose someone already in the tree, or describe a new person."""

    def __init__(self, tree, exclude=(), default_sex="U", allow_none=False, none_label="(nobody)"):
        super().__init__()
        self.tree = tree
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.r_new = QRadioButton("New person")
        self.r_old = QRadioButton("Someone already in the tree")
        self.r_none = QRadioButton(none_label) if allow_none else None
        grp = QButtonGroup(self)
        for r in (self.r_new, self.r_old, self.r_none):
            if r:
                grp.addButton(r)
                row.addWidget(r)
        row.addStretch()
        lay.addLayout(row)
        self.new_box = QWidget()
        f = QFormLayout(self.new_box)
        f.setContentsMargins(0, 0, 0, 0)
        self.given = QLineEdit()
        self.surname = QLineEdit()
        self.sex = sex_combo(default_sex)
        self.gender = gender_combo()
        self.birth = DateEdit()
        self.bplace = QLineEdit()
        self.bplace.setPlaceholderText("e.g. Leeds, Yorkshire, England")
        self.dead = QCheckBox("Has died")
        f.addRow("Given names", self.given)
        f.addRow("Last name at birth", self.surname)
        f.addRow("Sex assigned at birth", self.sex)
        f.addRow("Gender", self.gender)
        f.addRow("Born", self.birth)
        f.addRow("Birth place", self.bplace)
        f.addRow("", self.dead)
        # a name changed since birth (also editable later with Edit…)
        self.changed = QCheckBox("Name has changed since birth")
        f.addRow("", self.changed)
        self.change_box = QWidget()
        cf = QFormLayout(self.change_box)
        cf.setContentsMargins(0, 0, 0, 0)
        self.c_given, self.c_sur = QLineEdit(), QLineEdit()
        self.private = QCheckBox("Keep the name at birth private")
        self.private.setToolTip("Only shown in the Edit window. Everywhere else FamilyShrub shows the current "
                                "name, and Export for sharing leaves the name at birth out.")
        self.nc_date = DateEdit()
        self.nc_reason = QComboBox()
        self.nc_reason.setEditable(True)
        self.nc_reason.addItems(NAME_CHANGE_REASONS)
        self.nc_place = QLineEdit()
        self.nc_place.setPlaceholderText("where it was made official")
        cf.addRow("Current given names", self.c_given)
        cf.addRow("Current last name", self.c_sur)
        cf.addRow("", self.private)
        cf.addRow("Name changed on", self.nc_date)
        cf.addRow("Reason", self.nc_reason)
        cf.addRow("Place", self.nc_place)
        f.addRow(self.change_box)
        self.change_box.setVisible(False)
        self.changed.toggled.connect(self._changed)
        lay.addWidget(self.new_box)
        self.old_box = QWidget()
        v = QVBoxLayout(self.old_box)
        v.setContentsMargins(0, 0, 0, 0)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Type to find…")
        self.list = QListWidget()
        self.list.setMaximumHeight(140)
        v.addWidget(self.filter)
        v.addWidget(self.list)
        lay.addWidget(self.old_box)
        for pid, p in sorted(tree.people.items(), key=lambda kv: kv[1].display().lower()):
            if pid in exclude:
                continue
            it = QListWidgetItem(f"{p.display()}  {p.years()}")
            it.setData(Qt.ItemDataRole.UserRole, pid)
            self.list.addItem(it)
        self.filter.textChanged.connect(self._filter)
        for r in (self.r_new, self.r_old, self.r_none):
            if r:
                r.toggled.connect(self._mode)
        (self.r_none or self.r_new).setChecked(True)
        if allow_none:
            self.r_none.setChecked(True)
        self._mode()

    def _filter(self, t):
        t = t.lower()
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(t not in it.text().lower())

    def _changed(self, on):
        self.change_box.setVisible(on)
        if on and not (self.c_given.text() or self.c_sur.text()):
            self.c_given.setText(self.given.text())      # start from the name at birth
            self.c_sur.setText(self.surname.text())

    def _mode(self):
        self.new_box.setVisible(self.r_new.isChecked())
        self.old_box.setVisible(self.r_old.isChecked())

    def choose(self, pid):
        self.r_old.setChecked(True)
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) == pid:
                self.list.setCurrentRow(i)

    def is_none(self):
        return bool(self.r_none and self.r_none.isChecked())

    def valid(self):
        if self.is_none():
            return True
        if self.r_old.isChecked():
            return self.list.currentItem() is not None
        return bool(self.given.text().strip() or self.surname.text().strip())

    def resolve(self):
        """person id (creating the new person if needed), or '' for nobody"""
        if self.is_none():
            return ""
        if self.r_old.isChecked():
            it = self.list.currentItem()
            return it.data(Qt.ItemDataRole.UserRole) if it else ""
        p = self.tree.add_person(self.given.text().strip(), self.surname.text().strip(), self.sex.currentData())
        p.gender = self.gender.currentText().strip()
        p.birth.date = self.birth.value()
        p.birth.place = self.bplace.text().strip()
        p.deceased = self.dead.isChecked()
        if self.changed.isChecked():
            birth = p.birth_name
            cur = Name(self.c_given.text().strip() or birth.given, self.c_sur.text().strip(), "current")
            p.set_names(birth, cur)
            birth.private = self.private.isChecked() and p.current_name is not birth
            nc = NameChange(self.nc_date.value(), self.nc_place.text().strip(), self.nc_reason.currentText().strip())
            if not nc.empty():
                p.name_changes = [nc]
        return p.id


def rel_combo(current="birth", allowed=None):
    c = QComboBox()
    for r in allowed or REL_TYPES:
        c.addItem(REL_LABEL[r], r)
    c.setCurrentIndex(max(0, c.findData(current)))
    return c


def fit_dialog(d, w=560, h=520):
    scr = QApplication.primaryScreen().availableGeometry()
    d.resize(min(w, scr.width() - 40), min(h, scr.height() - 60))


# =============================================================================================
# Dialogs
# =============================================================================================
def sex_combo(current="U"):
    c = QComboBox()
    for code, lab in SEX_AT_BIRTH:
        c.addItem(lab, code)
    c.setCurrentIndex(max(0, c.findData(current)))
    return c


def gender_combo(current=""):
    c = QComboBox()
    c.setEditable(True)
    c.addItems(GENDERS)
    c.lineEdit().setPlaceholderText("not recorded — pick or type your own words")
    c.setCurrentText(current)
    return c


def pronoun_combo(current=""):
    c = QComboBox()
    c.setEditable(True)
    c.addItems(PRONOUNS)
    c.lineEdit().setPlaceholderText("not recorded")
    c.setCurrentText(current)
    return c


class PersonDialog(QDialog):
    def __init__(self, parent, tree, person):
        super().__init__(parent)
        self.tree, self.p = tree, person
        self.setWindowTitle(f"Edit {person.display()}")
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        lay = QVBoxLayout(body)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        bn, cn = person.birth_name, person.current_name
        # name at birth
        gb = QGroupBox("Name at birth")
        f = QFormLayout(gb)
        self.b_given, self.b_sur, self.b_suf = QLineEdit(bn.given), QLineEdit(bn.surname), QLineEdit(bn.suffix)
        f.addRow("Given names", self.b_given)
        f.addRow("Last name at birth", self.b_sur)
        f.addRow("Suffix (Jr., III…)", self.b_suf)
        self.private = QCheckBox("Keep this name private")
        self.private.setChecked(bn.private)
        self.private.setToolTip("Only shown here, in this window. Everywhere else FamilyShrub shows the current "
                                "name, and Export for sharing leaves this name out. Your own family file keeps it.")
        f.addRow("", self.private)
        lay.addWidget(gb)
        # current name
        gc = QGroupBox("Current name")
        f = QFormLayout(gc)
        self.same = QCheckBox("Same as the name at birth")
        self.same.setChecked(cn is bn)
        self.c_given = QLineEdit(cn.given if cn is not bn else "")
        self.c_sur = QLineEdit(cn.surname if cn is not bn else "")
        self.c_suf = QLineEdit(cn.suffix if cn is not bn else "")
        self.nick = QLineEdit(cn.nickname or bn.nickname)
        f.addRow("", self.same)
        f.addRow("Given names", self.c_given)
        f.addRow("Current last name", self.c_sur)
        f.addRow("Suffix", self.c_suf)
        f.addRow("Known as (nickname)", self.nick)
        lay.addWidget(gc)
        # the change from the name at birth to the current name
        nc = person.name_changes[0] if person.name_changes else NameChange()
        self.gch = QGroupBox("Name change")
        f = QFormLayout(self.gch)
        self.nc_date = DateEdit(nc.date)
        self.nc_reason = QComboBox()
        self.nc_reason.setEditable(True)
        self.nc_reason.addItems(NAME_CHANGE_REASONS)
        self.nc_reason.setCurrentText(nc.reason)
        self.nc_place = QLineEdit(nc.place)
        self.nc_place.setPlaceholderText("where it was made official, e.g. a court or registry office")
        self.nc_note = QLineEdit(nc.note)
        f.addRow("Date", self.nc_date)
        f.addRow("Reason", self.nc_reason)
        f.addRow("Place", self.nc_place)
        f.addRow("Note", self.nc_note)
        hint = QLabel("<small>From the name at birth to the current name. If the name at birth is private, "
                      "leave it out of this note.</small>")
        hint.setWordWrap(True)
        f.addRow(hint)
        lay.addWidget(self.gch)
        self.same.toggled.connect(self._same)
        self._same()
        # other names
        lay.addWidget(QLabel("<b>Other names</b> — earlier married names, a name taken at adoption, "
                             "religious names…"))
        self.names = QTableWidget(0, 3)
        self.names.setHorizontalHeaderLabels(["Kind", "Given names", "Last name"])
        self.names.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.names.setMinimumHeight(90)
        for n in person.names:
            if n is not bn and n is not cn:
                self._add_name(n)
        lay.addWidget(self.names)
        nb = QHBoxLayout()
        b1, b2 = QPushButton("Add a name"), QPushButton("Remove selected name")
        b1.clicked.connect(lambda: self._add_name(Name(type="married")))
        b2.clicked.connect(lambda: self.names.removeRow(self.names.currentRow()) if self.names.currentRow() >= 0 else None)
        nb.addWidget(b1)
        nb.addWidget(b2)
        nb.addStretch()
        lay.addLayout(nb)
        # sex and gender
        gs = QGroupBox("Sex and gender")
        f = QFormLayout(gs)
        self.sex = sex_combo(person.sex)
        self.gender = gender_combo(person.gender)
        self.pron = pronoun_combo(person.pronouns)
        f.addRow("Sex assigned at birth", self.sex)
        f.addRow("Gender", self.gender)
        f.addRow("Pronouns", self.pron)
        hint = QLabel("<small>Relationship words follow the gender when one is recorded (nonbinary and "
                      "other genders get neutral words: parent, sibling, pibling…), otherwise the sex "
                      "assigned at birth.</small>")
        hint.setWordWrap(True)
        f.addRow(hint)
        lay.addWidget(gs)
        # life
        f = QFormLayout()
        self.bdate, self.bplace = DateEdit(person.birth.date), QLineEdit(person.birth.place)
        self.ddate, self.dplace = DateEdit(person.death.date), QLineEdit(person.death.place)
        self.dead = QCheckBox("Has died (even if the date is not known)")
        self.dead.setChecked(person.is_dead())
        self.wt = QLineEdit(person.wikitree_id)
        self.wt.setPlaceholderText("e.g. Clemens-1")
        f.addRow("Birth date", self.bdate)
        f.addRow("Birth place", self.bplace)
        f.addRow("", self.dead)
        f.addRow("Death date", self.ddate)
        f.addRow("Death place", self.dplace)
        f.addRow("WikiTree ID", self.wt)
        lay.addLayout(f)
        lay.addWidget(QLabel("Notes"))
        self.note = QPlainTextEdit(person.note)
        self.note.setMinimumHeight(80)
        lay.addWidget(self.note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        outer.addWidget(bb)
        fit_dialog(self, 640, 640)

    def _same(self):
        on = not self.same.isChecked()
        for w in (self.c_given, self.c_sur, self.c_suf, self.private, self.gch):
            w.setEnabled(on)
        if on and not (self.c_given.text() or self.c_sur.text()):
            self.c_given.setText(self.b_given.text())      # start from the name at birth: change what changed
            self.c_sur.setText(self.b_sur.text())
            self.c_suf.setText(self.b_suf.text())

    def _add_name(self, n):
        r = self.names.rowCount()
        self.names.insertRow(r)
        cb = QComboBox()
        cb.setEditable(True)
        cb.addItems([t for t in NAME_TYPES if t not in ("birth", "current")])
        cb.setCurrentText(n.type or "aka")
        self.names.setCellWidget(r, 0, cb)
        self.names.setItem(r, 1, QTableWidgetItem(n.given))
        self.names.setItem(r, 2, QTableWidgetItem(n.surname))

    def apply(self):
        p = self.p
        birth = Name(self.b_given.text().strip(), self.b_sur.text().strip(), "birth", suffix=self.b_suf.text().strip())
        current = None
        if not self.same.isChecked():
            current = Name(self.c_given.text().strip() or birth.given, self.c_sur.text().strip(), "current",
                           suffix=self.c_suf.text().strip())
        (current or birth).nickname = self.nick.text().strip()
        others = []
        for r in range(self.names.rowCount()):
            g = lambda c: (self.names.item(r, c).text().strip() if self.names.item(r, c) else "")
            kind = self.names.cellWidget(r, 0).currentText().strip().lower() or "aka"
            if kind in ("birth", "current"):
                kind = "aka"
            others.append(Name(g(1), g(2), kind))
        birth.private = self.private.isChecked() and current is not None
        p.set_names(birth, current, others)
        if p.current_name is p.birth_name:
            p.birth_name.private = False               # nothing else to show instead
        nc = NameChange(self.nc_date.value(), self.nc_place.text().strip(),
                        self.nc_reason.currentText().strip(), self.nc_note.text().strip(),
                        p.name_changes[0].extra if p.name_changes else [])
        if p.current_name is p.birth_name and not p.name_changes:
            nc = NameChange()
        p.name_changes = ([nc] if not nc.empty() else []) + p.name_changes[1:]
        if current is not None and p.current_name is p.birth_name:
            p.birth_name.nickname = current.nickname
        p.sex = self.sex.currentData()
        p.gender = self.gender.currentText().strip()
        p.pronouns = self.pron.currentText().strip()
        p.birth.date, p.birth.place = self.bdate.value(), self.bplace.text().strip()
        p.death.date, p.death.place = self.ddate.value(), self.dplace.text().strip()
        p.deceased = self.dead.isChecked() or not p.death.empty()
        p.wikitree_id = self.wt.text().strip()
        p.note = self.note.toPlainText().strip()


class AddRelativeDialog(QDialog):
    """Add a parent, partner, child or sibling of `person`, asking how they are related."""

    def __init__(self, parent, tree, person, kind):
        super().__init__(parent)
        self.tree, self.p, self.kind = tree, person, kind
        name = person.display()
        self.setWindowTitle({"parent": f"Add a parent of {name}", "partner": f"Add a partner of {name}",
                             "child": f"Add a child of {name}", "sibling": f"Add a brother or sister of {name}"}[kind])
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        lay = QVBoxLayout(body)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        default_sex = "U"
        self.picker = PersonPicker(tree, exclude={person.id}, default_sex=default_sex)
        box = QGroupBox({"parent": "Who is the parent?", "partner": "Who is the partner?",
                         "child": "Who is the child?", "sibling": "Who is the brother or sister?"}[kind])
        QVBoxLayout(box).addWidget(self.picker)
        lay.addWidget(box)
        f = QFormLayout()
        self.rel = self.other = self.other_rel = self.fam_choice = None
        if kind == "parent":
            self.rel = rel_combo("birth")
            f.addRow(f"This person is {name}'s", self._with_suffix(self.rel, "parent"))
            self.other = QComboBox()
            self.other.addItem("(no other parent in this family / add later)", "")
            for par, rel, fam, _l in tree.parents(person.id):
                self.other.addItem(f"{tree.people[par].display()} ({rel_word(rel, tree.people[par].kin_sex())})", par)
            f.addRow("Together with", self.other)
            lay.addWidget(QLabel("<small>A birth father and an adoptive father are each added as their own "
                                 "parent; choosing the same mother for both puts {0} in two families — "
                                 "the birth family and the adoptive family.</small>".format(html.escape(name))))
        elif kind == "partner":
            self.married = QCheckBox("Married")
            self.mdate, self.mplace = DateEdit(), QLineEdit()
            self.divorced = QCheckBox("Divorced / separated")
            f.addRow("", self.married)
            f.addRow("Marriage date", self.mdate)
            f.addRow("Marriage place", self.mplace)
            f.addRow("", self.divorced)
        elif kind == "child":
            self.rel = rel_combo("birth")
            f.addRow(f"{name} is this child's", self._with_suffix(self.rel, "parent"))
            self.other = QComboBox()
            self.other.addItem("(no other parent / add later)", "")
            for other, fam in tree.partners(person.id):
                self.other.addItem(tree.people[other].display(), other)
            self.other_rel = rel_combo("birth")
            f.addRow("Other parent", self.other)
            f.addRow("…who is this child's", self._with_suffix(self.other_rel, "parent"))
            self.other.currentIndexChanged.connect(lambda: self.other_rel.setEnabled(bool(self.other.currentData())))
            self.other_rel.setEnabled(False)
        elif kind == "sibling":
            self.fam_choice = QComboBox()
            for fam, link in tree.families_as_child(person.id):
                ps = " & ".join(tree.people[x].display() for x in fam.partners()) or "(no parents named)"
                self.fam_choice.addItem(ps, fam.id)
            if not self.fam_choice.count():
                lay.addWidget(QLabel(f"{html.escape(name)} has no parents in the tree yet. Add a parent first "
                                     "(siblings are linked through shared parents)."))
            f.addRow("Shares the family of", self.fam_choice)
            self.rel1, self.rel2 = rel_combo("birth"), rel_combo("birth")
            self.l1, self.l2 = QLabel(), QLabel()
            f.addRow(self.l1, self.rel1)
            f.addRow(self.l2, self.rel2)
            self.fam_choice.currentIndexChanged.connect(self._sib_labels)
            self._sib_labels()
        if kind in ("parent", "child", "sibling"):
            self.date = DateEdit()
            f.addRow("Adoption / placement date", self.date)
        lay.addLayout(f)
        lay.addStretch()
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        outer.addWidget(bb)
        fit_dialog(self, 600, 560)

    def _with_suffix(self, combo, word):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(combo)
        h.addWidget(QLabel(word))
        h.addStretch()
        return w

    def _sib_labels(self):
        fam = self.tree.families.get(self.fam_choice.currentData() or "")
        for slot, lab, combo in ((1, self.l1, self.rel1), (2, self.l2, self.rel2)):
            pid = fam.partner_at(slot) if fam else ""
            lab.setText(f"…and {self.tree.people[pid].display()} is their" if pid else "")
            combo.setVisible(bool(pid))

    def _ok(self):
        if not self.picker.valid():
            QMessageBox.information(self, "FamilyShrub", "Give the new person a name, or pick someone from the list.")
            return
        if self.kind == "sibling" and not self.fam_choice.count():
            self.reject()
            return
        self.accept()

    def apply(self):
        t, me = self.tree, self.p.id
        who = self.picker.resolve()
        date = self.date.value() if hasattr(self, "date") else ""
        if self.kind == "parent":
            other = self.other.currentData()
            if other:
                # keep the other parent's existing relation in the family they share
                orel = next((r for par, r, *_ in t.parents(me) if par == other), "birth")
                fam = t.family_of(who, other)
                fam, link = t.add_parent(me, who, self.rel.currentData(), other, orel)
            else:
                fam, link = t.add_parent(me, who, self.rel.currentData())
            if date:
                link.date = date
        elif self.kind == "partner":
            fam = t.family_of(me, who) or t.add_family(*((who, me) if self.p.kin_sex("gender") == "F" else (me, who)))
            fam.married = self.married.isChecked() or bool(self.mdate.value())
            fam.marriage.date, fam.marriage.place = self.mdate.value(), self.mplace.text().strip()
            fam.divorced = self.divorced.isChecked()
        elif self.kind == "child":
            other = self.other.currentData()
            if other:
                fam = t.family_of(me, other)
            else:
                fam = t.family_of(me, "") or t.add_family(*(("", me) if self.p.kin_sex("gender") == "F" else (me, "")))
            link = t.add_child_link(fam, who)
            link.set_rel(fam.slot_of(me), self.rel.currentData())
            if other:
                link.set_rel(fam.slot_of(other), self.other_rel.currentData())
            link.date = date
        elif self.kind == "sibling":
            fam = t.families[self.fam_choice.currentData()]
            link = t.add_child_link(fam, who, self.rel1.currentData(), self.rel2.currentData())
            link.date = date
        return who


class RelationsDialog(QDialog):
    """Change how `person` is related to each of their parents."""

    def __init__(self, parent, tree, person):
        super().__init__(parent)
        self.tree, self.p = tree, person
        self.setWindowTitle(f"Parents of {person.display()}")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Each row is one parent link. Change the kind of relation, the adoption or "
                             "placement date, or remove the link (the person stays in the tree)."))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Family", "Parent", "Relation", "Date", ""])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.rows = []
        for fam, link in tree.families_as_child(person.id):
            for slot in (1, 2):
                par = fam.partner_at(slot)
                if not par:
                    continue
                r = self.table.rowCount()
                self.table.insertRow(r)
                self.table.setItem(r, 0, QTableWidgetItem(" & ".join(tree.people[x].display() for x in fam.partners())))
                self.table.setItem(r, 1, QTableWidgetItem(tree.people[par].display()))
                combo = rel_combo(link.rel_for(slot))
                self.table.setCellWidget(r, 2, combo)
                de = QLineEdit(link.date)
                self.table.setCellWidget(r, 3, de)
                rm = QCheckBox("remove")
                self.table.setCellWidget(r, 4, rm)
                self.rows.append((fam, link, slot, par, combo, de, rm))
        lay.addWidget(self.table)
        self.note_hint = QLabel()
        lay.addWidget(self.note_hint)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        fit_dialog(self, 760, 360)

    def apply(self):
        removals = []
        for fam, link, slot, par, combo, de, rm in self.rows:
            link.set_rel(slot, combo.currentData())
            link.date = to_gedcom_date(de.text())
            if rm.isChecked():
                removals.append((fam, par))
        for fam, par in removals:
            if fam.id in self.tree.families:
                self.tree.remove_parent_link(self.p.id, par, fam)


class FamilyDialog(QDialog):
    def __init__(self, parent, tree, fam):
        super().__init__(parent)
        self.tree, self.f = tree, fam
        names = " & ".join(tree.people[x].display() for x in fam.partners())
        self.setWindowTitle(f"Partnership: {names}")
        f = QFormLayout(self)
        self.married = QCheckBox("Married")
        self.married.setChecked(fam.married)
        self.mdate, self.mplace = DateEdit(fam.marriage.date), QLineEdit(fam.marriage.place)
        self.div = QCheckBox("Divorced / separated")
        self.div.setChecked(fam.divorced)
        self.ddate = DateEdit(fam.divorce.date)
        self.note = QPlainTextEdit(fam.note)
        self.note.setMaximumHeight(90)
        f.addRow("", self.married)
        f.addRow("Marriage date", self.mdate)
        f.addRow("Marriage place", self.mplace)
        f.addRow("", self.div)
        f.addRow("Divorce date", self.ddate)
        f.addRow("Notes", self.note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        fit_dialog(self, 560, 360)

    def apply(self):
        f = self.f
        f.married = self.married.isChecked() or bool(self.mdate.value() or self.mplace.text().strip())
        f.marriage.date, f.marriage.place = self.mdate.value(), self.mplace.text().strip()
        f.divorced = self.div.isChecked() or bool(self.ddate.value())
        f.divorce.date = self.ddate.value()
        f.note = self.note.toPlainText().strip()


class CompareDialog(QDialog):
    def __init__(self, parent, person, wt_profile):
        super().__init__(parent)
        self.p, self.wp = person, wt_profile
        self.setWindowTitle(f"Compare {person.display()} with WikiTree {wt_profile.get('Name')}")
        lay = QVBoxLayout(self)
        self.rows = wikitree.diff(person, wt_profile)
        if not self.rows:
            lay.addWidget(QLabel("Your entry and WikiTree agree on names, sex, dates and places."))
        else:
            lay.addWidget(QLabel("Tick the WikiTree values you want to copy into your tree."))
        self.table = QTableWidget(len(self.rows), 4)
        self.table.setHorizontalHeaderLabels(["Use", "Field", "Yours", "WikiTree"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.checks = []
        for r, (label, a, b) in enumerate(self.rows):
            cb = QCheckBox()
            cb.setChecked(not a)
            self.table.setCellWidget(r, 0, cb)
            self.checks.append(cb)
            for c, v in ((1, label), (2, a or "—"), (3, b)):
                self.table.setItem(r, c, QTableWidgetItem(v))
        if self.rows:
            lay.addWidget(self.table)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        fit_dialog(self, 700, 380)

    def apply(self):
        n = 0
        for (label, a, b), cb in zip(self.rows, self.checks):
            if cb.isChecked():
                wikitree.apply_field(self.p, label, b)
                n += 1
        return n


class LoginDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Sign in to WikiTree")
        f = QFormLayout(self)
        f.addRow(QLabel("Signing in lets FamilyShrub read private WikiTree profiles that you are on the\n"
                        "Trusted List of (usually your living relatives). Your password is sent to\n"
                        "WikiTree once and is never saved."))
        self.email = QLineEdit()
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        f.addRow("Email", self.email)
        f.addRow("Password", self.pw)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)


class AddFileDialog(QDialog):
    """Match the people of another GEDCOM with people already in the tree before adding them."""

    def __init__(self, parent, tree, src, path):
        super().__init__(parent)
        self.tree, self.src = tree, src
        self.setWindowTitle(f"Add people from {os.path.basename(path)}")
        lay = QVBoxLayout(self)
        sug = gedcom.suggest_matches(tree, src)
        sure = gedcom.confident_matches(tree, src)
        lay.addWidget(QLabel(f"{len(src.people)} people and {len(src.families)} families in this file. "
                             "If someone is already in your tree, choose them so they are not added twice "
                             "(their empty fields are filled in and their family links added)."))
        self.table = QTableWidget(len(src.people), 2)
        self.table.setHorizontalHeaderLabels(["In the file", "In your tree"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.combos = {}
        order = sorted(src.people, key=lambda x: (x not in sug, src.people[x].display().lower()))
        for r, sid in enumerate(order):
            sp = src.people[sid]
            self.table.setItem(r, 0, QTableWidgetItem(f"{sp.display()}  {sp.years()}"))
            cb = QComboBox()
            cb.addItem("Add as a new person", "")
            for did in sug.get(sid, []):
                dp = tree.people[did]
                cb.addItem(f"Same as {dp.display()} {dp.years()}", did)
            if sid in sure:
                cb.setCurrentIndex(max(0, cb.findData(sure[sid])))
            self.table.setCellWidget(r, 1, cb)
            self.combos[sid] = cb
        lay.addWidget(self.table)
        row = QHBoxLayout()
        self.cite = QCheckBox("Cite the file as the source of the people it adds:")
        self.cite.setChecked(True)
        self.title = QLineEdit(os.path.basename(path))
        row.addWidget(self.cite)
        row.addWidget(self.title, 1)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        fit_dialog(self, 760, 560)

    def apply(self):
        matches = {sid: cb.currentData() for sid, cb in self.combos.items() if cb.currentData()}
        title = self.title.text().strip() if self.cite.isChecked() else ""
        return gedcom.merge_into(self.tree, self.src, matches, title)


class MergeDialog(QDialog):
    def __init__(self, parent, tree, person):
        super().__init__(parent)
        self.setWindowTitle(f"Merge a duplicate into {person.display()}")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Pick the duplicate. Its names, facts and family links move to "
                             f"{html.escape(person.display())}; {html.escape(person.display())}'s own "
                             "facts win where both have one."))
        self.picker = PersonPicker(tree, exclude={person.id})
        self.picker.r_old.setChecked(True)
        self.picker.r_new.setVisible(False)
        lay.addWidget(self.picker)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        fit_dialog(self, 520, 420)


# =============================================================================================
# The shrub diagram
# =============================================================================================
BOX_W, BOX_H, GAP_X, GAP_Y = 150, 46, 16, 46
COUPLE_GAP = 90         # between partners: room for their children's line to drop from the middle


class ShrubView(QGraphicsView):
    personClicked = pyqtSignal(str)
    personActivated = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.scene_ = QGraphicsScene(self)
        self.setScene(self.scene_)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.generations = 3
        self.items = {}

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.scale(f, f)
        else:
            super().wheelEvent(e)

    def mousePressEvent(self, e):
        it = self.itemAt(e.position().toPoint())
        while it is not None and it.data(0) is None:
            it = it.parentItem()
        if it is not None and e.button() == Qt.MouseButton.LeftButton:
            self.personClicked.emit(it.data(0))
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        it = self.itemAt(e.position().toPoint())
        while it is not None and it.data(0) is None:
            it = it.parentItem()
        if it is not None:
            self.personActivated.emit(it.data(0))

    # ---- layout --------------------------------------------------------------------------
    def _parents_sorted(self, tree, pid):
        seen, out = set(), []
        order = {r: i for i, r in enumerate(REL_TYPES)}
        for par, rel, fam, link in sorted(tree.parents(pid), key=lambda x: (order.get(x[1], 9),
                                                                              tree.people[x[0]].kin_sex() != "M")):
            if par not in seen:
                seen.add(par)
                out.append((par, rel))
        return out

    def _width(self, tree, pid, gen, memo):
        if gen >= self.generations:
            return 1
        ps = self._parents_sorted(tree, pid)
        if not ps:
            return 1
        w = sum(self._width(tree, par, gen + 1, memo) for par, _ in ps)
        return max(1, w)

    def show_person(self, tree, pid):
        sc = self.scene_
        sc.clear()
        self.items = {}
        if not pid or pid not in tree.people:
            return
        unit = BOX_W + GAP_X
        # ancestors: generation 0 = the person, drawn at y=0, parents above (negative y)
        def place(p, gen, x0):
            w = self._width(tree, p, gen, None)
            cx = x0 + w * unit / 2
            y = -gen * (BOX_H + GAP_Y)
            box = self._box(tree, p, cx, y, focus=(gen == 0))
            if gen < self.generations:
                x = x0
                ps = self._parents_sorted(tree, p)
                for k, (par, rel) in enumerate(ps):
                    pw = self._width(tree, par, gen + 1, None)
                    pcx = place(par, gen + 1, x)
                    # each parent's line meets the child at its own point and height, so
                    # birth and adoptive lines never run on top of each other
                    off = (k - (len(ps) - 1) / 2) * min(26, (BOX_W - 20) / max(1, len(ps)))
                    self._edge(QPointF(pcx, y - GAP_Y - BOX_H / 2), QPointF(cx + off, y - BOX_H / 2), rel,
                               REL_LABEL[rel] if rel != "birth" else "", frac=0.3 + 0.4 * k / max(1, len(ps) - 1))
                    x += pw * unit
            return cx
        cx = place(pid, 0, 0)
        # partners beside the person (first to the right, then alternately left and right),
        # each couple's children below the middle of the line joining them
        y_child = BOX_H + GAP_Y
        mid_of = {}                                       # family id -> x where its children hang
        right = left = 0
        for k, (other, fam) in enumerate(tree.partners(pid)):
            if k % 2 == 0:
                right += 1
                px = cx + right * (BOX_W + COUPLE_GAP)
                a, b = cx + BOX_W / 2, px - BOX_W / 2
            else:
                left += 1
                px = cx - left * (BOX_W + COUPLE_GAP)
                a, b = cx - BOX_W / 2, px + BOX_W / 2
            self._box(tree, other, px, 0)
            path = QPainterPath(QPointF(a, 0))
            path.lineTo(b, 0)
            pen = QPen(QColor("#555"), 2, Qt.PenStyle.SolidLine if not fam.divorced else Qt.PenStyle.DashLine)
            self.scene_.addPath(path, pen)
            mid_of[fam.id] = (a + b) / 2
        children, seen = [], {}
        for ch, rel, fam in tree.children(pid):            # one box per child, birth link preferred
            if ch not in seen:
                seen[ch] = len(children)
                children.append((ch, rel, fam))
            elif rel == "birth":
                children[seen[ch]] = (ch, rel, fam)
        # group by the couple (or the person alone), keep groups in left-to-right order,
        # centre each group under its couple and push groups apart when they would overlap
        groups = {}
        for ch, rel, fam in children:
            key = fam.id if fam is not None and fam.id in mid_of else ""
            groups.setdefault(key, []).append((ch, rel, fam))
        order = sorted(groups, key=lambda kf: mid_of.get(kf, cx))
        next_free = None
        for kf in order:
            kids = sorted(groups[kf], key=lambda c: date_sort_key(tree.people[c[0]].birth.date))
            top = QPointF(mid_of[kf], 0) if kf else QPointF(cx, BOX_H / 2)
            width = len(kids) * unit - GAP_X
            start = top.x() - width / 2 + BOX_W / 2
            if next_free is not None and start - BOX_W / 2 < next_free:
                start = next_free + BOX_W / 2
            for i, (ch, rel, fam) in enumerate(kids):
                chx = start + i * unit
                self._box(tree, ch, chx, y_child)
                self._edge(top, QPointF(chx, y_child - BOX_H / 2), rel, REL_LABEL[rel] if rel != "birth" else "",
                           frac=0.6 if kf else 0.5)
            next_free = start + (len(kids) - 1) * unit + BOX_W / 2 + GAP_X
        self._legend()
        sc.setSceneRect(sc.itemsBoundingRect().adjusted(-30, -30, 30, 30))
        self.centerOn(self.items.get(pid, (0, 0))[0] if pid in self.items else QPointF(0, 0))

    def _box(self, tree, pid, cx, cy, focus=False):
        p = tree.people[pid]
        r = QGraphicsRectItem(QRectF(cx - BOX_W / 2, cy - BOX_H / 2, BOX_W, BOX_H))
        r.setBrush(QBrush(QColor(SEX_FILL.get(p.kin_sex(), "#eee"))))
        r.setPen(QPen(QColor("#222" if focus else "#888"), 3 if focus else 1))
        r.setData(0, pid)
        sg = p.sex_gender_text(long=True)
        r.setToolTip(f"{p.display()} {p.years()}" + (f"\n{sg}" if sg else "") + "\nDouble-click to edit")
        self.scene_.addItem(r)
        fm = QFontMetrics(QFont())
        name = fm.elidedText(p.display(), Qt.TextElideMode.ElideRight, BOX_W - 10)
        t = QGraphicsSimpleTextItem(name, r)
        f = QFont()
        f.setBold(focus)
        t.setFont(f)
        t.setPos(cx - t.boundingRect().width() / 2, cy - BOX_H / 2 + 4)
        y = QGraphicsSimpleTextItem(p.years() or " ", r)
        y.setBrush(QBrush(QColor("#555")))
        y.setPos(cx - y.boundingRect().width() / 2, cy + 2)
        self.items[pid] = (QPointF(cx, cy), r)
        return r

    def _edge(self, a, b, rel, label, frac=0.5):
        style, colour = REL_STYLE.get(rel, REL_STYLE["unknown"])
        path = QPainterPath(a)
        midy = a.y() + (b.y() - a.y()) * frac
        path.lineTo(a.x(), midy)
        path.lineTo(b.x(), midy)
        path.lineTo(b.x(), b.y())
        it = QGraphicsPathItem(path)
        it.setPen(QPen(QColor(colour), 2.4, style))
        it.setZValue(-1)
        self.scene_.addItem(it)
        if label:
            t = self.scene_.addSimpleText(label)
            t.setBrush(QBrush(QColor(colour)))
            f = QFont()
            f.setPointSizeF(f.pointSizeF() * 0.85)
            f.setItalic(True)
            t.setFont(f)
            t.setPos(a.x() + 4, a.y() + 2)

    def _legend(self):
        br = self.scene_.itemsBoundingRect()
        x, y = br.left(), br.bottom() + 30
        for rel in ("birth", "adopted", "step", "foster", "guardian", "unknown"):
            style, colour = REL_STYLE[rel]
            path = QPainterPath(QPointF(x, y))
            path.lineTo(x + 36, y)
            self.scene_.addPath(path, QPen(QColor(colour), 2.4, style))
            t = self.scene_.addSimpleText(REL_LABEL[rel])
            t.setPos(x + 42, y - t.boundingRect().height() / 2)
            x += 42 + t.boundingRect().width() + 24
        for label, style in (("Partners", Qt.PenStyle.SolidLine), ("Divorced", Qt.PenStyle.DashLine)):
            path = QPainterPath(QPointF(x, y))
            path.lineTo(x + 36, y)
            self.scene_.addPath(path, QPen(QColor("#555"), 2, style))
            t = self.scene_.addSimpleText(label)
            t.setPos(x + 42, y - t.boundingRect().height() / 2)
            x += 42 + t.boundingRect().width() + 24


# =============================================================================================
# WikiTree worker
# =============================================================================================
class WTWorker(QThread):
    done = pyqtSignal(object, object)       # (result, error text)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(), None)
        except wikitree.WikiTreeError as e:
            self.done.emit(None, str(e))
        except Exception as e:                       # network oddities
            self.done.emit(None, f"{type(e).__name__}: {e}")



class WTCheckWorker(QThread):
    """Look everyone up on WikiTree, one person at a time (read-only)."""
    result = pyqtSignal(object)
    progress = pyqtSignal(int, int, str)

    def __init__(self, api, tree, people, pause=0.4):
        super().__init__()
        self.api, self.tree, self.people, self.pause = api, tree, people, pause
        self.stop = False
        self.error = ""

    def run(self):
        import time
        fails = 0
        for n, p in enumerate(self.people):
            if self.stop:
                break
            self.progress.emit(n, len(self.people), p.display())
            try:
                r = wikitree.check_person(self.api, self.tree, p)
                fails = 0
            except wikitree.WikiTreeError as e:
                fails += 1
                r = wikitree.CheckResult(p.id, "Error", note=str(e))
                if fails >= 3:
                    self.error = str(e)
                    self.result.emit(r)
                    break
            except Exception as e:                       # one odd profile should not end the run
                r = wikitree.CheckResult(p.id, "Error", note=f"{type(e).__name__}: {e}")
            self.result.emit(r)
            if r.status != wikitree.CheckResult.SKIPPED and not self.stop:
                time.sleep(self.pause)                   # go gently on WikiTree's servers
        self.progress.emit(len(self.people), len(self.people), "")


class WTCheckDialog(QDialog):
    """Person ▸ Check everyone against WikiTree: a report of likely WikiTree profiles and
    where they differ from your tree.  Nothing in the tree changes unless you click Link or
    copy values in Compare."""
    COLOURS = {"Linked": "#1b7a3a", "Likely match": "#222222", "Possible match": "#777777",
               "Not found": "#777777", "Skipped": "#999999", "Error": "#b00020"}
    FILTERS = [("Everyone checked", lambda r: r.status not in ("Skipped",)),
               ("WikiTree disagrees and cites sources", lambda r: r.key and r.disagrees and r.sourced),
               ("WikiTree disagrees", lambda r: r.key and r.disagrees),
               ("WikiTree only adds detail", lambda r: r.adds_only),
               ("WikiTree agrees", lambda r: r.key and not (r.diffs or r.parents)),
               ("Likely and linked only", lambda r: r.status in ("Linked", "Likely match")),
               ("Possible matches", lambda r: r.status == "Possible match"),
               ("Not found", lambda r: r.status in ("Not found", "Error")),
               ("Skipped (living, private, unnamed)", lambda r: r.status == "Skipped")]

    def __init__(self, main):
        super().__init__(main)
        self.main, self.tree = main, main.tree
        self.results = main.__dict__.setdefault("wt_check_results", {})
        self.worker = None
        self.setWindowTitle("Check against WikiTree")
        lay = QVBoxLayout(self)
        intro = QLabel("Looks up everyone who is not living on WikiTree (oldest first), finds the profile that fits "
                       "best, and shows what WikiTree says about them. A close fit can still be someone else: tick "
                       "<b>Use</b> only on matches you have checked, then <b>Bring in ticked</b> fills just their "
                       "empty fields. WikiTree is a "
                       "collaborative family tree, not proof: agreement does not confirm an entry and a "
                       "difference does not make yours wrong. What counts is the <b>sources</b> a profile cites; "
                       "open it to see them. <b>Nothing in your tree changes</b> unless you click Link or copy "
                       "values in Compare. Sign in on the WikiTree tab first to include private profiles you are "
                       "on the Trusted List of.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        top = QHBoxLayout()
        self.start_btn = QPushButton("Start")
        self.start_btn.clicked.connect(self.start)
        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        self.filter = QComboBox()
        for lab, _f in self.FILTERS:
            self.filter.addItem(lab)
        self.filter.currentIndexChanged.connect(self.fill)
        top.addWidget(self.start_btn)
        top.addWidget(self.bar, 1)
        top.addWidget(QLabel("Show:"))
        top.addWidget(self.filter)
        lay.addLayout(top)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Use", "Person", "Years", "Fit", "WikiTree profile",
                                              "What WikiTree says", "WikiTree's sources"])
        tips = ["Tick the matches you have checked and know are the same person, then click "
                "Bring in ticked. Unticked rows are never used.", "", "",
                "How closely the WikiTree profile's name, dates and places fit your person. A close fit can "
                "still be a different person: only you can confirm it. Says nothing about which tree is right.",
                "",
                "Agrees, or each name, date, place or parent where WikiTree says something different.",
                "Citations in the WikiTree profile's biography (a rough count). Other family trees "
                "(Ancestry member trees, FamilySearch tree, Geni…) are not independent evidence."]
        for c, tip in enumerate(tips):
            if tip:
                self.table.horizontalHeaderItem(c).setToolTip(tip)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        for c, w in ((0, 40), (1, 160), (2, 75), (3, 75), (4, 200), (6, 165)):
            self.table.setColumnWidth(c, w)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(True)
        self.table.cellDoubleClicked.connect(lambda r, c: self.open_profile())
        self.table.itemSelectionChanged.connect(self._buttons)
        self.table.itemChanged.connect(self._ticked)
        hh.sectionResized.connect(lambda *_: self.table.resizeRowsToContents())
        lay.addWidget(self.table, 1)
        self.counts = QLabel()
        lay.addWidget(self.counts)
        bb = QHBoxLayout()
        self.b_open = QPushButton("Open on WikiTree")
        self.b_show = QPushButton("Show in my tree")
        self.b_cmp = QPushButton("Compare and copy…")
        self.b_link = QPushButton("Link to this profile")
        self.b_take = QPushButton("Bring in ticked…")
        self.b_take.setToolTip("For each ticked match: save the WikiTree link and fill in that person's EMPTY "
                               "fields from WikiTree. Nothing you have is replaced, and no relatives are added.")
        self.b_take.clicked.connect(self.bring_in)
        self.b_par = QPushButton("WikiTree parents…")
        self.b_par.setToolTip("For a linked person: offer the parents named on their WikiTree profile, one at a "
                              "time. Parents already in your tree are linked; new ones are added only if you tick them.")
        self.b_par.clicked.connect(self.parents)
        self.b_save = QPushButton("Save report…")
        close = QPushButton("Close")
        self.b_open.clicked.connect(self.open_profile)
        self.b_show.clicked.connect(self.show_person)
        self.b_cmp.clicked.connect(self.compare)
        self.b_link.clicked.connect(self.link)
        self.b_save.clicked.connect(self.save_report)
        close.clicked.connect(self.close)
        self.b_link.setToolTip("Save this WikiTree ID on the person (a likely or possible match you have "
                               "checked). Fills nothing else in.")
        for b in (self.b_take, self.b_par, self.b_open, self.b_show, self.b_cmp, self.b_link, self.b_save):
            bb.addWidget(b)
        bb.addStretch()
        bb.addWidget(close)
        lay.addLayout(bb)
        fit_dialog(self, 1150, 700)
        if self.results:
            self.start_btn.setText("Check again")
            self.bar.setFormat("Results from the last check")
        self.fill()

    # ---- running -------------------------------------------------------------------------
    def start(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop = True
            self.start_btn.setEnabled(False)
            self.start_btn.setText("Stopping…")
            return
        ppl = wikitree.check_order(self.tree)
        todo = [p for p in ppl if not wikitree.maybe_living(self.tree, p) and not p.birth_name.private]
        mins = max(1, round(len(todo) * 1.2 / 60))
        if QMessageBox.question(self, "Check against WikiTree",
                                f"Look up {len(todo)} people on WikiTree (about {mins} minute(s)); "
                                f"{len(ppl) - len(todo)} who may be living or have private names are skipped "
                                "and nothing about them is sent.") != QMessageBox.StandardButton.Yes:
            return
        self.results.clear()
        for p in ppl:
            if p not in todo:
                note = "private name" if p.birth_name.private else "may be living"
                self.results[p.id] = wikitree.CheckResult(p.id, "Skipped", note=note)
        self.fill()
        self.worker = WTCheckWorker(self.main.wt, self.tree, todo)
        self.worker.result.connect(self._got)
        self.worker.progress.connect(self._progress)
        self.worker.finished.connect(self._done)
        self.start_btn.setText("Stop")
        self.worker.start()

    def _progress(self, n, total, name):
        self.bar.setMaximum(max(1, total))
        self.bar.setValue(n)
        self.bar.setFormat(f"{n} of {total}" + (f" — {name}" if name else ""))

    def _got(self, r):
        self.results[r.pid] = r
        if self.FILTERS[self.filter.currentIndex()][1](r):
            self._add_row(r)
        self._count()

    def _done(self):
        self.start_btn.setEnabled(True)
        self.start_btn.setText("Check again")
        msg = "Stopped" if self.worker.stop else "Finished"
        if self.worker.error:
            msg = f"Stopped: {self.worker.error}"
        self.bar.setFormat(msg)
        self.fill()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self.table.resizeRowsToContents)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.table.resizeRowsToContents)

    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            self.worker.stop = True
            self.worker.wait(15000)
        super().closeEvent(e)

    def reject(self):
        self.close()

    # ---- table ---------------------------------------------------------------------------
    def fill(self):
        self.table.setRowCount(0)
        keep = self.FILTERS[self.filter.currentIndex()][1]
        order = {p.id: i for i, p in enumerate(wikitree.check_order(self.tree))}
        for r in sorted(self.results.values(), key=lambda r: order.get(r.pid, 1e9)):
            if r.pid in self.tree.people and keep(r):
                self._add_row(r)
        self._count()
        self._buttons()

    def _add_row(self, r):
        p = self.tree.people[r.pid]
        row = self.table.rowCount()
        self.table.insertRow(row)
        status = {"Likely match": "Close fit", "Possible match": "Loose fit"}.get(r.status, r.status)
        cells = ["", p.display(), p.years(), status, r.desc or "", r.comparison(), r.sources_text()]
        if r.key and r.note:
            cells[5] = (cells[5] + "\n[" + r.note + "]").strip()
        self.table.blockSignals(True)
        for c, v in enumerate(cells):
            it = QTableWidgetItem(v)
            if v:
                it.setToolTip(v)
            if c == 3:
                it.setForeground(QBrush(QColor(self.COLOURS.get(r.status, "#000"))))
            if c == 0:
                it.setData(Qt.ItemDataRole.UserRole, r.pid)
                if r.key and r.profile is not None and r.status != "Skipped":
                    it.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                    it.setCheckState(Qt.CheckState.Checked if getattr(r, "accepted", False) else Qt.CheckState.Unchecked)
                else:
                    it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(row, c, it)
        self.table.blockSignals(False)
        self.table.resizeRowToContents(row)

    def _ticked(self, it):
        if it.column() != 0:
            return
        r = self.results.get(it.data(Qt.ItemDataRole.UserRole))
        if r is not None:
            r.accepted = it.checkState() == Qt.CheckState.Checked
        self._buttons()

    def _count(self):
        from collections import Counter
        c = Counter(r.status for r in self.results.values())
        found = [r for r in self.results.values() if r.key]
        agree = sum(1 for r in found if not (r.diffs or r.parents))
        dis = [r for r in found if r.disagrees]
        adds = sum(1 for r in found if r.adds_only)
        lab = {"Likely match": "Close fit", "Possible match": "Loose fit"}
        self.counts.setText(" · ".join(f"{lab.get(k, k)}: {c[k]}" for k in ("Linked", "Likely match", "Possible match",
                                                                         "Not found", "Skipped", "Error") if c[k])
                            + (f"  —  WikiTree agrees: {agree} · only adds detail: {adds} · disagrees: {len(dis)} "
                               f"({sum(r.sourced for r in dis)} of those cite sources)" if found else ""))

    def _cur(self):
        row = self.table.currentRow()
        if row < 0 or not self.table.item(row, 0):
            return None
        return self.results.get(self.table.item(row, 0).data(Qt.ItemDataRole.UserRole))

    def _buttons(self):
        r = self._cur()
        has = bool(r and r.key)
        self.b_open.setEnabled(has)
        self.b_cmp.setEnabled(has and r.profile is not None)
        self.b_link.setEnabled(has and r.status != "Linked")
        self.b_par.setEnabled(bool(has and r.status == "Linked" and r.profile is not None
                                   and r.pid in self.tree.people
                                   and self.tree.people[r.pid].wikitree_id == r.key))
        self.b_show.setEnabled(r is not None)
        self.b_save.setEnabled(bool(self.results))
        n = sum(1 for x in self.results.values() if getattr(x, "accepted", False))
        self.b_take.setEnabled(n > 0)
        self.b_take.setText(f"Bring in ticked ({n})…" if n else "Bring in ticked…")

    # ---- actions -------------------------------------------------------------------------
    def open_profile(self):
        r = self._cur()
        if r and r.url:
            from PyQt6.QtGui import QDesktopServices
            from PyQt6.QtCore import QUrl
            QDesktopServices.openUrl(QUrl(r.url))

    def show_person(self):
        r = self._cur()
        if r:
            self.main.select(r.pid)
            self.main.refresh()

    def bring_in(self):
        """Fill the ticked people's empty fields from their WikiTree profiles, after a preview."""
        picked = [r for r in self.results.values() if getattr(r, "accepted", False) and r.profile is not None
                  and r.pid in self.tree.people]
        if not picked:
            return
        lines, problems = [], []
        for r in picked:
            p = self.tree.people[r.pid]
            other = self.tree.by_wikitree(r.key)
            if other is not None and other.id != p.id:
                problems.append(f"{p.display()}: {r.key} is already linked to {other.display()} (skipped)")
                continue
            fills = wikitree.fill_preview(p, r.profile)
            what = "; ".join(f"{a}: {b}" for a, b in fills) or "nothing empty to fill"
            link = "" if p.wikitree_id == r.key else f"link {r.key}; "
            lines.append(f"• {p.display()} — {link}{what}")
        box = QMessageBox(self)
        box.setWindowTitle("Bring in from WikiTree")
        box.setText(f"For the {len(picked)} match(es) you ticked, FamilyShrub will save the WikiTree link and fill "
                    "in only fields that are empty in your tree. Nothing you have is changed, and no parents, "
                    "partners or children are added. Where WikiTree differs from you, yours is kept (use Compare "
                    "and copy for those).")
        box.setDetailedText("\n".join(lines + ([""] + problems if problems else [])))
        box.setInformativeText("Click Show Details to see every change.")
        box.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        if box.exec() != QMessageBox.StandardButton.Ok:
            return
        self.main.checkpoint()
        done = filled = 0
        for r in picked:
            p = self.tree.people[r.pid]
            try:
                filled += len(wikitree.accept_match(self.tree, p, r.profile))
            except wikitree.WikiTreeError:
                continue
            done += 1
            r.status, r.accepted = "Linked", False
            r.diffs, r.parents = wikitree.compare_profile(self.tree, p, r.profile)
        self.main.changed()
        self.fill()
        self.main.statusBar().showMessage(f"Linked {done} people to WikiTree and filled {filled} empty field(s)", 8000)

    def parents(self):
        """Offer the linked person's WikiTree parents; add or link only the ones ticked."""
        r = self._cur()
        if not r or r.profile is None:
            return
        p = self.tree.people[r.pid]
        offers = wikitree.missing_parents(self.tree, p, r.profile)
        offers = [o for o in offers if not (o[2] is not None and o[2].wikitree_id == o[1]["Name"])]
        if not offers:
            QMessageBox.information(self, "WikiTree parents",
                                    f"Nothing to offer: {p.display()}'s WikiTree parents are already linked in your "
                                    "tree, WikiTree names none, or you have a different parent there (never replaced).")
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            full = {who: self.main.wt.profile(wp["Name"], relatives=False, bio=True) for who, wp, _l in offers}
        except wikitree.WikiTreeError as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "WikiTree", str(e))
            return
        QApplication.restoreOverrideCursor()
        d = QDialog(self)
        d.setWindowTitle(f"WikiTree parents of {p.display()}")
        v = QVBoxLayout(d)
        lab = QLabel("Tick the parents to bring in. A parent already in your tree is linked and only their empty "
                     "fields are filled. A new parent is added with their own WikiTree facts only: no "
                     "grandparents, spouses or siblings come with them.")
        lab.setWordWrap(True)
        v.addWidget(lab)
        boxes = {}
        for who, wp, local in offers:
            fp = full[who]
            src = wikitree.CheckResult("", "", fp["Name"], sources=wikitree.assess_sources(fp.get("bio"))).sources_text()
            what = (f"link to {local.display()} in your tree" if local is not None else "add as a new person")
            cb = QCheckBox(f"{who}: {wikitree.describe(fp)}\n    {what} · WikiTree's sources: {src}")
            boxes[who] = cb
            v.addWidget(cb)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        v.addWidget(bb)
        if d.exec() != QDialog.DialogCode.Accepted or not any(b.isChecked() for b in boxes.values()):
            return
        self.main.checkpoint()
        new = []
        for who, wp, local in offers:
            if not boxes[who].isChecked():
                continue
            if local is not None:
                try:
                    wikitree.accept_match(self.tree, local, full[who])
                except wikitree.WikiTreeError as e:
                    QMessageBox.warning(self, "WikiTree", str(e))
            else:
                new.append(full[who])
        if new:
            before = set(self.tree.people)
            wikitree.add_parents(self.tree, p, r.profile, new)
            for x in set(self.tree.people) - before:
                q = self.tree.people[x]
                if not q.gender and q.sex in ("M", "F"):
                    q.gender = "Man" if q.sex == "M" else "Woman"
        self.main.changed()
        r.diffs, r.parents = wikitree.compare_profile(self.tree, p, r.profile)
        self.fill()

    def link(self):
        r = self._cur()
        if not r or not r.key:
            return
        p = self.tree.people[r.pid]
        other = self.tree.by_wikitree(r.key)
        if other and other.id != p.id:
            QMessageBox.warning(self, "WikiTree", f"{r.key} is already linked to {other.display()}.")
            return
        if QMessageBox.question(self, "Link to WikiTree",
                                f"Link {p.display()} to WikiTree {r.key}?\n{r.desc}\n\n"
                                "Only the WikiTree ID is saved; use Compare and copy for any values.") \
                != QMessageBox.StandardButton.Yes:
            return
        self.main.checkpoint()
        p.wikitree_id = r.key
        self.main.changed()
        r.status = "Linked"
        self.fill()

    def compare(self):
        r = self._cur()
        if not r or r.profile is None:
            return
        p = self.tree.people[r.pid]
        d = CompareDialog(self, p, r.profile)
        if d.exec() and d.rows:
            self.main.checkpoint()
            n = d.apply()
            self.main.changed()
            r.diffs, r.parents = wikitree.compare_profile(self.tree, p, r.profile)
            self.fill()
            self.main.statusBar().showMessage(f"{n} field(s) copied from WikiTree", 5000)

    def save_report(self):
        import csv
        base = os.path.splitext(self.main.path)[0] + " — WikiTree check.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Save WikiTree check", base, "CSV (*.csv)")
        if not path:
            return
        order = {p.id: i for i, p in enumerate(wikitree.check_order(self.tree))}
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["Person", "Years", "Same person?", "WikiTree ID", "WikiTree profile", "Link",
                        "What WikiTree says", "WikiTree's sources", "Note"])
            for r in sorted(self.results.values(), key=lambda r: order.get(r.pid, 1e9)):
                if r.pid not in self.tree.people:
                    continue
                p = self.tree.people[r.pid]
                w.writerow([p.display(), p.years(), r.status, r.key, r.desc, r.url,
                            r.comparison(" | ") if r.key else "", r.sources_text(), r.note])
        self.main.statusBar().showMessage(f"Saved {path}", 5000)

# =============================================================================================
# Main window
# =============================================================================================
class Main(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.settings = paths.load_settings()
        self.wt = wikitree.WikiTree()
        self.workers = set()
        self.undo_stack, self.redo_stack = [], []
        self.current = ""
        self.rels = {}
        self.path = path or self.settings.get("last_file") or paths.default_file()
        self._build()
        self.open_path(self.path, quiet=True)

    # ---- UI ------------------------------------------------------------------------------
    def _build(self):
        icon = os.path.join(HERE, "icons", "familyshrub-256.png")
        if os.path.exists(icon):
            self.setWindowIcon(QIcon(icon))
        split = QSplitter()
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(4, 4, 4, 4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find a person…")
        self.side = QComboBox()
        self.people = QTreeWidget()
        self.people.setHeaderLabels(["Name", "Years", "Relationship", "Side", "Gender"])
        self.people.setRootIsDecorated(False)
        self.people.setSortingEnabled(True)
        self.people.setAlternatingRowColors(True)
        self.people.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.people.setColumnWidth(0, 170)
        self.people.setColumnWidth(1, 75)
        self.people.setColumnWidth(2, 150)
        self.people.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.people.customContextMenuRequested.connect(self._people_menu)
        self.home_lbl = QLabel()
        self.home_lbl.setWordWrap(True)
        lv.addWidget(self.home_lbl)
        lv.addWidget(self.search)
        lv.addWidget(self.side)
        lv.addWidget(self.people)
        split.addWidget(left)
        self.tabs = QTabWidget()
        # person page
        page = QWidget()
        pv = QVBoxLayout(page)
        pv.setContentsMargins(2, 2, 2, 2)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self._anchor)
        pv.addWidget(self.view)
        bar = QHBoxLayout()
        for label, fn in (("Edit…", self.edit_person), ("Add parent…", lambda: self.add_relative("parent")),
                          ("Add partner…", lambda: self.add_relative("partner")),
                          ("Add child…", lambda: self.add_relative("child")),
                          ("Add sibling…", lambda: self.add_relative("sibling")),
                          ("Parent links…", self.edit_relations)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch()
        rb = QPushButton("Research with Claude…")
        rb.setToolTip("Ask Claude to look for more about this person, with sources (Ctrl+R)")
        rb.clicked.connect(self.research_start)
        bar.addWidget(rb)
        pv.addLayout(bar)
        self.tabs.addTab(page, "Person")
        # shrub
        sh = QWidget()
        sv = QVBoxLayout(sh)
        sv.setContentsMargins(2, 2, 2, 2)
        row = QHBoxLayout()
        row.addWidget(QLabel("Generations of parents:"))
        self.gen = QSpinBox()
        self.gen.setRange(1, 8)
        self.gen.setValue(int(self.settings.get("generations", 3)))
        self.gen.valueChanged.connect(self._gen_changed)
        row.addWidget(self.gen)
        row.addWidget(QLabel("  Click a box to go to that person, double-click to edit, Ctrl+wheel to zoom."))
        row.addStretch()
        sv.addLayout(row)
        self.shrub = ShrubView()
        self.shrub.generations = self.gen.value()
        self.shrub.personClicked.connect(lambda pid: QTimer.singleShot(0, lambda: self.select(pid)))
        self.shrub.personActivated.connect(lambda pid: (self.select(pid), self.edit_person()))
        sv.addWidget(self.shrub)
        self.tabs.addTab(sh, "Shrub")
        # GEDCOM
        self.ged = QPlainTextEdit()
        self.ged.setReadOnly(True)
        self.ged.setFont(QFont("monospace"))
        self.tabs.addTab(self.ged, "GEDCOM")
        # WikiTree
        self.tabs.addTab(self._build_wikitree(), "WikiTree")
        split.addWidget(self.tabs)
        left.setMinimumWidth(300)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([440, 820])
        self.split = split
        self.setCentralWidget(split)
        self.search.textChanged.connect(self._fill_list)
        self.side.currentIndexChanged.connect(self._fill_list)
        self.people.currentItemChanged.connect(self._list_pick)
        self.tabs.currentChanged.connect(lambda _: self._refresh_tab())
        self._menus()
        b = self.settings.get("show", "gender")
        self.set_view(b if b in self.view_acts else "gender")
        self.statusBar()
        self.research_btn = QPushButton()
        self.research_btn.setFlat(True)
        self.research_btn.setStyleSheet("color:#1f5fa8; font-weight:bold")
        self.research_btn.clicked.connect(self._research_btn)
        self.research_btn.hide()
        self.statusBar().addPermanentWidget(self.research_btn)
        self.research_procs = {}            # research folder -> Popen of its Claude window
        self.research_seen = {}             # research folder -> result mtime already announced
        self.research_timer = QTimer(self)
        self.research_timer.timeout.connect(self.research_poll)
        self.research_timer.start(5000)
        scr = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1260, scr.width() - 20), min(700, scr.height() - 40))

    def _build_wikitree(self):
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        self.wt_status = QLabel("Not signed in (public profiles only).")
        self.wt_login = QPushButton("Sign in…")
        self.wt_login.clicked.connect(self.wt_sign)
        row.addWidget(self.wt_status, 1)
        row.addWidget(self.wt_login)
        v.addLayout(row)
        g = QGridLayout()
        self.wt_first, self.wt_last, self.wt_birth, self.wt_place = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.wt_birth.setPlaceholderText("year or YYYY-MM-DD")
        self.wt_id = QLineEdit()
        self.wt_id.setPlaceholderText("e.g. Clemens-1")
        g.addWidget(QLabel("First name"), 0, 0)
        g.addWidget(self.wt_first, 0, 1)
        g.addWidget(QLabel("Last name"), 0, 2)
        g.addWidget(self.wt_last, 0, 3)
        g.addWidget(QLabel("Born"), 1, 0)
        g.addWidget(self.wt_birth, 1, 1)
        g.addWidget(QLabel("Birth place"), 1, 2)
        g.addWidget(self.wt_place, 1, 3)
        b = QPushButton("Search WikiTree")
        b.clicked.connect(self.wt_search)
        g.addWidget(b, 0, 4)
        b2 = QPushButton("Fill from selected person")
        b2.clicked.connect(self.wt_fill_search)
        g.addWidget(b2, 1, 4)
        g.addWidget(QLabel("…or WikiTree ID"), 2, 0)
        g.addWidget(self.wt_id, 2, 1)
        b3 = QPushButton("Look up")
        b3.clicked.connect(lambda: self.wt_lookup(self.wt_id.text().strip()))
        g.addWidget(b3, 2, 2)
        v.addLayout(g)
        self.wt_results = QListWidget()
        self.wt_results.itemDoubleClicked.connect(lambda it: self.wt_lookup(it.data(Qt.ItemDataRole.UserRole)))
        v.addWidget(self.wt_results, 1)
        self.wt_detail = QTextBrowser()
        self.wt_detail.setOpenExternalLinks(True)
        self.wt_detail.setMaximumHeight(150)
        v.addWidget(self.wt_detail)
        opts = QHBoxLayout()
        self.wt_rel = QCheckBox("parents, partners, children, siblings")
        self.wt_rel.setChecked(True)
        self.wt_anc = QSpinBox()
        self.wt_anc.setRange(0, 10)
        self.wt_anc.setValue(2)
        self.wt_desc = QSpinBox()
        self.wt_desc.setRange(0, 5)
        self.wt_bio = QCheckBox("biography as a note")
        opts.addWidget(QLabel("Import with:"))
        opts.addWidget(self.wt_rel)
        opts.addWidget(QLabel("ancestors (generations)"))
        opts.addWidget(self.wt_anc)
        opts.addWidget(QLabel("descendants"))
        opts.addWidget(self.wt_desc)
        opts.addWidget(self.wt_bio)
        opts.addStretch()
        v.addLayout(opts)
        brow = QHBoxLayout()
        self.wt_attach = QCheckBox("as the selected person (link them)")
        self.wt_import_btn = QPushButton("Import into my tree")
        self.wt_import_btn.clicked.connect(self.wt_import)
        self.wt_import_btn.setEnabled(False)
        brow.addWidget(self.wt_import_btn)
        brow.addWidget(self.wt_attach)
        brow.addStretch()
        v.addLayout(brow)
        note = QLabel("<small>Importing never overwrites what you have entered: it adds new people and "
                           "links and fills empty fields. Use Person ▸ Compare with WikiTree to review "
                           "differences. WikiTree marks non-biological parents; FamilyShrub brings them in as "
                           "adoptive — change the kind under Parent links… if a step or foster parent.</small>")
        note.setWordWrap(True)
        v.addWidget(note)
        self.wt_profile = None
        return w

    def _menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&File")
        self._act(m, "&New tree…", self.new_tree, QKeySequence.StandardKey.New)
        self._act(m, "&Open GEDCOM…", self.open_dialog, QKeySequence.StandardKey.Open)
        self._act(m, "&Add people from another GEDCOM…", self.add_file, "Ctrl+I")
        self._act(m, "Save &as…", self.save_as, QKeySequence.StandardKey.SaveAs)
        self._act(m, "&Export for sharing (hide living people)…", self.export_shared)
        m.addSeparator()
        self._act(m, "Show the file in its folder", self.show_folder)
        m.addSeparator()
        self._act(m, "&Quit", self.close, QKeySequence.StandardKey.Quit)
        e = mb.addMenu("&Edit")
        self._act(e, "&Undo", self.undo, QKeySequence.StandardKey.Undo)
        self._act(e, "&Redo", self.redo, QKeySequence.StandardKey.Redo)
        e.addSeparator()
        self._act(e, "Your name (written in the file as its submitter)…", self.set_submitter)
        p = mb.addMenu("&Person")
        self._act(p, "&Edit…", self.edit_person, "Ctrl+E")
        self._act(p, "New &unconnected person…", self.new_person, "Ctrl+N")
        p.addSeparator()
        self._act(p, "Add &parent…", lambda: self.add_relative("parent"))
        self._act(p, "Add pa&rtner…", lambda: self.add_relative("partner"))
        self._act(p, "Add &child…", lambda: self.add_relative("child"))
        self._act(p, "Add &sibling…", lambda: self.add_relative("sibling"))
        self._act(p, "Parent &links (birth / adoptive / step…)…", self.edit_relations, "Ctrl+L")
        p.addSeparator()
        self._act(p, "Make this the &home person", self.set_home, "Ctrl+H")
        self._act(p, "&Merge a duplicate into this person…", self.merge)
        self._act(p, "Compare with &WikiTree…", self.wt_compare)
        self._act(p, "Check &everyone against WikiTree…", self.wt_check)
        p.addSeparator()
        self._act(p, "Research with &Claude…", self.research_start, "Ctrl+R")
        self._act(p, "Claude's &findings…", self.research_list)
        p.addSeparator()
        self._act(p, "&Delete this person…", self.delete_person)
        v = mb.addMenu("&View")
        from PyQt6.QtGui import QActionGroup
        grp = QActionGroup(self)
        self.view_acts = {}
        for key, text in (("gender", "Show &gender (relationship words follow gender)"),
                          ("sex", "Show &sex assigned at birth (relationship words follow it)"),
                          ("both", "Show &both (relationship words follow gender)")):
            a = self._act(v, text, lambda _=False, k=key: self.set_view(k))
            a.setCheckable(True)
            grp.addAction(a)
            self.view_acts[key] = a
        h = mb.addMenu("&Help")
        self._act(h, "How FamilyShrub records families…", self.help)
        self._act(h, "About FamilyShrub", self.about)

    def set_view(self, basis):
        VIEW["basis"] = basis
        self.view_acts[basis].setChecked(True)
        self.people.setHeaderLabels(["Name", "Years", "Relationship", "Side",
                                     {"gender": "Gender", "sex": "Sex at birth", "both": "Gender · sex at birth"}[basis]])
        self.settings["show"] = basis
        paths.save_settings(self.settings)
        if hasattr(self, "tree"):
            self.refresh()

    def _act(self, menu, text, fn, key=None):
        a = QAction(text, self)
        if key:
            a.setShortcut(QKeySequence(key) if isinstance(key, str) else key)
        a.triggered.connect(fn)
        menu.addAction(a)
        return a

    # ---- file ----------------------------------------------------------------------------
    def open_path(self, path, quiet=False):
        if os.path.exists(path):
            try:
                self.tree = gedcom.load(path)
            except Exception as e:
                QMessageBox.warning(self, "FamilyShrub", f"Could not read {path}:\n{e}")
                if quiet:
                    self.tree = Tree()
                else:
                    return
        else:
            self.tree = Tree()
        self.tree.submitter = self.tree.submitter or self.settings.get("submitter", "")
        self.path = path
        self.settings["last_file"] = path
        paths.save_settings(self.settings)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.current = self.tree.home
        self.refresh()
        if not self.tree.people:
            QTimer.singleShot(200, self.first_person)

    def first_person(self):
        QMessageBox.information(self, "FamilyShrub",
                                "Welcome. Start with yourself (or whoever the tree is about): FamilyShrub "
                                "measures relationships from this home person.\n\n"
                                f"Your tree is saved after every change to:\n{self.path}")
        self.checkpoint()
        p = self.tree.add_person()
        d = PersonDialog(self, self.tree, p)
        if d.exec():
            d.apply()
            self.tree.home = self.current = p.id
            self.changed()
        else:
            self.tree.remove_person(p.id)
            self.undo_stack.pop()

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        try:
            gedcom.save(self.tree, self.path, program_version=VERSION)
            self.statusBar().showMessage(f"Saved {self.path}", 4000)
        except OSError as e:
            QMessageBox.warning(self, "FamilyShrub", f"Could not save {self.path}:\n{e}")

    def new_tree(self):
        path, _ = QFileDialog.getSaveFileName(self, "New family tree", paths.documents_dir(), "GEDCOM (*.ged)")
        if not path:
            return
        if not path.lower().endswith(".ged"):
            path += ".ged"
        if os.path.exists(path):
            QMessageBox.information(self, "FamilyShrub", "That file exists; opening it instead.")
        self.open_path(path)

    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a GEDCOM file", os.path.dirname(self.path),
                                              "GEDCOM (*.ged *.GED);;All files (*)")
        if path:
            self.open_path(path)

    def add_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Add people from another GEDCOM", os.path.expanduser("~/Downloads"),
            "GEDCOM, or GEDCOM text in a document (*.ged *.GED *.docx *.odt *.txt);;All files (*)")
        if not path:
            return
        try:
            src = gedcom.load(path)
        except Exception as e:
            QMessageBox.warning(self, "FamilyShrub", f"Could not read {path}:\n{e}")
            return
        if not src.people:
            QMessageBox.information(self, "FamilyShrub", "No people (INDI records) found in that file.")
            return
        d = AddFileDialog(self, self.tree, src, path)
        if d.exec():
            self.checkpoint()
            added, matched = d.apply()
            self.changed()
            QMessageBox.information(self, "FamilyShrub", f"{added} people added, {matched} matched with people "
                                    "already in your tree. Edit ▸ Undo takes it all back.")

    def save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save the tree as", self.path, "GEDCOM (*.ged)")
        if path:
            if not path.lower().endswith(".ged"):
                path += ".ged"
            self.path = path
            self.settings["last_file"] = path
            paths.save_settings(self.settings)
            self.save()
            self._title()

    def export_shared(self):
        base = os.path.splitext(self.path)[0] + " (to share).ged"
        path, _ = QFileDialog.getSaveFileName(self, "Export for sharing", base, "GEDCOM (*.ged)")
        if not path:
            return
        gedcom.save(self.tree, path, privatize_living=True, program_version=VERSION, hide_private=True)
        n = sum(p.probably_living() for p in self.tree.people.values())
        k = sum(any(x.private for x in p.names) for p in self.tree.people.values())
        QMessageBox.information(self, "FamilyShrub",
                                f"Exported to {path}.\n{n} people who may be living are written as 'Living' "
                                "with their surname only (no dates, places or notes); family links are kept."
                                + (f"\n{k} private names were left out." if k else ""))

    def show_folder(self):
        from PyQt6.QtGui import QDesktopServices
        from PyQt6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self.path)))

    def set_submitter(self):
        from PyQt6.QtWidgets import QInputDialog
        t, ok = QInputDialog.getText(self, "FamilyShrub", "Your name, as the file's submitter:",
                                     text=self.tree.submitter)
        if ok:
            self.checkpoint()
            self.tree.submitter = t.strip()
            for r in self.tree.records_extra:
                if r.tag == "SUBM" and r.xref == "SUBM1":
                    self.tree.records_extra.remove(r)
                    break
            self.settings["submitter"] = t.strip()
            paths.save_settings(self.settings)
            self.changed()

    # ---- undo ----------------------------------------------------------------------------
    def checkpoint(self):
        self.undo_stack.append((gedcom.dumps(self.tree), self.current))
        del self.undo_stack[:-60]
        self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append((gedcom.dumps(self.tree), self.current))
        text, cur = self.undo_stack.pop()
        self._restore(text, cur)

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append((gedcom.dumps(self.tree), self.current))
        text, cur = self.redo_stack.pop()
        self._restore(text, cur)

    def _restore(self, text, cur):
        sub = self.tree.submitter
        self.tree = gedcom.loads(text)
        self.tree.submitter = self.tree.submitter or sub
        self.current = cur if cur in self.tree.people else self.tree.home
        self.save()
        self.refresh()

    def changed(self):
        self.save()
        self.refresh()

    # ---- display -------------------------------------------------------------------------
    def _title(self):
        self.setWindowTitle(f"FamilyShrub — {os.path.basename(self.path)}")

    def refresh(self):
        self._title()
        self.rels = kin.all_relationships(self.tree, self.tree.home) if self.tree.home else {}
        home = self.tree.people.get(self.tree.home)
        self.home_lbl.setText(f"Relationships are to <b>{html.escape(home.display())}</b> (home person)."
                              if home else "No home person yet.")
        # side filter: one entry per parent of the home person
        cur = self.side.currentData()
        self.side.blockSignals(True)
        self.side.clear()
        self.side.addItem("Everyone", "")
        if home:
            for par, rel, fam, l in self.tree.parents(home.id):
                lab = kin.side_label(self.tree, home.id, kin.Kin("", par, rel))
                if self.side.findData(par) < 0:
                    self.side.addItem(f"Side: {lab}", par)
            self.side.addItem("Not related / not connected", "-")
        i = self.side.findData(cur)
        self.side.setCurrentIndex(i if i >= 0 else 0)
        self.side.blockSignals(False)
        self._fill_list()
        if self.current not in self.tree.people:
            self.current = self.tree.home
        self._refresh_tab()

    def _fill_list(self):
        t = self.search.text().strip().lower()
        side = self.side.currentData()
        self.people.blockSignals(True)
        self.people.setSortingEnabled(False)
        self.people.clear()
        home = self.tree.home
        sel = None
        for pid, p in self.tree.people.items():
            names = " ".join(n.full() for n in p.names if not n.private).lower()
            if t and t not in names and t not in (p.wikitree_id or "").lower():
                continue
            k = self.rels.get(pid)
            if side == "-" and k:
                continue
            if side and side != "-" and not (k and (k.side == side or (pid == side))):
                continue
            label = p.display() + (f" ({p.born_as()})" if p.born_as() else "")
            it = SortItem([label, p.years(), k.term if k else "", kin.side_label(self.tree, home, k) if k else "",
                           p.sex_gender_text()])
            it.setData(0, Qt.ItemDataRole.UserRole, pid)
            it.setData(1, Qt.ItemDataRole.UserRole, date_sort_key(p.birth.date))
            key = k.sort if k else (999, 0)
            if key[0] in (-3, -2, -1):  # descendants, then the home person's generation with the home
                y = _age_key(p.birth.date)       # person among them by age: youngest first, undated last
                key = ((-3, key[1]) if key[0] == -3 else (-2,)) + ((-y,) if y is not None else (1,))
            it.setData(2, Qt.ItemDataRole.UserRole, key)
            it.setData(3, Qt.ItemDataRole.UserRole, it.text(3) or "~")
            it.setData(4, Qt.ItemDataRole.UserRole, it.text(4) or "~")
            if p.wikitree_id:
                it.setToolTip(0, f"WikiTree {p.wikitree_id}")
            self.people.addTopLevelItem(it)
            if pid == self.current:
                sel = it
        self.people.setSortingEnabled(True)
        if not getattr(self, "_sorted_once", False):
            self._sorted_once = True
            self.people.sortByColumn(2, Qt.SortOrder.AscendingOrder)
        if sel:
            self.people.setCurrentItem(sel)
        self.people.blockSignals(False)

    def _list_pick(self, it, _old=None):
        if it:
            self.current = it.data(0, Qt.ItemDataRole.UserRole)
            self._refresh_tab()

    def select(self, pid):
        if pid not in self.tree.people:
            return
        self.current = pid
        for i in range(self.people.topLevelItemCount()):
            it = self.people.topLevelItem(i)
            if it.data(0, Qt.ItemDataRole.UserRole) == pid:
                self.people.blockSignals(True)
                self.people.setCurrentItem(it)
                self.people.blockSignals(False)
                break
        self._refresh_tab()

    def _refresh_tab(self):
        i = self.tabs.currentIndex()
        if i == 0:
            self.view.setHtml(self._person_html(self.current))
        elif i == 1:
            self.shrub.show_person(self.tree, self.current)
        elif i == 2:
            self.ged.setPlainText(gedcom.record_text(self.tree, self.current) if self.current else "")

    def _gen_changed(self, v):
        self.shrub.generations = v
        self.settings["generations"] = v
        paths.save_settings(self.settings)
        self._refresh_tab()

    def _plink(self, pid):
        p = self.tree.people[pid]
        return f'<a href="p:{pid}">{html.escape(p.display())}</a> <span style="color:#666">{html.escape(p.years())}</span>'

    def _person_html(self, pid):
        t = self.tree
        if not pid or pid not in t.people:
            return "<p>No one selected. Use Person ▸ New unconnected person, or the WikiTree tab.</p>"
        p = t.people[pid]
        e = html.escape
        out = [f"<h2>{e(p.display())}</h2>"]
        if p.born_as():
            out.append(f"<p><i>{e(p.born_as())}</i></p>")
        k = self.rels.get(pid)
        if pid == t.home:
            out.append("<p><i>Home person</i></p>")
        elif k:
            side = kin.side_label(t, t.home, k)
            out.append(f"<p><b>{e(k.term)}</b> of {e(t.people[t.home].display())}"
                       + (f" — through {e(side)}" if side else "") + "</p>")
        facts = []
        if p.current_name is not p.birth_name:
            facts.append("Name at birth: " + ("<i>kept private</i>" if p.birth_name.private
                                              else e(p.birth_name.full())))
        for nc in p.name_changes:
            bits = [x for x in (nc.reason, nc.date, nc.place) if x]
            facts.append("Name change" + (": " + e(" · ".join(bits)) if bits else "")
                         + (f" — {e(nc.note)}" if nc.note else ""))
        for n in p.names:
            if n is not p.birth_name and n is not p.current_name:
                facts.append(f"{e(n.type.capitalize())} name: {e(n.full())}")
        sx = dict(SEX_AT_BIRTH).get(p.sex, "")
        show_sex = VIEW["basis"] in ("sex", "both") or (VIEW["basis"] == "gender" and not p.gender)
        show_gender = VIEW["basis"] in ("gender", "both")
        if show_sex and p.sex != "U":
            facts.append(f"Sex assigned at birth: {e(sx)}")
        if show_gender and p.gender:
            facts.append(f"Gender: {e(p.gender)}")
        if show_gender and p.pronouns:
            facts.append(f"Pronouns: {e(p.pronouns)}")
        if p.name.nickname:
            facts.append(f"Known as: {e(p.name.nickname)}")
        if not p.birth.empty():
            facts.append("Born " + e(" in ".join(x for x in (p.birth.date, p.birth.place) if x)))
        if p.is_dead():
            facts.append("Died " + (e(" in ".join(x for x in (p.death.date, p.death.place) if x)) or "(date not known)"))
        if p.wikitree_id:
            facts.append(f'WikiTree: <a href="https://www.wikitree.com/wiki/{e(p.wikitree_id)}">{e(p.wikitree_id)}</a>')
        if facts:
            out.append("<p>" + "<br>".join(facts) + "</p>")
        # parents, one block per family
        fams = t.families_as_child(pid)
        out.append("<h3>Parents</h3>")
        if not fams:
            out.append("<p><i>None in the tree yet.</i></p>")
        for fam, link in fams:
            kinds = {link.rel_for(s) for s in (1, 2) if fam.partner_at(s)}
            title = ("Birth family" if kinds <= {"birth", "unknown"} else
                     " / ".join(REL_LABEL[r] for r in REL_TYPES if r in kinds and r != "birth") + " family")
            rows = []
            for s in (1, 2):
                par = fam.partner_at(s)
                if par:
                    r = link.rel_for(s)
                    if r == "birth" and not kin._has_other_parent_of_sex(t, pid, par):
                        r = ""                 # plain "father"/"mother" when there is only one
                    rows.append(f"{self._plink(par)} — <b>{e(rel_word(r, t.people[par].kin_sex()))}</b>")
            extra = f" · {e(link.date)}" if link.date else ""
            out.append(f"<p><u>{e(title)}</u>{extra} "
                       f'<small>(<a href="rel:{pid}">change</a>)</small><br>' + "<br>".join(rows) + "</p>")
        # siblings, grouped by kind
        sibs = {}
        for fam, link in fams:
            for l in fam.children:
                if l.child != pid:
                    sibs[l.child] = True
        for par, rel, *_ in t.parents(pid):
            for ch, crel, f in t.children(par):
                if ch != pid:
                    sibs[ch] = True
        derived = []
        for par, rel, *_ in t.parents(pid):
            for other, f in t.partners(par):
                if other not in {x for x, *_ in t.parents(pid)}:
                    derived.append(other)
        if sibs:
            out.append("<h3>Brothers and sisters</h3><p>")
            rows = []
            for s in sorted(sibs, key=lambda x: date_sort_key(t.people[x].birth.date)):
                kk = kin.relationship(t, pid, s)
                rows.append(f"{self._plink(s)} — {e(kk.term if kk else 'related')}")
            out.append("<br>".join(rows) + "</p>")
        if derived:
            out.append("<h3>Parents' partners</h3><p>")
            rows = []
            for s in dict.fromkeys(derived):
                kk = kin.relationship(t, pid, s)
                rows.append(f"{self._plink(s)} — {e(kk.term if kk else '')}")
            out.append("<br>".join(rows) + "</p>")
        # partners and children
        pf = t.families_as_partner(pid)
        if pf:
            out.append("<h3>Partners and children</h3>")
        # a child can be in more than one of this person's partnerships (e.g. born to one partner,
        # adopted by a later one): list them once, under the first, and say how the others relate
        homes = {}
        for fam in pf:
            for l in fam.children:
                homes.setdefault(l.child, []).append((fam, l))
        for fam in pf:
            other = fam.other(pid)
            head = self._plink(other) if other else "<i>(other parent not named)</i>"
            st = []
            if fam.married:
                st.append("married" + (" " + fam.marriage.date if fam.marriage.date else "")
                          + (" in " + fam.marriage.place if fam.marriage.place else ""))
            if fam.divorced:
                st.append("divorced/separated" + (" " + fam.divorce.date if fam.divorce.date else ""))
            out.append(f"<p>{head} {e('; '.join(st))} "
                       + (f'<small>(<a href="fam:{fam.id}">edit partnership</a>)</small>' if other else "") + "<br>")
            slot = fam.slot_of(pid)
            rows = []
            for l in sorted(fam.children, key=lambda l: date_sort_key(t.people[l.child].birth.date)):
                if homes[l.child][0][0] is not fam:
                    continue                               # already listed under an earlier partner
                c = t.people[l.child]
                mine = l.rel_for(slot)
                desc = child_word(mine, c.kin_sex())
                for k_, (f2, l2) in enumerate(homes[l.child]):
                    o2 = f2.other(pid)
                    if not o2:
                        continue
                    s2 = f2.slot_of(pid)
                    theirs = l2.rel_for(3 - s2)
                    if k_ == 0 and theirs == mine:
                        continue
                    desc += f"; {child_word(theirs, c.kin_sex())} of {t.people[o2].display()}"
                rows.append(f"&nbsp;&nbsp;• {self._plink(l.child)} — {e(desc)}")
            out.append("<br>".join(rows) + "</p>")
        if p.note:
            out.append("<h3>Notes</h3><p>" + e(p.note).replace("\n", "<br>") + "</p>")
        return "".join(out)

    def _anchor(self, url):
        s = url.toString()
        if s.startswith("p:"):
            self.select(s[2:])
        elif s.startswith("rel:"):
            self.edit_relations()
        elif s.startswith("fam:"):
            fam = self.tree.families.get(s[4:])
            if fam:
                d = FamilyDialog(self, self.tree, fam)
                if d.exec():
                    self.checkpoint()
                    d.apply()
                    self.changed()
        elif s.startswith("http"):
            from PyQt6.QtGui import QDesktopServices
            QDesktopServices.openUrl(url)

    def _people_menu(self, pos):
        it = self.people.itemAt(pos)
        if not it:
            return
        self.select(it.data(0, Qt.ItemDataRole.UserRole))
        m = QMenu(self)
        m.addAction("Edit…", self.edit_person)
        m.addAction("Make this the home person", self.set_home)
        m.addAction("Parent links…", self.edit_relations)
        m.addAction("Compare with WikiTree…", self.wt_compare)
        m.addAction("Research with Claude…", self.research_start)
        m.addSeparator()
        m.addAction("Delete…", self.delete_person)
        m.exec(self.people.viewport().mapToGlobal(pos))

    # ---- editing -------------------------------------------------------------------------
    def _cur(self):
        p = self.tree.people.get(self.current)
        if not p:
            QMessageBox.information(self, "FamilyShrub", "Select a person first.")
        return p

    def edit_person(self):
        p = self._cur()
        if not p:
            return
        d = PersonDialog(self, self.tree, p)
        if d.exec():
            self.checkpoint()
            d.apply()
            self.changed()

    def new_person(self):
        self.checkpoint()
        p = self.tree.add_person()
        d = PersonDialog(self, self.tree, p)
        if d.exec():
            d.apply()
            self.current = p.id
            self.changed()
        else:
            self.tree.remove_person(p.id)
            self.undo_stack.pop()

    def add_relative(self, kind):
        p = self._cur()
        if not p:
            return
        d = AddRelativeDialog(self, self.tree, p, kind)
        if d.exec():
            self.checkpoint()
            who = d.apply()
            self.changed()
            self.statusBar().showMessage(f"Added {self.tree.people[who].display()}", 5000)

    def edit_relations(self):
        p = self._cur()
        if not p:
            return
        if not self.tree.families_as_child(p.id):
            QMessageBox.information(self, "FamilyShrub", f"{p.display()} has no parents in the tree yet.")
            return
        d = RelationsDialog(self, self.tree, p)
        if d.exec():
            self.checkpoint()
            d.apply()
            self.changed()

    def set_home(self):
        p = self._cur()
        if p:
            self.checkpoint()
            self.tree.home = p.id
            self.changed()

    def delete_person(self):
        p = self._cur()
        if not p:
            return
        if QMessageBox.question(self, "FamilyShrub", f"Delete {p.display()} and their links from the tree?\n"
                                "(Edit ▸ Undo brings them back.)") != QMessageBox.StandardButton.Yes:
            return
        self.checkpoint()
        self.tree.remove_person(p.id)
        self.current = self.tree.home
        self.changed()

    def merge(self):
        p = self._cur()
        if not p:
            return
        d = MergeDialog(self, self.tree, p)
        if d.exec() and d.picker.valid():
            gone = d.picker.resolve()
            if gone and gone != p.id:
                self.checkpoint()
                self.tree.merge_people(p.id, gone)
                self.changed()

    # ---- WikiTree ------------------------------------------------------------------------
    def _run(self, fn, cb, busy="Asking WikiTree…"):
        self.statusBar().showMessage(busy)
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
        w = WTWorker(fn)
        self.workers.add(w)

        def fin(res, err):
            QApplication.restoreOverrideCursor()
            self.workers.discard(w)
            self.statusBar().clearMessage()
            if err:
                QMessageBox.warning(self, "WikiTree", err)
            else:
                cb(res)
        w.done.connect(fin)
        w.start()

    def wt_sign(self):
        if self.wt.user:
            self.wt.logout()
            self.wt_status.setText("Not signed in (public profiles only).")
            self.wt_login.setText("Sign in…")
            return
        d = LoginDialog(self)
        if not d.exec():
            return
        email, pw = d.email.text().strip(), d.pw.text()

        def ok(user):
            self.wt_status.setText(f"Signed in to WikiTree as {user} (until FamilyShrub closes).")
            self.wt_login.setText("Sign out")
        self._run(lambda: self.wt.login(email, pw), ok, "Signing in to WikiTree…")

    def wt_fill_search(self):
        p = self.tree.people.get(self.current)
        if not p:
            return
        bn = p.current_name if p.birth_name.private else p.birth_name
        self.wt_first.setText(bn.given.split(" ")[0] if bn.given else "")
        self.wt_last.setText(bn.surname)
        from shrub_model import year_of
        y = year_of(p.birth.date)
        self.wt_birth.setText(str(y) if y else "")
        self.wt_place.setText("")
        if p.wikitree_id:
            self.wt_id.setText(p.wikitree_id)

    def wt_search(self):
        a = (self.wt_first.text().strip(), self.wt_last.text().strip(), self.wt_birth.text().strip(),
             self.wt_place.text().strip())
        if not (a[0] or a[1]):
            QMessageBox.information(self, "WikiTree", "Give at least a first or last name.")
            return

        def show(res):
            matches, total = res
            self.wt_results.clear()
            for m in matches:
                it = QListWidgetItem(wikitree.describe(m))
                it.setData(Qt.ItemDataRole.UserRole, m["Name"])
                self.wt_results.addItem(it)
            hidden = self.wt.last_private
            if hidden:
                it = QListWidgetItem(f"…and {hidden} private profile(s) that WikiTree won't show "
                                     + ("you." if self.wt.user else "without signing in (Sign in… above)."))
                it.setFlags(Qt.ItemFlag.NoItemFlags)
                self.wt_results.addItem(it)
            if not matches and not hidden:
                it = QListWidgetItem("No matches. Try fewer details (just a last name), or the other last name.")
                it.setFlags(Qt.ItemFlag.NoItemFlags)
                self.wt_results.addItem(it)
            self.statusBar().showMessage(f"{total} matches on WikiTree; showing {len(matches)}. "
                                         "Double-click one to look at it.", 8000)
        self._run(lambda: self.wt.search(*a, limit=50), show)

    def wt_lookup(self, key):
        if not key:
            return

        def show(prof):
            self.wt_profile = prof
            e = html.escape
            rows = [f"<b>{e(wikitree.describe(prof))}</b> — "
                    f'<a href="https://www.wikitree.com/wiki/{e(prof["Name"])}">open on WikiTree</a>']
            pool = wikitree.flatten([prof])
            f, m = wikitree._pid(prof.get("Father")), wikitree._pid(prof.get("Mother"))
            bf, bm = wikitree._pid(prof.get("BioFather")), wikitree._pid(prof.get("BioMother"))
            for lab, i, st in (("Father", f, wikitree._status(prof, "Father")),
                               ("Mother", m, wikitree._status(prof, "Mother")),
                               ("Biological father", bf, ""), ("Biological mother", bm, "")):
                if i and i in pool:
                    rows.append(f"{lab}: {e(wikitree.describe(pool[i]))}" + (" <i>(non-biological)</i>" if st == "5" else ""))
            sp = prof.get("Spouses")
            n_sp = len(sp) if isinstance(sp, (list, dict)) else 0
            ch = prof.get("Children")
            n_ch = len(ch) if isinstance(ch, (list, dict)) else 0
            rows.append(f"{n_sp} spouse(s), {n_ch} child(ren) on WikiTree.")
            loc = self.tree.by_wikitree(prof["Name"])
            if loc:
                rows.append(f"<i>Already in your tree as {e(loc.display())}.</i>")
            self.wt_detail.setHtml("<br>".join(rows))
            self.wt_import_btn.setEnabled(True)
            cur = self.tree.people.get(self.current)
            self.wt_attach.setEnabled(bool(cur) and not loc and not (cur and cur.wikitree_id))
            self.wt_attach.setText(f"as {cur.display()} (link them)" if cur else "as the selected person")
            self.wt_attach.setChecked(False)
        self._run(lambda: self.wt.profile(key, relatives=True), show)

    def wt_import(self):
        prof = self.wt_profile
        if not prof:
            return
        key = prof["Name"]
        rel, anc, desc, bio = self.wt_rel.isChecked(), self.wt_anc.value(), self.wt_desc.value(), self.wt_bio.isChecked()
        attach = {key: self.current} if self.wt_attach.isChecked() and self.wt_attach.isEnabled() else {}

        def fetch():
            got = [self.wt.profile(key, relatives=rel, bio=bio)]
            if anc:
                got += self.wt.ancestors(key, anc)
            if desc:
                got += self.wt.descendants(key, desc)
            return got

        def done(profiles):
            self.checkpoint()
            rep, local = wikitree.import_into(self.tree, profiles, attach)
            root = local.get(wikitree._pid(prof.get("Id")))
            if root:
                self.current = root
            self.changed()
            QMessageBox.information(self, "WikiTree import", rep.text())
        self._run(fetch, done, "Importing from WikiTree…")

    def wt_check(self):
        WTCheckDialog(self).exec()

    # ---- Research with Claude ---------------------------------------------------------------
    def research_start(self):
        import shrub_research_gui as rg
        p = self._cur()
        if not p:
            return
        if self.research_running(research.person_dir(research.research_root(self.path), p)):
            QMessageBox.information(self, "Research with Claude", f"Claude is already researching "
                                    f"{p.display()}: see its Claude window.")
            return
        rg.ResearchDialog(self, p.id).exec()

    def research_started(self, d, proc, log):
        self.research_procs[str(d)] = proc
        self.statusBar().showMessage(f"Claude is researching in its own window. When it has written its "
                                     f"findings, a button appears here.", 15000)

    def research_running(self, d):
        proc = self.research_procs.get(str(d))
        return proc is not None and proc.poll() is None

    def research_poll(self):
        if not hasattr(self, "tree"):
            return
        try:
            ready = [x for x in research.all_research(research.research_root(self.path)) if x[2] and not x[3]]
        except OSError:
            ready = []
        if not ready:
            self.research_btn.hide()
            return
        newest = ready[0]
        p = self.tree.people.get(newest[1])
        who = p.display() if p else newest[1]
        more = f" (+{len(ready) - 1} more)" if len(ready) > 1 else ""
        self.research_btn.setText(f"Review Claude's findings for {who}{more}")
        self.research_btn.setProperty("folder", str(newest[0]) if len(ready) == 1 else "")
        self.research_btn.show()
        mt = research.result_path(newest[0]).stat().st_mtime
        if self.research_seen.get(str(newest[0])) != mt:
            self.research_seen[str(newest[0])] = mt
            self.statusBar().showMessage(f"Claude has written findings for {who}.", 8000)

    def _research_btn(self):
        from pathlib import Path
        f = self.research_btn.property("folder")
        if f:
            self.review_findings(Path(f))
        else:
            self.research_list()

    def research_list(self):
        import shrub_research_gui as rg
        rg.ResearchListDialog(self).exec()

    def review_findings(self, d):
        import shrub_research_gui as rg
        if self.research_running(d):
            if QMessageBox.question(self, "Claude's findings", "Claude may still be working on this. Review "
                                    "what it has written so far?") != QMessageBox.StandardButton.Yes:
                return
        try:
            dlg = rg.FindingsDialog(self, d)
        except Exception as e:
            QMessageBox.warning(self, "Claude's findings", f"Could not read Claude's findings:\n{e}\n\n"
                                f"They are in {research.result_path(d)}; ask Claude in its window to fix the file.")
            return
        dlg.exec()
        self.research_poll()

    def wt_compare(self):
        p = self._cur()
        if not p:
            return
        if not p.wikitree_id:
            QMessageBox.information(self, "WikiTree", f"{p.display()} has no WikiTree ID. Find them on the "
                                    "WikiTree tab and import 'as the selected person', or type the ID under Edit….")
            return

        def show(prof):
            d = CompareDialog(self, p, prof)
            if d.exec() and d.rows:
                self.checkpoint()
                n = d.apply()
                self.changed()
                self.statusBar().showMessage(f"{n} field(s) copied from WikiTree", 5000)
        self._run(lambda: self.wt.profile(p.wikitree_id, relatives=False), show)

    # ---- help ----------------------------------------------------------------------------
    def help(self):
        QMessageBox.information(self, "How FamilyShrub records families", HELP)

    def about(self):
        QMessageBox.about(self, "About FamilyShrub",
                          f"FamilyShrub {VERSION}\n\nA family tree that keeps birth, adoptive, step and foster "
                          "families separately tracked, saved as GEDCOM 5.5.1, with WikiTree look-up and import.\n\n"
                          f"File: {self.path}")

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_sized", False):
            self._sized = True

            def size():
                w = self.split.width() or self.width()
                self.split.setSizes([int(w * 0.36), w - int(w * 0.36)])
            QTimer.singleShot(0, size)

    def closeEvent(self, e):
        for w in list(self.workers):
            w.wait(3000)
        e.accept()


HELP = """A family here is one or two partners and their children. A child can belong to several families, \
and each child has its OWN relation to each partner: birth, adoptive, step, foster, guardian, sealing or unknown.

Example: you are the birth child of your mother and your birth father (one family), and the birth child of your \
mother and adoptive child of your adoptive father (a second family). Both fathers' sides appear in full, and the \
Side filter shows each one.

Step-parents can be recorded two ways: as a 'Step' parent link (when they raised you), or simply as your \
parent's partner — FamilyShrub then describes the connection ("father's wife", "mother's former husband", \
"father's wife's son") without making them your step-parent.

In the GEDCOM file this is written as FAMC + PEDI (standard), ADOP events naming which partner adopted \
(standard), and _FREL/_MREL per partner (read by Gramps, RootsMagic, Legacy, Family Tree Maker). The file is \
saved after every change; the previous version is kept as .bak, and Edit ▸ Undo goes back step by step."""


def _age_key(date):
    """birth year for ordering by age; 'BEF 1965' counts as just before 1965, 'AFT 1965' just after"""
    y = year_of(date)
    if y is None:
        return None
    d = (date or "").strip().upper()
    return y - 0.5 if d.startswith("BEF") else y + 0.5 if d.startswith("AFT") else y


class SortItem(QTreeWidgetItem):
    def __lt__(self, other):
        c = self.treeWidget().sortColumn() if self.treeWidget() else 0
        a, b = self.data(c, Qt.ItemDataRole.UserRole), other.data(c, Qt.ItemDataRole.UserRole)
        if c == 0 or a is None or b is None:
            return self.text(0).lower() < other.text(0).lower()
        try:
            return (a, self.text(0).lower()) < (b, other.text(0).lower())
        except TypeError:
            return str(a) < str(b)


def main():
    if "--check" in sys.argv[1:]:        # same as `familyshrub --check` (no run.sh on Windows/macOS)
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import runpy
        sys.argv = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "_familyshrub_check.py")] + \
            [a for a in sys.argv[1:] if a != "--check"]
        runpy.run_path(sys.argv[0], run_name="__main__")
        return
    app = QApplication(sys.argv)
    app.setApplicationName("FamilyShrub")
    app.setDesktopFileName("familyshrub")
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    w = Main(os.path.abspath(args[0]) if args else None)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
