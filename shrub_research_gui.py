"""FamilyShrub's Research with Claude windows: start a research, sign in, review findings.

The work itself (brief, launch, reading and applying Claude's GEDCOM) is in shrub_research.py.
"""
import html
import os
import threading
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal, QUrl
from PyQt6.QtGui import QDesktopServices, QColor, QBrush, QFont
from PyQt6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit, QListWidget,
    QListWidgetItem, QLineEdit, QCheckBox, QDialogButtonBox, QMessageBox, QTreeWidget, QTreeWidgetItem,
    QSplitter, QTextBrowser, QHeaderView, QWidget, QTabWidget)

import shrub_research as research

STATUS_TEXT = {"new": "new", "adds": "adds", "refines": "more exact", "agrees": "agrees (adds a source)",
               "differs": "DIFFERS from your tree", "brought": "already brought in"}
STATUS_COLOUR = {"new": "#1f5fa8", "adds": "#2e6b34", "refines": "#2e6b34", "agrees": "#6b6b6b",
                 "differs": "#b3261e", "brought": "#9a9a9a"}


def fit(d, w, h):
    scr = QApplication.primaryScreen().availableGeometry()
    d.resize(min(w, scr.width() - 40), min(h, scr.height() - 60))


def markdown_popup(parent, title, text):
    d = QDialog(parent)
    d.setWindowTitle(title)
    fit(d, 760, 600)
    v = QVBoxLayout(d)
    t = QTextBrowser()
    t.setOpenExternalLinks(True)
    t.setMarkdown(text)
    v.addWidget(t)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    bb.rejected.connect(d.reject)
    v.addWidget(bb)
    d.exec()


class Worker(QThread):
    progress = pyqtSignal(str)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self.progress.emit))
        except Exception as e:                                   # shown to the person
            self.failed.emit(str(e))


def saved_hosts(win):
    """the ticked sites of the saved list (the default list if none is saved)"""
    saved = win.settings.get("research_hosts")
    if isinstance(saved, list):
        return [h for h, on in saved if on]
    return list(research.DEFAULT_HOSTS)


def start_research(parent, win, pid, hosts, extra, living, new_hosts=None):
    """prepare + launch, with the checks both dialogs need; True when started"""
    why = research.unavailable()
    if why:
        QMessageBox.warning(parent, "Research with Claude", why)
        return False
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        docker = research.docker_ok()
    finally:
        QApplication.restoreOverrideCursor()
    if not docker:
        QMessageBox.warning(parent, "Research with Claude", research.docker_not_running())
        return False
    root = research.research_root(win.path)
    try:
        d = research.prepare(win.tree, pid, root, hosts, extra, living, new_hosts=new_hosts)
        proc, log = research.launch(d, hosts)
    except Exception as e:
        QMessageBox.warning(parent, "Research with Claude", f"Could not start Claude:\n{e}")
        return False
    win.research_started(d, proc, log)
    return True


class AllowSitesDialog(QDialog):
    """The sites Claude asked for: allow them in the open Claude window, or allow them and
    run a follow-up research that starts from the previous round."""

    def __init__(self, win, d):
        super().__init__(win)
        self.win, self.d = win, d
        self.pid = d.name.split("-", 1)[0]
        p = win.tree.people.get(self.pid)
        self.who = p.display() if p else d.name
        self.setWindowTitle(f"Sites Claude asked for — {self.who}")
        fit(self, 820, 480)
        v = QVBoxLayout(self)
        info = QLabel("Claude wanted to open these sites, but they are not on your list of sites Claude may "
                      "open. Tick the ones to allow. (Claude chose them; look at the reasons, and double-click "
                      "a site to see its first page in your browser before you allow it.)")
        info.setWordWrap(True)
        v.addWidget(info)
        self.lst = QTreeWidget()
        self.lst.setHeaderLabels(["Site", "Why Claude wants it"])
        self.lst.setRootIsDecorated(False)
        self.lst.setColumnWidth(0, 250)
        self.lst.setWordWrap(True)
        self.lst.itemDoubleClicked.connect(self._open)
        self.wanted = research.wanted_sites(d, saved_hosts(win))
        for w in self.wanted:
            it = QTreeWidgetItem([w["host"], w["why"]])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Checked)
            it.setToolTip(1, w["why"] + ("\n\n" + "\n".join(w["urls"]) if w["urls"] else ""))
            it.setData(0, Qt.ItemDataRole.UserRole, w)
            self.lst.addTopLevelItem(it)
        v.addWidget(self.lst, 1)
        self.keep = QCheckBox("Add them to my list of sites for future research")
        self.keep.setChecked(True)
        v.addWidget(self.keep)
        v.addWidget(QLabel("Anything else Claude should know for the follow-up (optional):"))
        self.extra = QPlainTextEdit(research.last_instructions(d))
        self.extra.setMaximumHeight(80)
        v.addWidget(self.extra)
        running = win.research_running(d)
        note = QLabel("<small>" + (
            "Claude's window for this person is still open: <i>Allow now</i> lets it reach the sites at once; "
            "then tell it in its window to try them." if running else
            "<i>Research again</i> opens a new Claude window that reads the previous round's report and starts "
            "with these sites. The previous round is kept, and anything you have not reviewed yet is carried "
            "over.") + "</small>")
        note.setWordWrap(True)
        v.addWidget(note)
        bb = QDialogButtonBox()
        if running:
            b = bb.addButton("Allow now in the open Claude window", QDialogButtonBox.ButtonRole.ActionRole)
            b.clicked.connect(self.allow_now)
        self.again = bb.addButton("Allow and research again", QDialogButtonBox.ButtonRole.AcceptRole)
        self.again.setEnabled(not running)
        if running:
            self.again.setToolTip("Close Claude's window for this person first")
        bb.addButton(QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.research_again)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        if not self.wanted:
            info.setText("Claude did not ask for any site that is not already on your list.")
            self.again.setEnabled(False)

    def chosen(self):
        return [self.lst.topLevelItem(i).text(0) for i in range(self.lst.topLevelItemCount())
                if self.lst.topLevelItem(i).checkState(0) == Qt.CheckState.Checked]

    def _open(self, it, _col):
        w = it.data(0, Qt.ItemDataRole.UserRole)
        QDesktopServices.openUrl(QUrl(w["urls"][0] if w["urls"] else "https://" + w["host"] + "/"))

    def _remember(self, hosts):
        if not self.keep.isChecked():
            return
        saved = self.win.settings.get("research_hosts")
        if not isinstance(saved, list):
            saved = [[h, True] for h in research.DEFAULT_HOSTS]
        have = {h for h, _ in saved}
        saved = [[h, True if h in hosts else on] for h, on in saved] + [[h, True] for h in hosts if h not in have]
        self.win.settings["research_hosts"] = saved
        from shrub_paths import save_settings
        save_settings(self.win.settings)

    def allow_now(self):
        hosts = self.chosen()
        if not hosts:
            return
        try:
            research.allow_now(hosts)
        except Exception as e:
            QMessageBox.warning(self, "Allow sites", f"Could not allow them:\n{e}")
            return
        self._remember(hosts)
        QApplication.clipboard().setText("I have allowed " + ", ".join(hosts) + ". Please try them now.")
        QMessageBox.information(self, "Allow sites", "Allowed now: " + ", ".join(hosts) + ".\n\nTell Claude in "
                                "its window that it can try them (a message saying so is on the clipboard: "
                                "paste it there with right-click).")
        self.accept()

    def research_again(self):
        hosts = self.chosen()
        if not hosts:
            QMessageBox.information(self, "Allow sites", "Tick at least one site.")
            return
        self._remember(hosts)
        all_hosts = saved_hosts(self.win)
        all_hosts += [h for h in hosts if h not in all_hosts]
        if start_research(self, self.win, self.pid, all_hosts, self.extra.toPlainText(),
                          research.living_ok(self.d), new_hosts=hosts):
            self.accept()


def _run(win, wk):
    win.workers.add(wk)
    wk.finished.connect(lambda: win.workers.discard(wk))
    wk.start()


# ---- sign in ---------------------------------------------------------------------------------
class SigninDialog(QDialog):
    """Sign in to Claude in three steps, without the terminal (see shrub_signin.py)."""

    def __init__(self, win):
        import shrub_signin
        super().__init__(win)
        self.win = win
        self.console = shrub_signin.CONSOLE
        self.session = shrub_signin.ConsoleSession() if self.console else shrub_signin.Session()
        self.link = ""
        self.setWindowTitle("Sign in to Claude")
        fit(self, 620, 430)
        lay = QVBoxLayout(self)
        if self.console:
            self._build_console(lay)
            return
        intro = QLabel("Research with Claude needs you signed in to your Claude account (Pro, Max, Team "
                       "or Enterprise). FamilyShrub keeps this sign-in for its own Claude container only.")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        def step(n, text):
            l = QLabel(f"<b>{n}.</b> {text}")
            l.setWordWrap(True)
            lay.addWidget(l)
            return l
        self.s1 = step(1, "Getting the sign-in page ready (the first time also takes a moment to start "
                          "the container)…")
        self.status = QLabel()
        self.status.setStyleSheet("color:#555")
        lay.addWidget(self.status)
        self.s2 = step(2, "On the sign-in page, sign in to your Claude account if asked, and approve "
                          "(the page calls it <i>Claude Code</i>, which is what does the research).")
        row = QHBoxLayout()
        self.open_btn = QPushButton("Open the sign-in page")
        self.open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.link)))
        self.copy_btn = QPushButton("Copy the link")
        self.copy_btn.clicked.connect(lambda: (QApplication.clipboard().setText(self.link),
                                               self.status.setText("Link copied.")))
        row.addWidget(self.open_btn)
        row.addWidget(self.copy_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.s3 = step(3, "The page then shows a code. Copy it, paste it here, and press <i>Finish signing in</i>.")
        row = QHBoxLayout()
        self.code = QLineEdit()
        self.code.setPlaceholderText("Paste the code here")
        self.code.returnPressed.connect(self.finish)
        self.finish_btn = QPushButton("Finish signing in")
        self.finish_btn.clicked.connect(self.finish)
        row.addWidget(self.code, 1)
        row.addWidget(self.finish_btn)
        lay.addLayout(row)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.result, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._enable(False)
        self._work(lambda progress: (setattr(self.session, "log", progress), self.session.start())[1],
                   self._got_link)

    def _build_console(self, lay):
        """Windows: no pseudo-terminal to drive Claude through, so its sign-in opens in
        a console window of its own and the person follows it there."""
        intro = QLabel("Research with Claude needs you signed in to your Claude account (Pro, Max, Team "
                       "or Enterprise). FamilyShrub keeps this sign-in for its own Claude container only.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        for n, text in ((1, "A Claude window opens (the first time, it first builds the container, "
                            "which takes a few minutes)."),
                        (2, "In it, press <i>Enter</i> to choose your Claude account. Open the link it "
                            "shows (select it and press <i>Ctrl+C</i> to copy it, then paste it into your "
                            "browser), sign in and approve. The page calls it <i>Claude Code</i>."),
                        (3, "Copy the code the page shows, paste it into the Claude window (right-click "
                            "pastes) and press <i>Enter</i>. Then type <b>/exit</b> and press <i>Enter</i>: "
                            "the window closes and the sign-in is saved.")):
            l = QLabel(f"<b>{n}.</b> {text}")
            l.setWordWrap(True)
            lay.addWidget(l)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color:#555")
        lay.addWidget(self.status)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.result, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.status.setText("Opening the Claude window…")

        def run(progress):
            self.session.log = progress
            self.session.start()
            progress("Waiting for the Claude window to close (type /exit in it when you are signed in)…")
            return self.session.wait()
        self._work(run, self._finished)

    def _enable(self, on):
        for w in (self.open_btn, self.copy_btn, self.code, self.finish_btn, self.s2, self.s3):
            w.setEnabled(on)

    def _work(self, fn, done):
        wk = Worker(fn)
        wk.progress.connect(self.status.setText)
        wk.done.connect(done)
        wk.failed.connect(self._failed)
        _run(self.win, wk)

    def _got_link(self, link):
        self.link = link
        self.s1.setText("<b>1.</b> The sign-in page is ready. ✔")
        self._enable(True)
        QDesktopServices.openUrl(QUrl(link))
        self.status.setText("The sign-in page should now be open in your browser. If not, press "
                            "Open the sign-in page.")
        self.code.setFocus()

    def finish(self):
        code = self.code.text().strip()
        if not code:
            self.status.setText("Paste the code from the sign-in page first.")
            return
        self._enable(False)
        self._work(lambda progress: (setattr(self.session, "log", progress), self.session.finish(code))[1],
                   self._finished)

    def _finished(self, res):
        ok, text = res
        if ok:
            self.result.setText(f"<span style='color:#2e7d32;font-size:13pt'><b>Signed in. ✔</b></span><br>"
                                f"{html.escape(text)}. You can close this window.")
            self.status.setText("")
        else:
            self.result.setText(f"<span style='color:#c62828'><b>Not signed in.</b></span> "
                                f"{html.escape(text)}<br>Close this window and try again.")

    def _failed(self, msg):
        self.result.setText(f"<span style='color:#c62828'><b>Something went wrong.</b></span> {html.escape(msg)}")
        self.status.setText("")

    def done(self, r):
        if self.session.proc and self.session.proc.poll() is None:
            threading.Thread(target=self.session.stop, daemon=True).start()
        super().done(r)


# ---- start a research ------------------------------------------------------------------------
class ResearchDialog(QDialog):
    def __init__(self, win, pid):
        super().__init__(win)
        self.win, self.pid = win, pid
        tree = win.tree
        p = tree.people[pid]
        self.setWindowTitle(f"Research with Claude — {p.display()}")
        fit(self, 760, 640)
        lay = QVBoxLayout(self)
        gaps = research.gaps(tree, pid)
        head = QLabel(f"<b>{html.escape(p.display())}</b> {html.escape(p.years())}<br>"
                      f"The tree is missing: {html.escape(', '.join(gaps) or 'nothing obvious')}.<br>"
                      "<small>Claude opens in its own window, searches the web, and writes what it finds, "
                      "with sources, into a research folder beside your family file. Nothing enters your "
                      "tree until you review it with <i>Review Claude's findings</i>.</small>")
        head.setWordWrap(True)
        lay.addWidget(head)
        tabs = QTabWidget()
        # instructions
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel("Anything else Claude should know or look for (optional):"))
        self.extra = QPlainTextEdit()
        self.extra.setPlaceholderText("e.g. He may have served in the Civil War. Look for an Ohio death "
                                      "certificate. Ignore the John Smith who went to Oregon.")
        v.addWidget(self.extra)
        self.living = None
        if research.withheld(tree, pid):
            self.living = QCheckBox("This person may be living. Research them anyway (Claude is told to keep "
                                    "to openly published records and leave out anything private).")
            self.living.setStyleSheet("color:#b3261e")
            v.addWidget(self.living)
        sent = QLabel("<small>Sent to Claude: this person's names, dates, places and note, and their close "
                      "family's names and dates. Relatives who may be living are sent only as "
                      "\"a living person\"; private names are never sent.</small>")
        sent.setWordWrap(True)
        v.addWidget(sent)
        b = QPushButton("Show what Claude will be told…")
        b.clicked.connect(self.show_brief)
        v.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        tabs.addTab(w, "Instructions")
        # sites
        w = QWidget()
        v = QVBoxLayout(w)
        info = QLabel("Claude searches the web through Anthropic. To <i>open</i> a page it needs the page's "
                      "site to be on this list (exact host names). Anything else is refused; Claude will tell "
                      "you which sites it wanted, and you can allow one mid-session with Session ▸ Allow a "
                      "host in its window.")
        info.setWordWrap(True)
        v.addWidget(info)
        self.hosts = QListWidget()
        saved = win.settings.get("research_hosts")
        hosts = saved if isinstance(saved, list) else [[h, True] for h in research.DEFAULT_HOSTS]
        if isinstance(saved, list) and int(win.settings.get("research_hosts_pruned") or 0) < research.BLOCKED_VERSION:
            # once: drop the sites found to refuse automated access (re-adding one later is kept)
            hosts = [x for x in hosts if x[0] not in research.BLOCKED]
            win.settings["research_hosts"] = hosts
            win.settings["research_hosts_pruned"] = research.BLOCKED_VERSION
            from shrub_paths import save_settings
            save_settings(win.settings)
        for h, on in hosts:
            self._add_host(h, on)
        v.addWidget(self.hosts, 1)
        row = QHBoxLayout()
        self.new_host = QLineEdit()
        self.new_host.setPlaceholderText("www.example.org")
        self.new_host.returnPressed.connect(self.add_host)
        b1 = QPushButton("Add")
        b1.clicked.connect(self.add_host)
        b2 = QPushButton("Remove selected")
        b2.clicked.connect(lambda: [self.hosts.takeItem(self.hosts.row(i)) for i in self.hosts.selectedItems()])
        b3 = QPushButton("Restore the default list")
        b3.clicked.connect(self.reset_hosts)
        for x in (self.new_host, b1, b2, b3):
            row.addWidget(x)
        v.addLayout(row)
        tabs.addTab(w, "Sites Claude may open")
        lay.addWidget(tabs, 1)
        # sign-in + start
        row = QHBoxLayout()
        self.sign_lbl = QLabel()
        self.sign_btn = QPushButton("Sign in to Claude…")
        self.sign_btn.clicked.connect(self.sign_in)
        row.addWidget(self.sign_lbl, 1)
        row.addWidget(self.sign_btn)
        lay.addLayout(row)
        bb = QDialogButtonBox()
        self.start_btn = bb.addButton("Start the research", QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.start)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._sign_state()

    def _add_host(self, h, on=True):
        it = QListWidgetItem(h)
        it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.hosts.addItem(it)

    def add_host(self):
        import re
        h = self.new_host.text().strip().lower()
        h = re.sub(r"^https?://", "", h).split("/")[0]
        if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", h):
            QMessageBox.information(self, "Sites", "Give a host name such as www.example.org.")
            return
        if h in research.BLOCKED and QMessageBox.question(
                self, "Sites", f"{h} refused every automated request so far ({research.BLOCKED[h]}). "
                "Add it anyway?") != QMessageBox.StandardButton.Yes:
            return
        if h not in self._host_rows():
            self._add_host(h)
        self.new_host.clear()

    def reset_hosts(self):
        self.hosts.clear()
        for h in research.DEFAULT_HOSTS:
            self._add_host(h)

    def _host_rows(self):
        return [self.hosts.item(i).text() for i in range(self.hosts.count())]

    def chosen_hosts(self):
        return [self.hosts.item(i).text() for i in range(self.hosts.count())
                if self.hosts.item(i).checkState() == Qt.CheckState.Checked]

    def _sign_state(self):
        state, text = research.signin_state()
        ok = state in ("ok", "renews")
        self.sign_lbl.setText(("✔ " if ok else "⚠ ") + text + ("" if ok else " — sign in first, or type /login "
                                                                     "in the Claude window."))
        self.sign_btn.setText("Sign in again…" if ok else "Sign in to Claude…")

    def sign_in(self):
        why = research.unavailable()
        if why:
            QMessageBox.warning(self, "Research with Claude", why)
            return
        SigninDialog(self.win).exec()
        self._sign_state()

    def _living_ok(self):
        return bool(self.living and self.living.isChecked())

    def show_brief(self):
        txt = research.brief(self.win.tree, self.pid, self.chosen_hosts(), self.extra.toPlainText(),
                             self._living_ok())
        markdown_popup(self, "What Claude will be told", txt)

    def start(self):
        if self.living is not None and not self.living.isChecked():
            QMessageBox.information(self, "Research with Claude",
                                    "This person may be living. Tick the box on the Instructions tab to "
                                    "research them anyway.")
            return
        self.win.settings["research_hosts"] = [[self.hosts.item(i).text(),
                                                self.hosts.item(i).checkState() == Qt.CheckState.Checked]
                                               for i in range(self.hosts.count())]
        from shrub_paths import save_settings
        save_settings(self.win.settings)
        if start_research(self, self.win, self.pid, self.chosen_hosts(), self.extra.toPlainText(),
                          self._living_ok()):
            self.accept()


# ---- review findings ---------------------------------------------------------------------------
class FindingsDialog(QDialog):
    COLS = ["Bring in", "What", "In your tree", "Claude found", "Sources", "Verdict"]

    def __init__(self, win, d):
        super().__init__(win)
        self.win, self.d = win, d
        self.frag, self.report = research.load(d)
        pid = d.name.split("-", 1)[0]
        self.reviewed = research.is_reviewed(d)
        self.applied = research.read_applied(d)
        self.rows, self.matches = research.build_review(win.tree, self.frag, self.applied, pid, self.reviewed)
        who = win.tree.people[pid].display() if pid in win.tree.people else d.name
        self.who = who
        self.setWindowTitle(f"Claude's findings — {who}")
        fit(self, 1180, 680)
        lay = QVBoxLayout(self)
        intro = QLabel("Ticked rows are brought in. FamilyShrub ticks what has a source other than someone "
                       "else's family tree; it never ticks a fact that <b style='color:#b3261e'>differs</b> from "
                       "your tree (ticking one replaces your value and keeps the old one in a note). Double-click "
                       "a source to open it.")
        if self.reviewed:
            n_in = sum(1 for r in self.rows if r.brought)
            intro.setText(f"<b>You have reviewed these findings.</b> {n_in} row{'s' if n_in != 1 else ''} "
                          f"already in your tree from them {'are' if n_in != 1 else 'is'} greyed out and cannot "
                          "be brought in twice. Nothing else is ticked: tick a row you left out to bring it in now.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        wanted = research.wanted_sites(d, saved_hosts(win))
        if wanted:
            row = QHBoxLayout()
            lbl = QLabel(f"<b>Claude wanted {len(wanted)} more site{'s' if len(wanted) > 1 else ''}</b> that "
                         f"{'are' if len(wanted) > 1 else 'is'} not on your list: "
                         + html.escape(", ".join(w["host"] for w in wanted)))
            lbl.setWordWrap(True)
            lbl.setStyleSheet("background:#eef4fb; padding:4px")
            b = QPushButton("Allow sites and research again…")
            b.clicked.connect(lambda: (AllowSitesDialog(win, d).exec() and self.reject()))
            row.addWidget(lbl, 1)
            row.addWidget(b)
            lay.addLayout(row)
        split = QSplitter(Qt.Orientation.Vertical)
        self.table = QTreeWidget()
        self.table.setHeaderLabels(self.COLS)
        self.table.setRootIsDecorated(True)
        self.table.setAlternatingRowColors(True)
        hdr = self.table.header()
        for i, w in enumerate((90, 150, 210, 260, 280, 140)):
            self.table.setColumnWidth(i, w)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        self.table.itemChanged.connect(self._ticked)
        self.table.currentItemChanged.connect(self._show)
        self.table.itemDoubleClicked.connect(self._open)
        split.addWidget(self.table)
        bottom = QSplitter()
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        self.rep = QTextBrowser()
        self.rep.setOpenExternalLinks(True)
        self.rep.setMarkdown(self.report or "*Claude has not written report.md (yet).*")
        bottom.addWidget(self.detail)
        bottom.addWidget(self.rep)
        bottom.setSizes([420, 700])
        split.addWidget(bottom)
        split.setSizes([380, 240])
        lay.addWidget(split, 1)
        bb = QDialogButtonBox()
        b1 = bb.addButton("Tick all with sources", QDialogButtonBox.ButtonRole.ActionRole)
        b1.clicked.connect(lambda: self._tick_all(True))
        b2 = bb.addButton("Untick all", QDialogButtonBox.ButtonRole.ActionRole)
        b2.clicked.connect(lambda: self._tick_all(False))
        b3 = bb.addButton("Open the research folder", QDialogButtonBox.ButtonRole.ActionRole)
        b3.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(d))))
        b4 = bb.addButton("Show the brief…", QDialogButtonBox.ButtonRole.ActionRole)
        b4.setToolTip("What Claude was told for this research session (brief.md)")
        b4.setEnabled((Path(d) / "brief.md").is_file())
        b4.clicked.connect(self.show_brief)
        done = bb.addButton("Mark as reviewed", QDialogButtonBox.ButtonRole.ActionRole)
        done.setToolTip("Nothing (more) to bring in: clear \"findings ready\" without changing the tree")
        done.clicked.connect(self.mark_done)
        self.apply_btn = bb.addButton("Bring in ticked", QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(QDialogButtonBox.StandardButton.Close)
        bb.accepted.connect(self.bring_in)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._fill()

    def show_brief(self):
        p = Path(self.d) / "brief.md"
        try:
            txt = p.read_text(encoding="utf-8")
        except OSError as e:
            QMessageBox.warning(self, "Claude's findings", f"Could not read the brief:\n{e}")
            return
        t = datetime.fromtimestamp(p.stat().st_mtime)
        when = f"{t.day} {t:%b %Y, %H:%M}"
        markdown_popup(self, f"What Claude was told — {self.who} ({when})", txt)

    def _person_label(self, sid):
        tid = self.matches.get(sid)
        sp = self.frag.people[sid]
        if tid:
            return f"{self.win.tree.people[tid].display()}  (in your tree)"
        return f"NEW: {sp.display()} {sp.years()}".strip()

    def _fill(self):
        self.table.blockSignals(True)
        self.table.clear()
        groups = {}
        bold = QFont()
        bold.setBold(True)

        def group(key, text):
            if key not in groups:
                g = QTreeWidgetItem([text])
                g.setFont(0, bold)
                self.table.addTopLevelItem(g)
                g.setFirstColumnSpanned(True)
                g.setExpanded(True)
                groups[key] = g
            return groups[key]
        for r in self.rows:
            if r.kind in ("partner", "child", "marr-date", "marr-place", "marr-flag"):
                f = self.frag.families[r.sid]
                names = " and ".join(self.frag.people[x].display() for x in f.partners())
                g = group("F" + r.sid, f"Family: {names}")
            else:
                g = group("P" + r.sid, self._person_label(r.sid))
            src = "; ".join(s["title"] or s["url"] or "?" for s in r.sources) or "— no source given —"
            status = "brought" if r.brought else r.status
            it = QTreeWidgetItem(["", r.label, r.mine, r.theirs, src, STATUS_TEXT.get(status, status)])
            if not r.brought:                   # brought in already: no tick box, so never twice
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Checked if r.checked else Qt.CheckState.Unchecked)
            it.setData(0, Qt.ItemDataRole.UserRole, self.rows.index(r))
            it.setForeground(5, QBrush(QColor(STATUS_COLOUR.get(status, "#000"))))
            if not r.sources:
                it.setForeground(4, QBrush(QColor("#b3261e")))
            elif not r.strong():
                it.setText(4, src + "  (family trees only)")
                it.setForeground(4, QBrush(QColor("#8a6d1f")))
            for c in (2, 3, 4):
                it.setToolTip(c, it.text(c))
            g.addChild(it)
        self.table.blockSignals(False)
        self._deps()

    def _items(self):
        for i in range(self.table.topLevelItemCount()):
            g = self.table.topLevelItem(i)
            for k in range(g.childCount()):
                yield g.child(k)

    def _row(self, it):
        i = it.data(0, Qt.ItemDataRole.UserRole)
        return self.rows[i] if i is not None else None

    def _ticked(self, it, col):
        r = self._row(it)
        if r is None or col != 0:
            return
        r.checked = it.checkState(0) == Qt.CheckState.Checked
        self._deps()

    def _deps(self):
        """rows that need a new person stay greyed out until that person is ticked"""
        on = {r.sid for r in self.rows if r.kind == "person" and r.checked}
        self.table.blockSignals(True)
        for it in self._items():
            r = self._row(it)
            need = [x for x in r.data.get("needs", ()) if x not in on]
            dis = bool(need) or r.brought
            it.setToolTip(0, "Already in your tree from this research" if r.brought
                          else "Tick the new person first" if dis else "")
            it.setDisabled(dis)
        self.table.blockSignals(False)
        n = sum(1 for it in self._items() if not it.isDisabled() and self._row(it).checked)
        self.apply_btn.setText(f"Bring in ticked ({n})")
        self.apply_btn.setEnabled(n > 0)

    def _tick_all(self, on):
        for r in self.rows:
            r.checked = on and not r.brought and (r.strong() or r.kind == "person") \
                and r.status != "differs" and r.kind != "note"
        self._fill()

    def _show(self, it, _prev=None):
        r = self._row(it) if it else None
        if r is None:
            self.detail.clear()
            return
        out = [f"<b>{html.escape(r.label)}</b>: {html.escape(r.theirs)}"]
        if r.mine:
            out.append(f"<br>In your tree: {html.escape(r.mine)}")
        if not r.sources:
            out.append("<p style='color:#b3261e'>Claude gave no source for this.</p>")
        for s in r.sources:
            kind = research.SOURCE_KINDS.get(s["kind"], s["kind"] or "unknown kind")
            q = {"3": "original record", "2": "secondary", "1": "questionable", "0": "unreliable"}.get(s["quay"], "")
            out.append("<hr><b>" + html.escape(s["title"] or "(untitled)") + "</b><br>"
                       + html.escape(kind) + (f" · Claude rates it: {q}" if q else ""))
            if s["url"]:
                out.append(f"<br><a href='{html.escape(s['url'], quote=True)}'>{html.escape(s['url'])}</a>")
            if s["page"]:
                out.append(f"<br>Where: {html.escape(s['page'])}")
            if s["text"]:
                out.append(f"<br><i>“{html.escape(s['text'])}”</i>")
            if s["note"]:
                out.append(f"<br><small>{html.escape(s['note'])}</small>")
        self.detail.setHtml("".join(out))

    def _open(self, it, col):
        r = self._row(it)
        if r is not None and col == 4:
            for s in r.sources:
                if s["url"].startswith(("http://", "https://")):
                    QDesktopServices.openUrl(QUrl(s["url"]))
                    return

    def mark_done(self):
        research.mark_reviewed(self.d)
        self.win.research_poll()
        self.reject()

    def bring_in(self):
        for it in self._items():
            if it.isDisabled():
                self._row(it).checked = False
        import datetime
        self.win.checkpoint()
        title = f"Claude research for {self.who}, {datetime.date.today().isoformat()}"
        st = research.apply(self.win.tree, self.frag, self.rows, self.matches, title)
        # what is in the tree from this round: this time's rows, plus what was found there already
        # (so an older round, reviewed before this record was kept, keeps its greyed rows)
        research.record_applied(self.d, st["rows"] + [r.key() for r in self.rows if r.brought],
                                {**{sid: pid for sid, pid in self.matches.items()    # found, not REFN-linked
                                    if not research._subject_ref(self.frag.people[sid])}, **st["people"]})
        research.mark_reviewed(self.d)
        self.win.changed()
        self.win.research_poll()
        QMessageBox.information(self, "Claude's findings",
                                f"Brought in {st['facts']} facts, {st['links']} family links and "
                                f"{st['added']} new people. Each cites its sources and the source "
                                f"\"{title}\". Edit ▸ Undo takes it all back.")
        self.accept()


# ---- all researches --------------------------------------------------------------------------
class ResearchListDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Research with Claude")
        fit(self, 720, 440)
        v = QVBoxLayout(self)
        self.lst = QTreeWidget()
        self.lst.setHeaderLabels(["Person", "State", "Folder"])
        self.lst.setRootIsDecorated(False)
        self.lst.setColumnWidth(0, 240)
        self.lst.setColumnWidth(1, 200)
        self.lst.itemDoubleClicked.connect(lambda *_: self.review())
        v.addWidget(self.lst, 1)
        bb = QDialogButtonBox()
        b = bb.addButton("Review…", QDialogButtonBox.ButtonRole.ActionRole)
        b.clicked.connect(self.review)
        b = bb.addButton("Mark as reviewed", QDialogButtonBox.ButtonRole.ActionRole)
        b.clicked.connect(self.mark_done)
        b = bb.addButton("Allow sites and research again…", QDialogButtonBox.ButtonRole.ActionRole)
        b.clicked.connect(self.sites)
        b = bb.addButton("Open folder", QDialogButtonBox.ButtonRole.ActionRole)
        b.clicked.connect(self.folder)
        bb.addButton(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.fill()

    def fill(self):
        self.lst.clear()
        for d, pid, has, seen in research.all_research(research.research_root(self.win.path)):
            p = self.win.tree.people.get(pid)
            state = ("reviewed" if seen else "findings ready") if has else (
                "Claude working…" if self.win.research_running(d) else "no findings written")
            n = len(research.wanted_sites(d, saved_hosts(self.win)))
            if n:
                state += f" · wants {n} site{'s' if n > 1 else ''}"
            it = QTreeWidgetItem([p.display() if p else pid, state, d.name])
            it.setData(0, Qt.ItemDataRole.UserRole, str(d))
            if has and not seen:
                f = it.font(1)
                f.setBold(True)
                it.setFont(1, f)
            self.lst.addTopLevelItem(it)

    def _cur(self):
        it = self.lst.currentItem()
        from pathlib import Path
        return Path(it.data(0, Qt.ItemDataRole.UserRole)) if it else None

    def review(self):
        d = self._cur()
        if d is None:
            return
        if not research.has_result(d):
            QMessageBox.information(self, "Research with Claude", "Claude has not written any findings for "
                                    "this person yet.")
            return
        self.win.review_findings(d)
        self.fill()

    def mark_done(self):
        d = self._cur()
        if d is not None and research.has_result(d):
            research.mark_reviewed(d)
            self.win.research_poll()
            self.fill()

    def sites(self):
        d = self._cur()
        if d is None:
            return
        if AllowSitesDialog(self.win, d).exec():
            self.accept()
        else:
            self.fill()

    def folder(self):
        d = self._cur()
        if d is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))
