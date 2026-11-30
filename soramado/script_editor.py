"""台本エディタ：命令を選んで並べ、長さ（秒）をいつも見ながら台本を書く。

・左の一覧から命令をダブルクリックすると、カーソルの下の行に書き方の見本が入る。
・下に「待つ・回る」の合計の長さと、目標の長さとの差が出る。「最後の『待つ』で合わせる」で、ぴったりにできる。
・書き方の間違いは、その行が赤くなり、下に理由が出る。
・「いまの空を入れる」で、画面に見えている時刻・場所・向き・視野を命令にして入れる。
・「再生」「ここから再生」「速回しで試す」「再生して録画」は、そらみ窓の画面で動く。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QVBoxLayout,
                               QWidget)

from . import script as scr
from . import i18n
from .i18n import tr

NEW_TEXT = """# 台本の名前
# 「待つ」の合計が動画の長さになります（下に出ます）。

時刻 2026-12-01 18:00
地上 大阪
止める
向く 南 40
視野 100
テロップ 見出し
字幕 説明の文
待つ 5
テロップ なし
"""


def _first_usage(usage: str) -> str:
    return usage.split("／")[0].replace("　", " ").strip()


def command_at(text: str, cursor_line: int) -> float:
    """cursor_line 行目（1から）が始まるまでの「待つ・回る」の合計秒。書き方の間違いのある行は数えない。"""
    total = 0.0
    for n, raw in enumerate(text.splitlines(), 1):
        if n >= cursor_line:
            break
        try:
            cmds = scr.parse(raw)
        except scr.ScriptError:
            continue
        total += scr.estimate(cmds)[0]
    return total


def check(text: str):
    """（エラーのある行番号の集まり, エラーの文の並び）"""
    bad, msgs = set(), []
    for n, raw in enumerate(text.splitlines(), 1):
        if not raw.split("#", 1)[0].strip():
            continue
        try:
            scr.parse(raw)
        except scr.ScriptError as exc:
            if "命令が1つもありません" in str(exc):
                continue
            bad.add(n)
            msgs.append(str(exc).replace("1行目", f"{n}行目"))
    return bad, msgs


class _Highlight(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.bad = set()
        self.f_cmd = QTextCharFormat()
        self.f_cmd.setForeground(QColor("#4fa3ff"))
        self.f_cmd.setFontWeight(QFont.Bold)
        self.f_wait = QTextCharFormat()
        self.f_wait.setForeground(QColor("#ffb04f"))
        self.f_wait.setFontWeight(QFont.Bold)
        self.f_note = QTextCharFormat()
        self.f_note.setForeground(QColor("#8a8f98"))
        self.f_bad = QTextCharFormat()
        self.f_bad.setBackground(QColor(200, 40, 40, 70))
        self.f_bad.setUnderlineStyle(QTextCharFormat.WaveUnderline)
        self.f_bad.setUnderlineColor(QColor("#ff5050"))

    def highlightBlock(self, text):
        n = self.currentBlock().blockNumber() + 1
        if n in self.bad:
            self.setFormat(0, len(text), self.f_bad)
            return
        s = text.lstrip()
        off = len(text) - len(s)
        if s.startswith("#"):
            self.setFormat(0, len(text), self.f_note)
            return
        head = s.replace("　", " ").split(" ", 1)[0]
        op = scr.ALIASES.get(head) or scr.ALIASES.get(head.lower())
        if op:
            self.setFormat(off, len(head), self.f_wait if op in ("待つ", "回る") else self.f_cmd)
        if op not in ("字幕", "テロップ", "話す", "話しながら") and "#" in text:
            i = text.index("#")
            self.setFormat(i, len(text) - i, self.f_note)


class ScriptEditor(QDialog):
    """そらみ窓の台本エディタ（app の MainWindow から開く）。"""

    def __init__(self, app_win):
        super().__init__(app_win, Qt.Window)
        self.win = app_win
        self.path: str | None = None
        self.setMinimumSize(900, 600)
        self.resize(1180, 760)

        root = QVBoxLayout(self)
        # ── 上のボタン
        bar = QHBoxLayout()
        self.b_new = QPushButton(tr("新しく"))
        self.b_open = QPushButton(tr("開く…"))
        self.b_save = QPushButton(tr("保存"))
        self.b_saveas = QPushButton(tr("名前をつけて保存…"))
        self.b_now = QPushButton(tr("いまの空を入れる"))
        self.b_now.setToolTip(tr("画面に見えている時刻・場所・向き・視野を、命令にしてカーソルの下に入れます"))
        for b in (self.b_new, self.b_open, self.b_save, self.b_saveas):
            bar.addWidget(b)
        bar.addSpacing(16)
        bar.addWidget(self.b_now)
        bar.addStretch(1)
        self.b_play = QPushButton(tr("▶ 再生"))
        self.b_here = QPushButton(tr("▶ カーソルの行から"))
        self.b_here.setToolTip(tr("前の行の時刻・場所・向きなどは一気に済ませて、カーソルの行から見せます"))
        self.b_fast = QPushButton(tr("⏩ 4倍速で試す"))
        self.b_fast.setToolTip(tr("「待つ」「回る」を4倍速にして、流れを手早く確かめます（声は出さず、セリフをテロップで見せます）"))
        self.b_rec = QPushButton(tr("● 再生して録画"))
        self.b_stop = QPushButton(tr("■ 止める"))
        for b in (self.b_play, self.b_here, self.b_fast, self.b_rec, self.b_stop):
            bar.addWidget(b)
        root.addLayout(bar)

        # ── 左：命令の一覧　右：台本
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("命令をさがす（例：時刻、望遠鏡）"))
        ll.addWidget(self.find)
        self.cmds = QListWidget()
        for ja, en, usage, desc in scr.COMMANDS:
            it = QListWidgetItem(f"{en}  ({ja})" if i18n.EN_MODE else f"{ja}　{_first_usage(usage)}")
            it.setData(Qt.UserRole, (ja, usage, desc))
            it.setToolTip(f"{usage}\n{desc}")
            self.cmds.addItem(it)
        ll.addWidget(self.cmds, 1)
        self.cmd_help = QLabel(tr("命令をダブルクリックすると、カーソルの下の行に入ります"))
        self.cmd_help.setWordWrap(True)
        self.cmd_help.setMinimumHeight(90)
        self.cmd_help.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        ll.addWidget(self.cmd_help)
        split.addWidget(left)

        self.edit = QPlainTextEdit()
        f = self.edit.font()
        f.setPointSizeF(max(11.0, f.pointSizeF() * 1.15))
        self.edit.setFont(f)
        self.edit.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.hl = _Highlight(self.edit.document())
        split.addWidget(self.edit)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([330, 850])
        root.addWidget(split, 1)

        # ── 下：長さと間違い
        low = QHBoxLayout()
        self.len_lbl = QLabel()
        f2 = self.len_lbl.font()
        f2.setPointSizeF(f2.pointSizeF() * 1.25)
        f2.setBold(True)
        self.len_lbl.setFont(f2)
        low.addWidget(self.len_lbl)
        low.addSpacing(20)
        low.addWidget(QLabel(tr("目標の長さ")))
        self.target = QDoubleSpinBox()
        self.target.setRange(0, 7200)
        self.target.setDecimals(1)
        self.target.setSuffix(tr(" 秒"))
        self.target.setSpecialValueText("—")
        low.addWidget(self.target)
        self.diff_lbl = QLabel()
        low.addWidget(self.diff_lbl)
        self.b_fit = QPushButton(tr("最後の「待つ」で合わせる"))
        low.addWidget(self.b_fit)
        low.addStretch(1)
        self.cur_lbl = QLabel()
        low.addWidget(self.cur_lbl)
        root.addLayout(low)
        self.err_lbl = QLabel()
        self.err_lbl.setWordWrap(True)
        self.err_lbl.setStyleSheet("color:#ff6a6a")
        root.addWidget(self.err_lbl)

        st = QSettings()
        self.target.setValue(float(st.value("script_editor/target", 117.0)))

        # ── つなぐ
        self.b_new.clicked.connect(self.new)
        self.b_open.clicked.connect(self.open_dialog)
        self.b_save.clicked.connect(self.save)
        self.b_saveas.clicked.connect(self.save_as)
        self.b_now.clicked.connect(self.insert_now)
        self.b_play.clicked.connect(lambda: self._play())
        self.b_here.clicked.connect(lambda: self._play(from_line=self._cursor_line()))
        self.b_fast.clicked.connect(lambda: self._play(fast=4.0))
        self.b_rec.clicked.connect(lambda: self._play(record=True))
        self.b_stop.clicked.connect(self._stop)
        self.b_fit.clicked.connect(self.fit)
        self.find.textChanged.connect(self._filter)
        self.cmds.itemDoubleClicked.connect(self._insert_cmd)
        self.cmds.currentItemChanged.connect(self._show_help)
        self.target.valueChanged.connect(self._update)
        self.edit.textChanged.connect(lambda: self._timer.start())
        self.edit.cursorPositionChanged.connect(self._update_cursor)
        self.edit.document().modificationChanged.connect(lambda _m: self._title())
        QShortcut(QKeySequence.Save, self, activated=self.save)
        QShortcut(QKeySequence("F5"), self, activated=lambda: self._play())
        self._timer = QTimer(self, singleShot=True, interval=300)
        self._timer.timeout.connect(self._update)

        last = st.value("script_editor/last", "")
        if last and Path(last).is_file() and self.load(last, quiet=True):
            pass
        else:
            self.new(ask=False)

    # ------------------------------------------------------------ ファイル
    def _title(self):
        name = Path(self.path).name if self.path else tr("新しい台本")
        mark = "＊" if self.edit.document().isModified() else ""
        self.setWindowTitle(f"{mark}{name} — {tr('台本エディタ')}")

    def _ok_to_drop(self) -> bool:
        if not self.edit.document().isModified():
            return True
        r = QMessageBox.question(self, tr("台本エディタ"), tr("書きかえた台本を保存しますか？"),
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def new(self, ask=True):
        if ask and not self._ok_to_drop():
            return
        self.path = None
        self.edit.setPlainText(NEW_TEXT)
        self.edit.document().setModified(False)
        self._title()
        self._update()

    def open_dialog(self):
        if not self._ok_to_drop():
            return
        start = str(Path(self.path).parent) if self.path else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, tr("台本を開く"), start,
                                              tr("台本 (*.txt *.soramado);;すべてのファイル (*)"))
        if path:
            self.load(path)

    def load(self, path, quiet=False) -> bool:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            if not quiet:
                QMessageBox.warning(self, tr("台本エディタ"), tr("台本を読めませんでした。\n\n") + str(exc))
            return False
        self.path = path
        self.edit.setPlainText(text)
        self.edit.document().setModified(False)
        QSettings().setValue("script_editor/last", path)
        self._title()
        self._update()
        return True

    def save(self) -> bool:
        if not self.path:
            return self.save_as()
        try:
            Path(self.path).write_text(self.edit.toPlainText(), encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, tr("台本エディタ"), str(exc))
            return False
        self.edit.document().setModified(False)
        QSettings().setValue("script_editor/last", self.path)
        self._title()
        return True

    def save_as(self) -> bool:
        start = self.path or str(Path.home() / "soramado_daihon.txt")
        path, _ = QFileDialog.getSaveFileName(self, tr("台本を保存"), start, tr("台本 (*.txt)"))
        if not path:
            return False
        if not Path(path).suffix:
            path += ".txt"
        self.path = path
        return self.save()

    def closeEvent(self, ev):
        if not self._ok_to_drop():
            ev.ignore()
            return
        QSettings().setValue("script_editor/target", self.target.value())
        super().closeEvent(ev)

    # ------------------------------------------------------------ 書く
    def _cursor_line(self) -> int:
        return self.edit.textCursor().blockNumber() + 1

    def _insert_line(self, text):
        c = self.edit.textCursor()
        c.movePosition(QTextCursor.EndOfBlock)
        if c.block().text().strip():
            c.insertText("\n" + text)
        else:
            c.insertText(text)
        self.edit.setTextCursor(c)
        self.edit.setFocus()

    def _insert_cmd(self, it):
        ja, usage, _desc = it.data(Qt.UserRole)
        self._insert_line(_first_usage(usage) if usage.startswith(ja) else ja)

    def _show_help(self, it, _prev=None):
        if it is None:
            return
        _ja, usage, desc = it.data(Qt.UserRole)
        self.cmd_help.setText(f"<b>{tr(usage)}</b><br>{tr(desc)}")

    def _filter(self, word):
        w = word.strip().lower()
        for i in range(self.cmds.count()):
            it = self.cmds.item(i)
            ja, usage, desc = it.data(Qt.UserRole)
            it.setHidden(bool(w) and w not in f"{ja} {usage} {desc} {it.text()}".lower())

    def insert_now(self):
        self._insert_line("\n".join(self.win.script_lines_for_now()))

    def fit(self):
        t = self.target.value()
        if t <= 0:
            return
        try:
            text, d = scr.fit_last_wait(self.edit.toPlainText(), t)
        except scr.ScriptError as exc:
            QMessageBox.information(self, tr("台本エディタ"), str(exc))
            return
        if abs(d) < 1e-6:
            return
        c = self.edit.textCursor()
        pos = c.position()
        c.select(QTextCursor.Document)
        c.insertText(text)                       # 1回の「元に戻す」で戻せるように
        c.setPosition(min(pos, len(text)))
        self.edit.setTextCursor(c)

    # ------------------------------------------------------------ 長さ・間違い
    def _update(self):
        text = self.edit.toPlainText()
        bad, msgs = check(text)
        if bad != self.hl.bad:
            self.hl.bad = bad
            self.hl.rehighlight()
        more = len(msgs) - 6
        self.err_lbl.setText("\n".join(msgs[:6]) + (f"\n… +{more}" if more > 0 else ""))
        self.err_lbl.setVisible(bool(msgs))
        total, var = 0.0, {}
        try:
            total, var = scr.estimate(scr.parse(text))
        except scr.ScriptError:
            for n, raw in enumerate(text.splitlines(), 1):
                if n not in bad:
                    try:
                        t, v = scr.estimate(scr.parse(raw))
                    except scr.ScriptError:
                        continue
                    total += t
                    for k, c in v.items():
                        var[k] = var.get(k, 0) + c
        en = i18n.EN_MODE
        sec = (lambda x: f"{x:.1f} s") if en else scr.fmt_sec
        extra = ", ".join(f"{scr.COMMAND_EN.get(k, k)} ×{c}" for k, c in var.items()) if en else \
            "、".join(f"{k}{c}回" for k, c in var.items())
        if en:
            self.len_lbl.setText(f"Length {sec(total)}" + (f"  + {extra} (varies by scene)" if extra else ""))
        else:
            self.len_lbl.setText(f"長さ {sec(total)}" + (f"　＋ {extra}（長さは場面しだい）" if extra else ""))
        tg = self.target.value()
        if tg <= 0:
            self.diff_lbl.setText("")
            self.b_fit.setEnabled(False)
        else:
            d = total - tg
            if abs(d) < 0.05:
                self.diff_lbl.setText("<span style='color:#5fd35f'>" + tr("ぴったり") + "</span>")
            elif d < 0:
                msg = f"{sec(-d)} short" if en else f"あと {sec(-d)} 足りない"
                self.diff_lbl.setText(f"<span style='color:#ffb04f'>{msg}</span>")
            else:
                msg = f"{sec(d)} too long" if en else f"{sec(d)} 長い"
                self.diff_lbl.setText(f"<span style='color:#ff6a6a'>{msg}</span>")
            self.b_fit.setEnabled(abs(d) >= 0.05)
        self._update_cursor()

    def _update_cursor(self):
        n = self._cursor_line()
        t = command_at(self.edit.toPlainText(), n)
        self.cur_lbl.setText(f"Line {n}  starts at ≈{t:.1f} s" if i18n.EN_MODE else f"{n}行目　{scr.fmt_sec(t)}ごろから")

    # ------------------------------------------------------------ 再生
    def _play(self, record=False, fast=1.0, from_line=0):
        text = self.edit.toPlainText()
        if self.path:
            self.win._script_dir = str(Path(self.path).parent)
        title = Path(self.path).stem if self.path else tr("新しい台本")
        self.win.play_script(text, title, record=record, fast=fast, from_line=from_line)

    def _stop(self):
        self.win.stop_tour()
