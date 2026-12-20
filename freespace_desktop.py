#!/usr/bin/env python3
"""FreeSpace (desktop) - find what is eating your disk. Biggest files first.

Run:  python3 freespace_desktop.py
Read-only scan. "Trash" moves items to the Trash (recoverable). Nothing goes online.
"""
import heapq, os, shutil, subprocess, sys, time
from datetime import datetime

from PySide6.QtCore import QTimer, Qt, QThread, Signal, QUrl, QRectF, QSettings, QEvent
from PySide6.QtGui import QDesktopServices, QColor, QPainter, QFont, QFontMetrics, QShortcut, QKeySequence
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QCheckBox, QProgressBar, QTableWidget, QTableWidgetItem, QFrame,
                               QHeaderView, QMessageBox, QFileDialog, QAbstractItemView, QMenu, QStyledItemDelegate,
                               QScrollArea, QStyle, QSizePolicy)

HOME = os.path.expanduser("~")
TOP_FILES, TOP_FOLDERS = 500, 200
PROTECTED = {"/", "/usr", "/etc", "/bin", "/sbin", "/lib", "/lib64", "/boot", "/var", "/proc", "/sys", "/dev", HOME}


def fmt(b):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if b < 1024 or u == "TB":
            return f"{b:.0f} {u}" if u == "B" else f"{b:.1f} {u}"
        b /= 1024


class Scanner(QThread):
    progress = Signal(object, object, str)
    done = Signal(dict)

    def __init__(self, root, same_fs):
        super().__init__()
        self.root, self.same_fs, self._stop = root, same_fs, False

    def stop(self):
        self._stop = True

    def run(self):
        root = self.root
        heap, dirs, exts = [], {}, {}
        count = total = 0
        try:
            root_dev = os.stat(root).st_dev
        except OSError:
            root_dev = None
        stack, last = [root], 0.0
        while stack and not self._stop:
            d = stack.pop()
            dsize = 0
            try:
                with os.scandir(d) as it:
                    for e in it:
                        try:
                            if e.is_symlink():
                                continue
                            if e.is_dir(follow_symlinks=False):
                                if self.same_fs and e.stat(follow_symlinks=False).st_dev != root_dev:
                                    continue
                                stack.append(e.path)
                            elif e.is_file(follow_symlinks=False):
                                st = e.stat(follow_symlinks=False)
                                sz = st.st_blocks * 512  # real disk usage
                                dsize += sz
                                count += 1
                                total += sz
                                item = (sz, e.path, st.st_mtime)
                                if len(heap) < TOP_FILES:
                                    heapq.heappush(heap, item)
                                elif sz > heap[0][0]:
                                    heapq.heapreplace(heap, item)
                                x = os.path.splitext(e.name)[1].lower() or "(none)"
                                exts[x] = exts.get(x, 0) + sz
                        except OSError:
                            continue
            except OSError:
                pass
            p = d
            while True:
                dirs[p] = dirs.get(p, 0) + dsize
                if p == root or len(p) <= len(root):
                    break
                p = os.path.dirname(p)
            now = time.monotonic()
            if now - last > 0.25:
                last = now
                self.progress.emit(count, total, d)
        self.done.emit({
            "root": root, "count": count, "total": total, "stopped": self._stop,
            "files": sorted(heap, reverse=True),
            "folders": sorted(dirs.items(), key=lambda kv: -kv[1])[:TOP_FOLDERS],
            "types": sorted(exts.items(), key=lambda kv: -kv[1])[:30],
        })


def style(dark, z=1.0):
    bg, card, ink, mute, line = (("#12151c", "#1b2029", "#e8ebf2", "#98a2b3", "#2b3340") if dark
                                 else ("#f6f7f9", "#ffffff", "#1c2230", "#667085", "#e4e7ec"))
    return f"""
    QMainWindow, #root {{ background:{bg}; }}
    QLabel {{ color:{ink}; }} #mute {{ color:{mute}; }} #title {{ font-weight:700; }}
    #card {{ background:{card}; border:1px solid {line}; border-radius:12px; }}
    QLineEdit {{ padding:8px 10px; border:1px solid {line}; border-radius:8px; background:{bg}; color:{ink}; }}
    QPushButton {{ padding:8px 14px; border:1px solid {line}; border-radius:8px; background:{card}; color:{ink}; }}
    QPushButton:hover {{ background:{line}; }}
    QPushButton#primary {{ background:#2f6fed; color:white; border-color:#2f6fed; }}
    QPushButton#primary:disabled {{ background:{line}; color:{mute}; }}
    QPushButton#chip {{ padding:4px 11px; border-radius:13px; }}
    QPushButton#chip:checked, QPushButton#tab:checked {{ background:#2f6fed; color:white; border-color:#2f6fed; }}
    QPushButton#danger {{ color:#d92d20; padding:4px 10px; }} QPushButton#small {{ padding:4px 10px; }}
    #chipscroll, #chipscroll > QWidget > QWidget {{ background:transparent; border:none; }}
    QCheckBox {{ color:{mute}; }}
    QProgressBar {{ background:{line}; border:none; border-radius:7px; max-height:14px; min-height:14px; }}
    QTableWidget {{ background:{card}; border:none; color:{ink}; gridline-color:{line}; }}
    QHeaderView::section {{ background:{card}; color:{mute}; border:none; border-bottom:1px solid {line}; padding:6px; font-weight:600; }}
    QTableWidget::item {{ border-bottom:1px solid {line}; }}
    QTableWidget::item:selected {{ background:rgba(47,111,237,0.15); }}
    """


class PathDelegate(QStyledItemDelegate):
    """Draws: folder (grey) + file name (bold) + date, with a thin size bar underneath - like the web version."""
    def paint(self, p, opt, idx):
        d = idx.data(Qt.UserRole) or {}
        p.save(); p.setRenderHint(QPainter.Antialiasing)
        r = opt.rect.adjusted(6, 4, -6, -4)
        pal = opt.palette
        if opt.state & QStyle.State_Selected:
            p.fillRect(opt.rect, QColor(47, 111, 237, 40))
        f = QFont(opt.font); f.setPointSizeF(f.pointSizeF() * 0.85)
        p.setFont(f); p.setPen(pal.placeholderText().color())
        fm = p.fontMetrics()
        p.drawText(r.adjusted(0, 0, 0, 0), Qt.AlignLeft | Qt.AlignTop,
                   fm.elidedText(d.get("dir", "") + ("   ·   " + d["extra"] if d.get("extra") else ""), Qt.ElideMiddle, r.width()))
        b = QFont(opt.font); b.setBold(True); p.setFont(b); p.setPen(pal.text().color())
        p.drawText(r.adjusted(0, fm.height(), 0, 0), Qt.AlignLeft | Qt.AlignTop,
                   p.fontMetrics().elidedText(d.get("name", ""), Qt.ElideMiddle, r.width()))
        y = opt.rect.bottom() - 7
        p.setPen(Qt.NoPen); p.setBrush(QColor(128, 128, 128, 50)); p.drawRoundedRect(QRectF(r.left(), y, r.width(), 5), 2.5, 2.5)
        p.setBrush(QColor("#f79009")); p.drawRoundedRect(QRectF(r.left(), y, max(3, r.width() * d.get("frac", 0)), 5), 2.5, 2.5)
        p.restore()


class BoldDelegate(QStyledItemDelegate):
    def initStyleOption(self, opt, idx):
        super().initStyleOption(opt, idx)
        opt.font.setBold(True)


def card():
    f = QFrame(); f.setObjectName("card")
    l = QVBoxLayout(f); l.setContentsMargins(16, 14, 16, 14)
    return f, l


class Win(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FreeSpace")
        self.resize(1100, 780)
        self.res, self.worker, self.root, self.tab, self.ext = None, None, "", "files", None
        dark = self.palette().window().color().lightness() < 128
        self.dark = dark
        self.setStyleSheet(style(dark))
        self._timer = QTimer(self); self._timer.setSingleShot(True); self._timer.setInterval(40); self._timer.timeout.connect(self.apply_zoom)
        self.base_pt = QApplication.font().pointSizeF()
        try:
            self.zoom = min(2.5, max(0.6, float(QSettings("FreeSpace", "FreeSpace").value("zoom", 1.0))))
        except (TypeError, ValueError):
            self.zoom = 1.0
        for keys, fn in ((("Ctrl+=", "Ctrl++"), lambda: self.set_zoom(self.zoom + 0.1)), (("Ctrl+-",), lambda: self.set_zoom(self.zoom - 0.1)),
                         (("Ctrl+0",), lambda: self.set_zoom(1.0))):
            for k in keys:
                QShortcut(QKeySequence(k), self, activated=fn)
        QApplication.instance().installEventFilter(self)

        c = QWidget(); c.setObjectName("root"); self.setCentralWidget(c)
        v = QVBoxLayout(c); v.setContentsMargins(24, 20, 24, 20); v.setSpacing(14)

        hr = QHBoxLayout()
        t = QLabel("FreeSpace"); t.setObjectName("title"); self.title_lbl = t; hr.addWidget(t); hr.addStretch()
        zl = QLabel("Zoom"); zl.setObjectName("mute"); hr.addWidget(zl)
        for txt, tip, fn in (("−", "Zoom out (Ctrl+-)", lambda: self.set_zoom(self.zoom - 0.1)),
                             ("100%", "Reset zoom (Ctrl+0)", lambda: self.set_zoom(1.0)),
                             ("+", "Zoom in (Ctrl++)", lambda: self.set_zoom(self.zoom + 0.1))):
            zb = QPushButton(txt); zb.setObjectName("small"); zb.setToolTip(tip); zb.clicked.connect(lambda _=False, fn=fn: fn())
            if txt == "100%": self.zoom_btn = zb
            hr.addWidget(zb)
        v.addLayout(hr)
        s = QLabel("See what is eating your disk — biggest first. Delete moves to Trash, so you can undo."); s.setObjectName("mute"); v.addWidget(s)

        f, l = card(); self.disk_lbl = QLabel(); self.disk_bar = QProgressBar(); self.disk_bar.setTextVisible(False)
        l.addWidget(self.disk_lbl); l.addWidget(self.disk_bar); v.addWidget(f)

        f, l = card()
        r = QHBoxLayout()
        self.path = QLineEdit(HOME); self.path.setPlaceholderText("Folder to scan"); self.path.returnPressed.connect(self.start)
        b = QPushButton("Browse…"); b.clicked.connect(self.browse)
        self.go = QPushButton("Scan"); self.go.setObjectName("primary"); self.go.clicked.connect(self.start)
        self.stopb = QPushButton("Stop"); self.stopb.clicked.connect(lambda: self.worker and self.worker.stop()); self.stopb.hide()
        for w in (self.path, b, self.go, self.stopb): r.addWidget(w)
        l.addLayout(r)
        r = QHBoxLayout()
        self.samefs = QCheckBox("Stay on this drive only"); self.samefs.setChecked(True); r.addWidget(self.samefs)
        for name, p in (("Home", HOME), ("Downloads", HOME + "/Downloads"), (".cache", HOME + "/.cache"), ("Whole drive (/)", "/")):
            q = QPushButton(name); q.setObjectName("chip"); q.setProperty("_bp", self.base_pt); self.fit_chip(q); q.clicked.connect(lambda _=False, p=p: self.quick(p)); r.addWidget(q)
        r.addStretch(); l.addLayout(r)
        self.status = QLabel(""); self.status.setObjectName("mute"); l.addWidget(self.status)
        v.addWidget(f)

        # results
        self.out, ol = card(); self.out.hide()
        self.sum = QLabel(); self.sum.setStyleSheet("font-weight:600"); ol.addWidget(self.sum)
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFixedHeight(46); sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded); sc.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setObjectName("chipscroll")
        self.chipw = QWidget(); self.chips = QHBoxLayout(self.chipw); self.chips.setContentsMargins(0, 0, 0, 0)
        sc.setWidget(self.chipw); ol.addWidget(sc)

        r = QHBoxLayout()
        self.tbtn = {}
        for key, label in (("files", "Biggest files"), ("dirs", "Biggest folders")):
            q = QPushButton(label); q.setObjectName("tab"); q.setCheckable(True)
            q.clicked.connect(lambda _=False, k=key: self.set_tab(k)); self.tbtn[key] = q; r.addWidget(q)
        self.tbtn["files"].setChecked(True)
        r.addStretch()
        self.filter = QLineEdit(); self.filter.setPlaceholderText("Filter by name…"); self.filter.setMaximumWidth(260)
        self.filter.textChanged.connect(self.fill); r.addWidget(self.filter); ol.addLayout(r)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["SIZE", "PATH", ""])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows); self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide(); self.table.setShowGrid(False); self.table.setFocusPolicy(Qt.NoFocus)
        self.table.verticalHeader().setDefaultSectionSize(52)
        h = self.table.horizontalHeader(); h.setSectionResizeMode(0, QHeaderView.Fixed); self.table.setColumnWidth(0, 95)
        h.setSectionResizeMode(1, QHeaderView.Stretch); h.setSectionResizeMode(2, QHeaderView.Fixed); self.table.setColumnWidth(2, 130)
        h.setSectionsClickable(False)
        self.table.setItemDelegateForColumn(1, PathDelegate(self.table))
        self.table.setItemDelegateForColumn(0, BoldDelegate(self.table))
        ol.addWidget(self.table)
        v.addWidget(self.out)
        self.vlay = v
        self.pad = QWidget(); v.addWidget(self.pad, 1)  # soaks up spare space until results appear
        self.apply_zoom()
        self.disk()

    # ---- zoom
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Wheel and ev.modifiers() & Qt.ControlModifier:
            self.set_zoom(self.zoom + (0.1 if ev.angleDelta().y() > 0 else -0.1))
            return True
        return super().eventFilter(obj, ev)

    def set_zoom(self, z):
        z = round(min(2.5, max(0.6, z)), 2)
        if z == self.zoom:
            return
        self.zoom = z
        self.zoom_btn.setText(f"{round(z*100)}%")
        QSettings("FreeSpace", "FreeSpace").setValue("zoom", z)
        self._timer.start()  # coalesce rapid wheel/key presses into one redraw

    def fit_chip(self, q):
        """Give a chip its own font and an exact width, so it is never squeezed or clipped."""
        q.setFont(self.chip_font()); q.ensurePolished()
        big = QFont(q.font()); big.setPointSizeF(self.base_pt * self.zoom)  # measure with the larger size: never clips
        q.setFixedWidth(QFontMetrics(big).horizontalAdvance(q.text()) + int(30 * self.zoom))
        q.setFixedHeight(int(28 * self.zoom))

    def chip_font(self):
        f = QFont(self.font()); f.setPointSizeF(self.base_pt * self.zoom * 0.85); return f

    def apply_zoom(self):
        z = self.zoom
        self.setUpdatesEnabled(False)
        # Style-sheet widgets pin their own font, so scale each widget from its remembered original size.
        for w in self.findChildren(QWidget):
            bp = w.property("_bp")
            if bp is None:
                bp = w.font().pointSizeF()
                if bp <= 0:
                    continue
                w.setProperty("_bp", bp)
            k = 1.9 if w is self.title_lbl else 0.85 if w.objectName() == "chip" else 1.0
            nf = QFont(w.font()); nf.setPointSizeF(bp * k * z); w.setFont(nf)
            if w.objectName() == "chip":
                self.fit_chip(w)
        self.setFont(QFont(self.font().family(), int(self.base_pt * z)))
        self.zoom_btn.setText(f"{round(z*100)}%")
        self.table.verticalHeader().setDefaultSectionSize(int(52 * z))
        for r in range(self.table.rowCount()):
            self.table.setRowHeight(r, int(52 * z))
        self.table.setColumnWidth(0, int(95 * z)); self.table.setColumnWidth(2, int(135 * z))
        for sc in self.findChildren(QScrollArea):
            sc.setFixedHeight(int(46 * z))
        self.setUpdatesEnabled(True)

    # ---- disk bar
    def disk(self):
        try:
            u = shutil.disk_usage(self.path.text() if os.path.isdir(self.path.text()) else HOME)
        except OSError:
            return
        pct = u.used / u.total * 100
        self.disk_lbl.setText(f"<b>{fmt(u.used)}</b> used of {fmt(u.total)} &middot; <b style='color:#12b76a'>{fmt(u.free)} free</b>")
        self.disk_bar.setValue(int(pct))
        col = "#d92d20" if pct > 90 else "#f79009" if pct > 75 else "#2f6fed"
        self.disk_bar.setStyleSheet(f"QProgressBar::chunk{{background:{col};border-radius:7px}}")

    # ---- scanning
    def browse(self):
        d = QFileDialog.getExistingDirectory(self, "Choose folder to scan", self.path.text())
        if d:
            self.path.setText(d); self.disk()

    def quick(self, p):
        self.path.setText(p); self.samefs.setChecked(p != "/"); self.disk(); self.start()

    def start(self):
        root = os.path.realpath(os.path.expanduser(self.path.text() or HOME))
        if not os.path.isdir(root):
            return QMessageBox.warning(self, "FreeSpace", "Folder not found.")
        if self.worker and self.worker.isRunning():
            return
        self.root = root; self.out.hide(); self.pad.show(); self.vlay.setStretchFactor(self.out, 0)
        self.go.setEnabled(False); self.stopb.show()
        self.worker = Scanner(root, self.samefs.isChecked())
        self.worker.progress.connect(lambda n, b, d: self.status.setText(f"Scanning… {n:,} files, {fmt(b)} — {d}"))
        self.worker.done.connect(self.finished)
        self.worker.start()

    def finished(self, res):
        self.res, self.ext = res, None
        self.go.setEnabled(True); self.stopb.hide(); self.status.setText("")
        self.pad.hide(); self.out.show(); self.vlay.setStretchFactor(self.out, 1); self.render()
        self.disk()

    def render(self):
        res = self.res
        self.sum.setText(f"{'Stopped early (partial): ' if res['stopped'] else ''}{res['count']:,} files, {fmt(res['total'])} in {res['root']}")
        while self.chips.count():
            it = self.chips.takeAt(0)
            w = it.widget()
            if w:
                w.setParent(None)  # vanish now, not at next event-loop turn
                w.deleteLater()
        lab = QLabel("By type:"); lab.setObjectName("mute"); self.chips.addWidget(lab)
        for e, sz in res["types"][:12]:
            q = QPushButton(f"{e} {fmt(sz)}"); q.setObjectName("chip"); q.setCheckable(True); q.setChecked(self.ext == e)
            q.setProperty("_bp", self.base_pt); self.fit_chip(q)
            q.clicked.connect(lambda _=False, e=e: self.pick_ext(e)); self.chips.addWidget(q)
        self.chips.addStretch()
        self.fill()

    def pick_ext(self, e):
        self.ext = None if self.ext == e else e
        self.tab = "files"; self.tbtn["files"].setChecked(True); self.tbtn["dirs"].setChecked(False)
        self.render()

    def set_tab(self, k):
        self.tab = k
        for kk, b in self.tbtn.items():
            b.setChecked(kk == k)
        self.fill()

    # ---- table
    def fill(self, *_):
        if not self.res:
            return
        q = self.filter.text().lower()
        if self.tab == "files":
            rows = []
            for s, p, m in self.res["files"]:
                if q and q not in p.lower():
                    continue
                if self.ext and (os.path.splitext(p)[1].lower() or "(none)") != self.ext:
                    continue
                rows.append((s, p, "modified " + datetime.fromtimestamp(m).strftime("%d %b %Y")))
        else:
            rows = [(s, p, "") for p, s in self.res["folders"] if not q or q in p.lower()]
        t = self.table
        t.setRowCount(0)  # also drops old row buttons
        t.setRowCount(len(rows))
        t.verticalHeader().setDefaultSectionSize(int(52 * self.zoom))
        mx = rows[0][0] if rows else 1
        for i, (s, p, extra) in enumerate(rows):
            it = QTableWidgetItem(fmt(s)); it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            t.setItem(i, 0, it)
            pi = QTableWidgetItem(); pi.setToolTip(p)
            pi.setData(Qt.UserRole, {"dir": os.path.dirname(p) + "/", "name": os.path.basename(p) or p, "extra": extra, "frac": s / mx if mx else 0})
            t.setItem(i, 1, pi)
            w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 6, 0); hl.setSpacing(6)
            sb = QPushButton("Show"); sb.setObjectName("small"); sb.clicked.connect(lambda _=False, p=p: self.show_path(p))
            tb = QPushButton("Trash"); tb.setObjectName("danger"); tb.clicked.connect(lambda _=False, p=p: self.trash(p))
            hl.addWidget(sb); hl.addWidget(tb); t.setCellWidget(i, 2, w)
        if self.zoom != 1.0:
            self.apply_zoom()

    # ---- actions
    def show_path(self, p):
        if os.path.lexists(p):
            QDesktopServices.openUrl(QUrl.fromLocalFile(p if os.path.isdir(p) else os.path.dirname(p)))

    def trash(self, p):
        rp = os.path.realpath(p)
        if rp in PROTECTED or not (rp == self.root or rp.startswith(self.root.rstrip("/") + "/")) or not os.path.lexists(rp):
            return QMessageBox.warning(self, "FreeSpace", "This item is protected or no longer exists.")
        kind = "folder and everything inside it" if os.path.isdir(rp) else "file"
        if QMessageBox.question(self, "Move to Trash?", f"Move this {kind} to the Trash?\n\n{rp}\n\nYou can restore it from the Trash.") != QMessageBox.Yes:
            return
        r = subprocess.run(["gio", "trash", rp], capture_output=True, text=True)
        if r.returncode != 0:
            return QMessageBox.critical(self, "FreeSpace", (r.stderr or "Could not move to Trash.").strip())
        pre = rp + "/"
        self.res["files"] = [x for x in self.res["files"] if x[1] != rp and not x[1].startswith(pre)]
        self.res["folders"] = [x for x in self.res["folders"] if x[0] != rp and not x[0].startswith(pre)]
        self.fill(); self.disk()
        self.status.setText(f"Moved to Trash: {rp}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = Win(); w.show()
    sys.exit(app.exec())
