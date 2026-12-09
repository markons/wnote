"""wnote - sticky notes for engineers on Windows.

Copyright (c) 2026 Gabor Markon. All rights reserved.
Use is governed by the LICENSE file; it is not open source.

Run without arguments to start the app (use pythonw to hide the console).
Run with a command to talk to the running app, e.g.:
    python wnote.py list
    python wnote.py get <id>
    python wnote.py help
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

APP_NAME = "wnote"
SERVER_NAME = os.environ.get("WNOTE_SERVER") or f"wnote-{os.environ.get('USERNAME', 'user')}"
DATA_DIR = Path(os.environ.get("WNOTE_DATA") or Path(os.environ.get("APPDATA", Path.home())) / APP_NAME)
NOTES_FILE = DATA_DIR / "notes.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
IMAGES_DIR = DATA_DIR / "images"


# ---------------------------------------------------------------------------
# CLI client (no Qt GUI needed)
# ---------------------------------------------------------------------------
CLI_HELP = """wnote commands (the app must be running; it is started if not):
  list [--all]                 notes as JSON: id, title, hidden, archived
  get ID                       a note as Markdown
  set ID                       replace a note with Markdown read from stdin
  append ID [TEXT]             append Markdown (TEXT or stdin) to a note
  new [TEXT]                   new note from Markdown (TEXT or stdin); prints id
  show ID | hide ID | archive ID | restore ID | delete ID
  color ID yellow|green|pink|purple|blue|gray|dark
  pin ID on|off                keep on top
  highlight ID LINE            light up a line (1-based, of the Markdown text)
  find PATTERN [--regex]       search all notes, also hidden and archived
  install-claude-skill         teach Claude Code the wnote command
Every change shows in the open note at once, and Ctrl+Z takes it back."""


def cli_main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr, sys.stdin):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    if argv[0] in ("help", "-h", "--help"):
        print(CLI_HELP)
        return 0
    if argv[0] == "install-claude-skill":
        return install_claude_skill()
    stdin_cmds = {"set"}
    text_cmds = {"append": 2, "new": 1}
    if argv[0] in stdin_cmds or (argv[0] in text_cmds and len(argv) <= text_cmds[argv[0]]):
        if not sys.stdin.isatty():
            argv = argv + [sys.stdin.read()]
    from PySide6.QtNetwork import QLocalSocket

    def connect():
        s = QLocalSocket()
        s.connectToServer(SERVER_NAME)
        return s if s.waitForConnected(1000) else None

    sock = connect()
    if sock is None:
        start_detached()
        for _ in range(40):
            time.sleep(0.25)
            sock = connect()
            if sock:
                break
    if sock is None:
        print("wnote is not running and could not be started", file=sys.stderr)
        return 2
    sock.write(json.dumps({"argv": argv}).encode("utf-8") + b"\n")
    sock.flush()
    data = b""
    while True:
        if not sock.waitForReadyRead(10000):
            break
        data += bytes(sock.readAll())
        if data.endswith(b"\n"):
            break
    try:
        reply = json.loads(data.decode("utf-8"))
    except ValueError:
        print("no reply from wnote", file=sys.stderr)
        return 2
    out = reply.get("out", "")
    if out:
        sys.stdout.write(out if out.endswith("\n") else out + "\n")
    if reply.get("error"):
        print(reply["error"], file=sys.stderr)
        return 1
    return 0


def pythonw() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def start_detached():
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([pythonw(), str(Path(__file__).resolve())], creationflags=flags, close_fds=True)


SKILL_MD = """---
name: wnote
description: Read and edit the user's wnote sticky notes on Windows (commands, snippets, checklists). Use when the user mentions their notes, sticky notes, wnote, or asks to put something in a note.
---

# wnote

The `wnote` app keeps the user's sticky notes. Talk to it with:

    python "{script}" <command>

{help}

Notes are Markdown in and out. Code blocks (```) get Copy and Run buttons.
Checklists are `- [ ] item`. Link to another note with `[title](note:ID)`.
Prefer `append` for adding, and `get` then `set` for changing one line, so the
rest of the note stays as the user wrote it.
"""


def install_claude_skill() -> int:
    d = Path.home() / ".claude" / "skills" / "wnote"
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        SKILL_MD.format(script=Path(__file__).resolve(), help=CLI_HELP), encoding="utf-8")
    print(f"installed {d / 'SKILL.md'}")
    return 0


if __name__ == "__main__" and len(sys.argv) > 1:
    sys.exit(cli_main(sys.argv[1:]))


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------
from PySide6.QtCore import (QEvent, QObject, QPoint, QProcess, QRect, Qt,
                            QTimer, QUrl)
from PySide6.QtGui import (QBrush, QColor, QDesktopServices, QFont,
                           QGuiApplication, QIcon, QImage,
                           QKeySequence, QPainter, QPixmap, QShortcut,
                           QTextBlockFormat, QTextCharFormat, QTextCursor,
                           QTextDocument, QTextFormat, QTextListFormat,
                           QTextTableFormat, QTextImageFormat, QTextFrameFormat,
                           QTextLength, QCursor)
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFileDialog,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QPlainTextEdit, QSystemTrayIcon,
                               QTextEdit, QToolButton, QVBoxLayout, QWidget,
                               QFrame)

COLORS = {
    # name: (body, title bar, text)
    "yellow": ("#fff7b8", "#f5e77e", "#1f1f1f"),
    "green": ("#d9f7d0", "#b6e8a7", "#1f1f1f"),
    "pink": ("#ffd9e6", "#f7b6cc", "#1f1f1f"),
    "purple": ("#e6dcff", "#cdbcfa", "#1f1f1f"),
    "blue": ("#d6ecff", "#acd5fa", "#1f1f1f"),
    "gray": ("#ececec", "#d4d4d4", "#1f1f1f"),
    "dark": ("#2b2d31", "#1e1f22", "#e6e6e6"),
}
CODE_BG = QColor("#272822")
CODE_FG = QColor("#f8f8f2")
CODE_PROP = QTextFormat.UserProperty + 1
HL_COLOR = QColor(255, 170, 0, 110)
MONO = "Consolas"
SNAP_COLUMNS = 4

SHORTCUTS = """<b>Notes</b><br>
Ctrl+N new note &nbsp; Ctrl+W hide &nbsp; Ctrl+T pin on top<br>
Ctrl+Shift+O see-through &nbsp; Ctrl+M collapse to title<br>
Alt+Arrows snap to columns &nbsp; Alt+Wheel switch notes<br>
Ctrl+F find in note &nbsp; Ctrl+Shift+F find in all notes<br>
<br><b>Editing</b><br>
Type <code>/</code> to insert anything<br>
Markdown: <code># </code> <code>## </code> <code>- </code> <code>1. </code> <code>[] </code> <code>```</code>+Enter <code>---</code>+Enter
<code>**bold**</code> <code>*italic*</code> <code>`code`</code> <code>~~strike~~</code><br>
Ctrl+B / Ctrl+I / Ctrl+U / Ctrl+E (inline code)<br>
Ctrl+Shift+C copy note as Markdown &nbsp; Ctrl+Shift+V paste Markdown<br>
Ctrl+Enter toggle checkbox &nbsp; Tab / Shift+Tab indent list<br>
Ctrl+Click open link, file or note<br>
<br><b>Code blocks</b><br>
Hover for Copy / Run / Run in background<br>
Double-click a line to copy that one command<br>
Ctrl+Z undoes anything, also changes made by Claude Code"""


def new_id() -> str:
    return uuid.uuid4().hex[:8]


# ---------------------------------------------------------------------------
# Password protection: AES-256-GCM, key from the password by scrypt
# ---------------------------------------------------------------------------
LOCKED_TITLE = "🔒 Locked note"


def derive_key(password: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode("utf-8"))


def encrypt_payload(key: bytes, salt: bytes, payload: dict) -> dict:
    import base64
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, json.dumps(payload).encode("utf-8"), b"wnote-v1")
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return {"v": 1, "salt": b64(salt), "nonce": b64(nonce), "ct": b64(ct)}


def decrypt_payload(key: bytes, enc: dict) -> dict:
    """Raises cryptography.exceptions.InvalidTag on a wrong password."""
    import base64
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    pt = AESGCM(key).decrypt(base64.b64decode(enc["nonce"]), base64.b64decode(enc["ct"]), b"wnote-v1")
    return json.loads(pt.decode("utf-8"))


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------
class Store:
    def __init__(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        IMAGES_DIR.mkdir(parents=True, exist_ok=True)
        self.notes: list[dict] = []
        self.settings = {"shell": "powershell", "autostart": False}
        if NOTES_FILE.exists():
            try:
                self.notes = json.loads(NOTES_FILE.read_text(encoding="utf-8"))
            except ValueError:
                shutil.copy(NOTES_FILE, NOTES_FILE.with_suffix(f".broken-{int(time.time())}.json"))
        if SETTINGS_FILE.exists():
            try:
                self.settings.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
            except ValueError:
                pass

    def save(self):
        tmp = NOTES_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.notes, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, NOTES_FILE)
        SETTINGS_FILE.write_text(json.dumps(self.settings, indent=1), encoding="utf-8")

    def get(self, nid: str) -> dict | None:
        for n in self.notes:
            if n["id"] == nid or n["id"].startswith(nid):
                return n
        return None


# ---------------------------------------------------------------------------
# Document helpers: code blocks, markdown in/out
# ---------------------------------------------------------------------------
def code_block_format() -> QTextBlockFormat:
    bf = QTextBlockFormat()
    bf.setBackground(QBrush(CODE_BG))
    bf.setNonBreakableLines(True)
    bf.setProperty(CODE_PROP, True)
    bf.setLeftMargin(4)
    bf.setRightMargin(4)
    bf.setTopMargin(0)
    bf.setBottomMargin(0)
    return bf


def code_char_format() -> QTextCharFormat:
    cf = QTextCharFormat()
    cf.setFontFamilies([MONO])
    cf.setFontFixedPitch(True)
    cf.setForeground(QBrush(CODE_FG))
    return cf


def is_code(block) -> bool:
    if not block.isValid():
        return False
    bf = block.blockFormat()
    if bf.boolProperty(CODE_PROP):
        return True
    return bf.background().style() != Qt.NoBrush and bf.background().color().name() == CODE_BG.name()


def inline_code_format() -> QTextCharFormat:
    cf = QTextCharFormat()
    cf.setFontFamilies([MONO])
    cf.setFontFixedPitch(True)
    cf.setBackground(QBrush(QColor(0, 0, 0, 28)))
    cf.setForeground(QBrush(QColor("#c7254e")))
    return cf


def heading_char_format(level: int) -> QTextCharFormat:
    cf = QTextCharFormat()
    cf.setFontWeight(QFont.Bold)
    cf.setProperty(QTextFormat.FontSizeAdjustment, {1: 2, 2: 1, 3: 0}.get(level, 0))
    return cf


def normalize_document(doc: QTextDocument):
    """Re-apply formats that HTML/markdown loading loses or mangles."""
    b = doc.begin()
    while b.isValid():
        c = QTextCursor(b)
        bf = b.blockFormat()
        if bf.hasProperty(QTextFormat.BlockCodeFence) or is_code(b):
            c.setBlockFormat(code_block_format())
            c.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
            c.setCharFormat(code_char_format())
            c.clearSelection()
            c.setBlockCharFormat(code_char_format())
        else:
            if b.textList() is None and bf.marker() != QTextBlockFormat.MarkerType.NoMarker:
                bf.setMarker(QTextBlockFormat.MarkerType.NoMarker)
                c.setBlockFormat(bf)
            lvl = bf.headingLevel()
            if lvl:
                c.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                c.mergeCharFormat(heading_char_format(lvl))
        b = b.next()


SENTINEL = "\u200b"


def markdown_to_fragment(md: str):
    """A fragment whose first block is a SENTINEL paragraph: Qt merges the first
    block of a fragment into the block it is inserted into, losing its format."""
    doc = QTextDocument()
    doc.setMarkdown(SENTINEL + "\n\n" + md, QTextDocument.MarkdownDialectGitHub)
    normalize_document(doc)
    c = QTextCursor(doc)
    c.select(QTextCursor.Document)
    return c.selection()


def insert_markdown(c: QTextCursor, md: str):
    """Insert Markdown at cursor `c` as one undo step, keeping every format."""
    if not md:
        return
    doc = c.document()
    c.beginEditBlock()
    if c.hasSelection():
        c.removeSelectedText()
    start = c.position()
    c.insertFragment(markdown_to_fragment(md))
    end = c.position()
    s = QTextCursor(doc)
    s.setPosition(start)
    s.setPosition(start + 1, QTextCursor.KeepAnchor)
    if s.selectedText() == SENTINEL:
        s.removeSelectedText()
        end -= 1
        blk = s.block()
        if not blk.text() and blk.next().isValid():
            if blk.previous().isValid():
                s.setPosition(blk.position() - 1)
                s.setPosition(blk.position(), QTextCursor.KeepAnchor)
                s.removeSelectedText()
            else:
                nxt = blk.next()
                fmt, lst = nxt.blockFormat(), nxt.textList()
                lfmt = lst.format() if lst else None
                s.setPosition(blk.position())
                s.deleteChar()
                s.setBlockFormat(fmt)
                if lfmt is not None and s.block().textList() is None:
                    s.createList(lfmt)
                    s.setBlockFormat(fmt)
            end -= 1
    c.endEditBlock()
    c.setPosition(max(0, min(end, doc.characterCount() - 1)))


def inline_markdown(block) -> str:
    out = []
    it = block.begin()
    code = is_code(block)
    while not it.atEnd():
        fr = it.fragment()
        it += 1
        if not fr.isValid():
            continue
        f = fr.charFormat()
        t = fr.text()
        if f.isImageFormat():
            out.append(f"![]({QUrl(f.toImageFormat().name()).toString()})")
            continue
        if code:
            out.append(t)
            continue
        t = t.replace("\u2028", "  \n")
        if (f.fontFixedPitch() or MONO in (f.fontFamilies() or [])) and t.strip():
            out.append(f"`{t}`")
            continue
        core = t.strip()
        if not core:
            out.append(t)
            continue
        lead = t[:len(t) - len(t.lstrip())]
        trail = t[len(t.rstrip()):]
        if f.fontStrikeOut() and block.blockFormat().marker() != QTextBlockFormat.MarkerType.Checked:
            core = f"~~{core}~~"
        if f.fontItalic():
            core = f"*{core}*"
        if f.fontWeight() >= QFont.DemiBold and not block.blockFormat().headingLevel():
            core = f"**{core}**"
        if f.isAnchor() and f.anchorHref():
            core = f"[{core}]({f.anchorHref()})"
        out.append(lead + core + trail)
    return "".join(out)


def table_markdown(table) -> list[str]:
    rows = []
    for r in range(table.rows()):
        cells = []
        for col in range(table.columns()):
            cell = table.cellAt(r, col)
            cb = cell.firstCursorPosition().block()
            parts = []
            while cb.isValid() and cb.position() <= cell.lastPosition():
                parts.append(inline_markdown(cb))
                cb = cb.next()
            text = " ".join(p for p in parts if p).replace("|", "\\|").strip()
            if r == 0:  # Qt makes header cells bold; Markdown headers are bold anyway
                text = re.sub(r"^\*\*(.*)\*\*$", r"\1", text)
            cells.append(text)
        rows.append("| " + " | ".join(cells) + " |")
        if r == 0:
            rows.append("|" + "|".join(["---"] * table.columns()) + "|")
    return rows


NUMBERED = None  # filled lazily: list styles written as "1."


def document_to_markdown(doc: QTextDocument) -> str:
    """Blocks -> Markdown. Items are (kind, group, text); consecutive items of
    the same list group are joined by one newline, everything else by a blank line."""
    global NUMBERED
    if NUMBERED is None:
        NUMBERED = {QTextListFormat.ListDecimal, QTextListFormat.ListLowerAlpha,
                    QTextListFormat.ListUpperAlpha, QTextListFormat.ListLowerRoman,
                    QTextListFormat.ListUpperRoman}
    items: list[tuple[str, object, str]] = []
    done_tables = set()
    b = doc.begin()
    while b.isValid():
        table = QTextCursor(b).currentTable()
        if table is not None:
            if table.firstPosition() not in done_tables:
                done_tables.add(table.firstPosition())
                items.append(("table", None, "\n".join(table_markdown(table))))
            b = b.next()
            continue
        if is_code(b):
            lines = []
            while is_code(b):
                lines.append(b.text())
                b = b.next()
            items.append(("code", None, "```\n" + "\n".join(lines) + "\n```"))
            continue
        bf = b.blockFormat()
        text = inline_markdown(b)
        lst = b.textList()
        if bf.hasProperty(QTextFormat.BlockTrailingHorizontalRulerWidth):
            items.append(("hr", None, "---"))
        elif bf.headingLevel():
            items.append(("heading", None, "#" * bf.headingLevel() + " " + text))
        elif lst is not None:
            fmt = lst.format()
            indent = "   " * max(0, fmt.indent() - 1)
            prefix = f"{lst.itemNumber(b) + 1}. " if fmt.style() in NUMBERED else "- "
            m = bf.marker()
            if m == QTextBlockFormat.MarkerType.Checked:
                prefix += "[x] "
            elif m == QTextBlockFormat.MarkerType.Unchecked:
                prefix += "[ ] "
            group = "nested" if fmt.indent() > 1 else lst
            items.append(("list", group, indent + prefix + text))
        elif text.strip():
            q = "> " if bf.indent() else ""
            items.append(("para", None, q + text))
        b = b.next()
    out = []
    for i, (kind, group, text) in enumerate(items):
        if i:
            pk, pg, _ = items[i - 1]
            same_list = kind == "list" and pk == "list" and (group == pg or group == "nested" or pg == "nested")
            out.append("\n" if same_list else "\n\n")
        out.append(text)
    return "".join(out).strip() + "\n"


def note_title(doc: QTextDocument) -> str:
    b = doc.begin()
    while b.isValid():
        t = b.text().strip()
        if t and t != "\ufffc":
            return t[:80]
        b = b.next()
    return "Untitled"


# ---------------------------------------------------------------------------
# Editor
# ---------------------------------------------------------------------------
URL_RE = re.compile(r"(https?://\S+|www\.\S+)$")


class CodeToolbar(QFrame):
    def __init__(self, editor: "NoteEdit"):
        super().__init__(editor.viewport())
        self.editor = editor
        self.setStyleSheet("QFrame{background:rgba(60,60,60,220);border-radius:4px}"
                           "QToolButton{color:#eee;border:none;padding:2px 6px;font-size:11px}"
                           "QToolButton:hover{background:#555;border-radius:3px}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setSpacing(0)
        for label, tip, fn in (("Copy", "Copy the code block", editor.copy_code),
                               ("Run", "Run in a terminal", editor.run_code),
                               ("Run ⧗", "Run in the background", editor.run_code_bg)):
            b = QToolButton(self)
            b.setText(label)
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            lay.addWidget(b)
        self.hide()


class NoteEdit(QTextEdit):
    def __init__(self, note: "NoteWindow"):
        super().__init__()
        self.note = note
        self.setAcceptRichText(True)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setFrameStyle(QFrame.NoFrame)
        self.setTabChangesFocus(False)
        self.document().setDocumentMargin(8)
        self.code_bar = CodeToolbar(self)
        self.code_range: tuple[int, int] | None = None
        self.highlights: list = []
        self.search_hits: list = []

    # ---- code blocks -------------------------------------------------------
    def code_run_at(self, block):
        """First and last block of the code block containing `block`."""
        first = last = block
        while is_code(first.previous()):
            first = first.previous()
        while is_code(last.next()):
            last = last.next()
        return first, last

    def code_text(self) -> str:
        if not self.code_range:
            return ""
        doc = self.document()
        first = doc.findBlockByNumber(self.code_range[0])
        lines = []
        b = first
        while b.isValid() and b.blockNumber() <= self.code_range[1]:
            lines.append(b.text())
            b = b.next()
        return "\n".join(lines)

    def copy_code(self):
        QGuiApplication.clipboard().setText(self.code_text())
        self.note.flash("Copied")

    def run_code(self):
        self.note.app.run_in_terminal(self.code_text())

    def run_code_bg(self):
        self.note.run_background(self.code_text())

    def update_code_bar(self, pos: QPoint):
        c = self.cursorForPosition(pos)
        b = c.block()
        if is_code(b):
            first, last = self.code_run_at(b)
            self.code_range = (first.blockNumber(), last.blockNumber())
            r = self.document().documentLayout().blockBoundingRect(first)
            y = int(r.top()) - self.verticalScrollBar().value()
            self.code_bar.adjustSize()
            x = self.viewport().width() - self.code_bar.width() - 6
            self.code_bar.move(x, max(0, y + 1))
            self.code_bar.show()
            self.code_bar.raise_()
        elif not self.code_bar.underMouse():
            self.code_bar.hide()

    # ---- mouse -------------------------------------------------------------
    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        pos = e.position().toPoint()
        self.update_code_bar(pos)
        href = self.anchorAt(pos)
        if href and e.modifiers() & Qt.ControlModifier:
            self.viewport().setCursor(Qt.PointingHandCursor)
        else:
            self.viewport().setCursor(Qt.IBeamCursor)
        self.setToolTip(f"Ctrl+Click to open {href}" if href else "")

    def leaveEvent(self, e):
        super().leaveEvent(e)
        if not self.code_bar.geometry().contains(self.mapFromGlobal(QCursor.pos())):
            self.code_bar.hide()

    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        if e.button() == Qt.LeftButton:
            href = self.anchorAt(pos)
            if href and e.modifiers() & Qt.ControlModifier:
                self.note.app.open_link(href)
                return
            c = self.cursorForPosition(pos)
            b = c.block()
            if b.textList() is not None and b.blockFormat().marker() != QTextBlockFormat.MarkerType.NoMarker:
                r = self.document().documentLayout().blockBoundingRect(b)
                px = pos.x() + self.horizontalScrollBar().value()
                py = pos.y() + self.verticalScrollBar().value()
                if px < r.left() and r.top() <= py <= r.bottom():
                    self.toggle_check(b)
                    return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        c = self.cursorForPosition(e.position().toPoint())
        if is_code(c.block()):
            line = c.block().text().strip()
            if line:
                QGuiApplication.clipboard().setText(line)
                self.note.flash("Copied: " + (line if len(line) < 40 else line[:37] + "…"))
            c.select(QTextCursor.LineUnderCursor)
            self.setTextCursor(c)
            return
        super().mouseDoubleClickEvent(e)

    def toggle_check(self, block):
        c = QTextCursor(block)
        bf = block.blockFormat()
        checked = bf.marker() == QTextBlockFormat.MarkerType.Checked
        bf.setMarker(QTextBlockFormat.MarkerType.Unchecked if checked else QTextBlockFormat.MarkerType.Checked)
        c.beginEditBlock()
        c.setBlockFormat(bf)
        c.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        cf = QTextCharFormat()
        cf.setFontStrikeOut(not checked)
        cf.setForeground(QBrush(QColor("#888888")) if not checked else QBrush(QColor(COLORS[self.note.data["color"]][2])))
        c.mergeCharFormat(cf)
        c.endEditBlock()

    # ---- paste / drop ------------------------------------------------------
    def canInsertFromMimeData(self, source):
        return source.hasImage() or source.hasUrls() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):
        c = self.textCursor()
        if source.hasImage():
            img = QImage(source.imageData())
            if not img.isNull():
                path = IMAGES_DIR / f"{new_id()}.png"
                img.save(str(path))
                self.insert_image(str(path))
                return
        if source.hasUrls() and all(u.isLocalFile() for u in source.urls()):
            for u in source.urls():
                p = u.toLocalFile()
                if re.search(r"\.(png|jpe?g|gif|bmp)$", p, re.I):
                    dst = IMAGES_DIR / f"{new_id()}{Path(p).suffix.lower()}"
                    shutil.copy(p, dst)
                    self.insert_image(str(dst))
                else:
                    self.insert_link(Path(p).name + ("/" if Path(p).is_dir() else ""), u.toString())
                    c.insertText(" ")
            return
        if is_code(c.block()) or (source.hasText() and not source.hasHtml()):
            c.insertText(source.text())
            return
        super().insertFromMimeData(source)

    def insert_image(self, path: str):
        img = QImage(path)
        fmt = QTextImageFormat()
        fmt.setName(QUrl.fromLocalFile(path).toString())
        maxw = max(100, self.viewport().width() - 30)
        if img.width() > maxw:
            fmt.setWidth(maxw)
            fmt.setHeight(img.height() * maxw / img.width())
        self.textCursor().insertImage(fmt)

    def loadResource(self, rtype, url):
        if rtype == QTextDocument.ImageResource and url.isLocalFile():
            img = QImage(url.toLocalFile())
            if not img.isNull():
                return img
        return super().loadResource(rtype, url)

    def insert_link(self, text: str, href: str):
        cf = QTextCharFormat()
        cf.setAnchor(True)
        cf.setAnchorHref(href)
        cf.setForeground(QBrush(QColor("#1a5fb4") if self.note.data["color"] != "dark" else QColor("#78aeed")))
        cf.setFontUnderline(True)
        c = self.textCursor()
        c.insertText(text, cf)
        self.setCurrentCharFormat(self.plain_format())

    def plain_format(self) -> QTextCharFormat:
        b = self.textCursor().block()
        if is_code(b):
            return code_char_format()
        if b.blockFormat().headingLevel():
            return heading_char_format(b.blockFormat().headingLevel())
        cf = QTextCharFormat()
        cf.setForeground(QBrush(QColor(COLORS[self.note.data["color"]][2])))
        return cf

    # ---- block formatting --------------------------------------------------
    def set_heading(self, level: int):
        c = self.textCursor()
        c.beginEditBlock()
        bf = c.blockFormat()
        bf.setHeadingLevel(level)
        c.setBlockFormat(bf)
        c2 = QTextCursor(c.block())
        c2.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        hf = heading_char_format(level) if level else QTextCharFormat()
        if not level:
            hf.setFontWeight(QFont.Normal)
            hf.setProperty(QTextFormat.FontSizeAdjustment, 0)
        c2.mergeCharFormat(hf)
        c.endEditBlock()
        self.setCurrentCharFormat(self.plain_format())

    def make_list(self, style, checklist=False):
        c = self.textCursor()
        c.beginEditBlock()
        if c.currentList() is None:
            lf = QTextListFormat()
            lf.setStyle(style)
            c.createList(lf)
        bf = c.blockFormat()
        bf.setMarker(QTextBlockFormat.MarkerType.Unchecked if checklist else QTextBlockFormat.MarkerType.NoMarker)
        c.setBlockFormat(bf)
        c.endEditBlock()

    def remove_list(self, block):
        lst = block.textList()
        c = QTextCursor(block)
        c.beginEditBlock()
        if lst is not None:
            lst.remove(block)
        bf = block.blockFormat()
        bf.setIndent(0)
        bf.setMarker(QTextBlockFormat.MarkerType.NoMarker)
        c.setBlockFormat(bf)
        c.endEditBlock()

    def make_code_block(self, text=""):
        c = self.textCursor()
        c.beginEditBlock()
        if c.block().text().strip():
            c.movePosition(QTextCursor.EndOfBlock)
            c.insertBlock(code_block_format(), code_char_format())
        else:
            if c.currentList():
                c.currentList().remove(c.block())
            c.setBlockFormat(code_block_format())
            c.setBlockCharFormat(code_char_format())
            c.setCharFormat(code_char_format())
        for i, line in enumerate(text.split("\n")):
            if i:
                c.insertBlock(code_block_format(), code_char_format())
            c.insertText(line, code_char_format())
        c.endEditBlock()
        self.setTextCursor(c)
        self.setCurrentCharFormat(code_char_format())

    def leave_code_block(self, c: QTextCursor):
        bf = QTextBlockFormat()
        c.setBlockFormat(bf)
        cf = self.plain_format_for_block()
        c.setBlockCharFormat(cf)
        self.setTextCursor(c)
        self.setCurrentCharFormat(cf)

    def plain_format_for_block(self):
        cf = QTextCharFormat()
        cf.setFontFamilies([QApplication.font().family()])
        cf.setFontFixedPitch(False)
        cf.setForeground(QBrush(QColor(COLORS[self.note.data["color"]][2])))
        return cf

    def insert_hr(self):
        c = self.textCursor()
        c.beginEditBlock()
        bf = QTextBlockFormat()
        bf.setProperty(QTextFormat.BlockTrailingHorizontalRulerWidth, QTextLength(QTextLength.PercentageLength, 100))
        c.setBlockFormat(bf)
        c.insertBlock(QTextBlockFormat())
        c.endEditBlock()
        self.setTextCursor(c)

    def insert_table(self, rows=3, cols=3):
        tf = QTextTableFormat()
        tf.setBorder(1)
        tf.setCellPadding(3)
        tf.setCellSpacing(0)
        tf.setBorderStyle(QTextFrameFormat.BorderStyle_Solid)
        tf.setBorderCollapse(True)
        tf.setWidth(QTextLength(QTextLength.PercentageLength, 100))
        c = self.textCursor()
        c.insertTable(rows, cols, tf)  # leaves c in the first cell
        self.setTextCursor(c)

    def toggle_inline(self, prop):
        c = self.textCursor()
        cf = QTextCharFormat()
        cur = c.charFormat() if c.hasSelection() else self.currentCharFormat()
        if prop == "code":
            if cur.fontFixedPitch():
                cf = self.plain_format_for_block()
                cf.setBackground(QBrush(Qt.NoBrush))
            else:
                cf = inline_code_format()
        elif prop == "strike":
            cf.setFontStrikeOut(not cur.fontStrikeOut())
        if c.hasSelection():
            c.mergeCharFormat(cf)
        else:
            self.mergeCurrentCharFormat(cf)

    # ---- markdown autoformat ----------------------------------------------
    def try_block_shortcut(self) -> bool:
        """Called when space is typed. Converts '# ', '- ', '1. ', '[] ' ..."""
        c = self.textCursor()
        b = c.block()
        before = b.text()[:c.positionInBlock()]
        if is_code(b) or c.currentTable():
            return False
        actions = {
            "#": lambda: self.set_heading(1), "##": lambda: self.set_heading(2),
            "###": lambda: self.set_heading(3),
            "-": lambda: self.make_list(QTextListFormat.ListDisc),
            "*": lambda: self.make_list(QTextListFormat.ListDisc),
            "1.": lambda: self.make_list(QTextListFormat.ListDecimal),
            "[]": lambda: self.make_list(QTextListFormat.ListDisc, True),
            "[ ]": lambda: self.make_list(QTextListFormat.ListDisc, True),
            "-[]": lambda: self.make_list(QTextListFormat.ListDisc, True),
            "- []": lambda: self.make_list(QTextListFormat.ListDisc, True),
            "- [ ]": lambda: self.make_list(QTextListFormat.ListDisc, True),
            ">": lambda: self.quote(),
        }
        key = before
        if b.textList() is not None and key in ("-", "*") and before == b.text():
            c.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
            c.removeSelectedText()
            return True
        if b.textList() is not None and key not in ("[]", "[ ]"):
            return False
        if key in actions:
            c.beginEditBlock()
            c.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
            c.removeSelectedText()
            c.endEditBlock()
            self.setTextCursor(c)
            actions[key]()
            return True
        return False

    def quote(self):
        c = self.textCursor()
        bf = c.blockFormat()
        bf.setIndent(1)
        c.setBlockFormat(bf)
        cf = QTextCharFormat()
        cf.setFontItalic(True)
        self.mergeCurrentCharFormat(cf)

    def try_inline_shortcut(self) -> bool:
        """Called after a closing *, `, ~ has been inserted."""
        c = self.textCursor()
        b = c.block()
        if is_code(b):
            return False
        before = b.text()[:c.positionInBlock()]
        pats = [
            (r"\*\*([^*]+)\*\*$", "bold"), (r"__([^_]+)__$", "bold"),
            (r"(?<![*\w])\*([^*\s][^*]*)\*$", "italic"), (r"(?<![_\w])_([^_\s][^_]*)_$", "italic"),
            (r"`([^`]+)`$", "code"), (r"~~([^~]+)~~$", "strike"),
        ]
        for pat, kind in pats:
            m = re.search(pat, before)
            if not m:
                continue
            inner = m.group(1)
            base = self.currentCharFormat()
            cf = QTextCharFormat(base)
            if kind == "bold":
                cf.setFontWeight(QFont.Bold)
            elif kind == "italic":
                cf.setFontItalic(True)
            elif kind == "strike":
                cf.setFontStrikeOut(True)
            else:
                cf = inline_code_format()
            c.beginEditBlock()
            c.setPosition(b.position() + m.start(), QTextCursor.MoveAnchor)
            c.setPosition(b.position() + m.end(), QTextCursor.KeepAnchor)
            c.insertText(inner, cf)
            c.endEditBlock()
            self.setTextCursor(c)
            plain = self.plain_format() if kind == "code" else QTextCharFormat(base)
            if kind == "code":
                plain.setBackground(QBrush(Qt.NoBrush))
                plain.setFontFixedPitch(False)
                plain.setFontFamilies([QApplication.font().family()])
            self.setCurrentCharFormat(plain)
            return True
        return False

    def try_autolink(self):
        c = self.textCursor()
        b = c.block()
        if is_code(b):
            return
        before = b.text()[:c.positionInBlock()]
        m = URL_RE.search(before)
        if not m or self.currentCharFormat().isAnchor():
            return
        url = m.group(1)
        href = url if url.startswith("http") else "https://" + url
        c.setPosition(b.position() + m.start(), QTextCursor.MoveAnchor)
        c.setPosition(b.position() + m.end(), QTextCursor.KeepAnchor)
        self.setTextCursor(c)
        self.insert_link(url, href)

    # ---- keys --------------------------------------------------------------
    def keyPressEvent(self, e):
        key, mods = e.key(), e.modifiers()
        c = self.textCursor()
        b = c.block()
        ctrl = bool(mods & Qt.ControlModifier)
        shift = bool(mods & Qt.ShiftModifier)

        if ctrl and key == Qt.Key_B:
            cf = QTextCharFormat()
            cf.setFontWeight(QFont.Normal if self.fontWeight() >= QFont.DemiBold else QFont.Bold)
            self.mergeCurrentCharFormat(cf)
            return
        if ctrl and key == Qt.Key_I:
            self.setFontItalic(not self.fontItalic())
            return
        if ctrl and key == Qt.Key_U:
            self.setFontUnderline(not self.fontUnderline())
            return
        if ctrl and key == Qt.Key_E:
            self.toggle_inline("code")
            return
        if ctrl and shift and key == Qt.Key_X:
            self.toggle_inline("strike")
            return
        if ctrl and shift and key == Qt.Key_V:
            self.paste_markdown(QGuiApplication.clipboard().text())
            return
        if ctrl and key in (Qt.Key_Return, Qt.Key_Enter):
            if b.textList() is not None and b.blockFormat().marker() != QTextBlockFormat.MarkerType.NoMarker:
                self.toggle_check(b)
            elif b.textList() is not None:
                self.make_list(b.textList().format().style(), True)
            return

        if key in (Qt.Key_Return, Qt.Key_Enter) and not ctrl:
            if is_code(b):
                # Enter on an empty last line of a code block leaves the block
                if not b.text().strip() and not is_code(b.next()) and not shift:
                    self.leave_code_block(c)
                    return
                c.insertBlock(code_block_format(), code_char_format())
                indent = re.match(r"\s*", b.text()).group(0)
                c.insertText(indent)
                self.setTextCursor(c)
                return
            text = b.text()
            if text.strip() == "```" or re.fullmatch(r"```\w*", text.strip()):
                c.movePosition(QTextCursor.StartOfBlock)
                c.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                c.removeSelectedText()
                self.setTextCursor(c)
                self.make_code_block()
                return
            if text.strip() in ("---", "***", "___"):
                c.movePosition(QTextCursor.StartOfBlock)
                c.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                c.removeSelectedText()
                self.setTextCursor(c)
                self.insert_hr()
                return
            if b.textList() is not None and not text.strip():
                self.remove_list(b)
                return
            if b.blockFormat().headingLevel() and c.atBlockEnd():
                c.insertBlock(QTextBlockFormat(), self.plain_format_for_block())
                self.setTextCursor(c)
                self.setCurrentCharFormat(self.plain_format_for_block())
                return
            self.try_autolink()
            if b.textList() is not None and b.blockFormat().marker() != QTextBlockFormat.MarkerType.NoMarker:
                super().keyPressEvent(e)
                c = self.textCursor()
                bf = c.blockFormat()
                bf.setMarker(QTextBlockFormat.MarkerType.Unchecked)
                c.setBlockFormat(bf)
                cf = QTextCharFormat()
                cf.setFontStrikeOut(False)
                cf.setForeground(QBrush(QColor(COLORS[self.note.data["color"]][2])))
                self.mergeCurrentCharFormat(cf)
                return
            super().keyPressEvent(e)
            return

        if key == Qt.Key_Tab or key == Qt.Key_Backtab:
            if is_code(b):
                if key == Qt.Key_Tab:
                    c.insertText("    ")
                else:
                    t = b.text()
                    n = len(t) - len(t.lstrip(" "))
                    c.movePosition(QTextCursor.StartOfBlock)
                    c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, min(4, n))
                    c.removeSelectedText()
                return
            table = c.currentTable()
            if table:
                # Tab: next cell, adding a row after the last; Shift+Tab: previous cell
                cell = table.cellAt(c)
                cols = table.columns()
                index = cell.row() * cols + cell.column() + (1 if key == Qt.Key_Tab else -1)
                if index < 0:
                    return
                if index >= table.rows() * cols:
                    table.appendRows(1)
                target = table.cellAt(index // cols, index % cols)
                if target.isValid():
                    tc = target.firstCursorPosition()
                    tc.setPosition(target.lastCursorPosition().position(), QTextCursor.KeepAnchor)
                    self.setTextCursor(tc)  # select the cell's text, so typing replaces it
                return
            lst = b.textList()
            if lst is not None:
                fmt = QTextListFormat(lst.format())
                indent = fmt.indent() + (1 if key == Qt.Key_Tab else -1)
                if indent < 1:
                    self.remove_list(b)
                    return
                fmt.setIndent(indent)
                styles = [QTextListFormat.ListDisc, QTextListFormat.ListCircle, QTextListFormat.ListSquare]
                if fmt.style() in styles:
                    fmt.setStyle(styles[(indent - 1) % 3])
                marker = b.blockFormat().marker()
                c.beginEditBlock()
                lst.remove(b)
                c.createList(fmt)
                bf = c.blockFormat()
                bf.setMarker(marker)
                c.setBlockFormat(bf)
                c.endEditBlock()
                return
            if key == Qt.Key_Tab:
                c.insertText("    ")
            return

        if key == Qt.Key_Backspace and c.atBlockStart() and not c.hasSelection():
            if b.textList() is not None:
                self.remove_list(b)
                return
            if b.blockFormat().headingLevel():
                self.set_heading(0)
                return
            if is_code(b) and not is_code(b.previous()):
                self.leave_code_block(c)
                return
            if b.blockFormat().indent():
                bf = b.blockFormat()
                bf.setIndent(0)
                c.setBlockFormat(bf)
                return

        if key == Qt.Key_Space and not ctrl:
            if self.try_block_shortcut():
                return
            self.try_autolink()
            super().keyPressEvent(e)
            return

        super().keyPressEvent(e)

        t = e.text()
        if t in ("*", "`", "~", "_"):
            self.try_inline_shortcut()
        elif t == "/":
            c = self.textCursor()
            before = c.block().text()[:c.positionInBlock() - 1]
            if not is_code(c.block()) and (before == "" or before.endswith(" ")):
                QTimer.singleShot(0, self.slash_menu)

    # ---- slash menu --------------------------------------------------------
    def slash_menu(self):
        m = QMenu(self)
        items = [
            ("Heading 1", lambda: self.set_heading(1)),
            ("Heading 2", lambda: self.set_heading(2)),
            ("Heading 3", lambda: self.set_heading(3)),
            None,
            ("• Bullet list", lambda: self.make_list(QTextListFormat.ListDisc)),
            ("1. Numbered steps", lambda: self.make_list(QTextListFormat.ListDecimal)),
            ("☐ Checklist", lambda: self.make_list(QTextListFormat.ListDisc, True)),
            ("❝ Quote", self.quote),
            None,
            ("</> Code block", self.make_code_block),
            ("▦ Table", self.slash_table),
            ("― Divider", self.insert_hr),
            None,
            ("🔗 Link…", self.slash_link),
            ("📄 Link to file…", self.slash_file),
            ("📁 Link to folder…", self.slash_folder),
            ("🗒 Link to note…", self.slash_note),
            ("🖼 Image…", self.slash_image),
            ("📅 Date and time", lambda: self.textCursor().insertText(time.strftime("%Y-%m-%d %H:%M"))),
            ("😀 Emoji…", self.slash_emoji),
        ]
        for it in items:
            if it is None:
                m.addSeparator()
                continue
            label, fn = it
            a = m.addAction(label)
            a.triggered.connect(lambda _=False, f=fn: self._slash_do(f))
        pos = self.viewport().mapToGlobal(self.cursorRect().bottomLeft())
        m.exec(pos)

    def _slash_do(self, fn):
        c = self.textCursor()
        if c.positionInBlock() > 0 and c.block().text()[c.positionInBlock() - 1] == "/":
            c.deletePreviousChar()
            self.setTextCursor(c)
        fn()

    def slash_table(self):
        spec, ok = QInputDialog.getText(self, "Table", "Rows x columns:", text="3x3")
        if ok:
            m = re.match(r"\s*(\d+)\s*[x×*, ]\s*(\d+)", spec)
            r, cl = (int(m.group(1)), int(m.group(2))) if m else (3, 3)
            self.insert_table(max(1, r), max(1, cl))

    def slash_link(self):
        url, ok = QInputDialog.getText(self, "Link", "URL:")
        if ok and url:
            text, ok = QInputDialog.getText(self, "Link", "Text:", text=url)
            self.insert_link(text or url, url)

    def slash_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Link to file")
        if p:
            self.insert_link(Path(p).name, QUrl.fromLocalFile(p).toString())

    def slash_folder(self):
        p = QFileDialog.getExistingDirectory(self, "Link to folder")
        if p:
            self.insert_link(Path(p).name + "/", QUrl.fromLocalFile(p).toString())

    def slash_image(self):
        p, _ = QFileDialog.getOpenFileName(self, "Image", "", "Images (*.png *.jpg *.jpeg *.gif *.bmp)")
        if p:
            dst = IMAGES_DIR / f"{new_id()}{Path(p).suffix.lower()}"
            shutil.copy(p, dst)
            self.insert_image(str(dst))

    def slash_note(self):
        app = self.note.app
        others = [n for n in app.store.notes if n["id"] != self.note.data["id"]]
        if not others:
            return
        labels = [f"{n.get('title') or 'Untitled'}  [{n['id']}]" for n in others]
        choice, ok = QInputDialog.getItem(self, "Link to note", "Note:", labels, 0, False)
        if ok:
            n = others[labels.index(choice)]
            self.insert_link(n.get("title") or "Untitled", f"note:{n['id']}")

    def slash_emoji(self):
        m = QMenu(self)
        for em in "✅❌⚠️💡🔥🚀🐛📌📎🔒🔑⭐❓❗👉✔️⏳🧪🛠️📝📦🗑️👍👎🙂😅🎉".replace("\ufe0f", "\ufe0f ").split():
            a = m.addAction(em)
            a.triggered.connect(lambda _=False, x=em: self.textCursor().insertText(x))
        m.exec(QCursor.pos())

    # ---- markdown ----------------------------------------------------------
    def paste_markdown(self, md: str):
        if not md:
            return
        c = self.textCursor()
        insert_markdown(c, md)
        self.setTextCursor(c)

    def contextMenuEvent(self, e):
        m = self.createStandardContextMenu(e.pos())
        m.addSeparator()
        m.addAction("Paste as Markdown\tCtrl+Shift+V",
                    lambda: self.paste_markdown(QGuiApplication.clipboard().text()))
        m.addAction("Copy note as Markdown\tCtrl+Shift+C", self.note.copy_markdown)
        b = self.cursorForPosition(e.pos()).block()
        if is_code(b):
            first, last = self.code_run_at(b)
            self.code_range = (first.blockNumber(), last.blockNumber())
            m.addSeparator()
            m.addAction("Copy code block", self.copy_code)
            m.addAction("Run in terminal", self.run_code)
            m.addAction("Run in background", self.run_code_bg)
        href = self.anchorAt(e.pos())
        if href:
            m.addSeparator()
            m.addAction("Open link", lambda: self.note.app.open_link(href))
            m.addAction("Copy link", lambda: QGuiApplication.clipboard().setText(href))
        m.exec(e.globalPos())

    # ---- highlights --------------------------------------------------------
    def refresh_extra(self):
        self.setExtraSelections(self.highlights + self.search_hits)

    def highlight_block(self, block):
        sel = QTextEdit.ExtraSelection()
        sel.cursor = QTextCursor(block)
        sel.format.setBackground(QBrush(HL_COLOR))
        sel.format.setProperty(QTextFormat.FullWidthSelection, True)
        self.highlights = [sel]
        self.refresh_extra()
        self.setTextCursor(QTextCursor(block))
        self.ensureCursorVisible()


# ---------------------------------------------------------------------------
# Note window
# ---------------------------------------------------------------------------
class TitleBar(QWidget):
    def __init__(self, note: "NoteWindow"):
        super().__init__(note)
        self.note = note
        self.setFixedHeight(28)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 2, 0)
        lay.setSpacing(0)
        self.pin_mark = QLabel("📌")
        self.pin_mark.setToolTip("Pinned on top")
        lay.addWidget(self.pin_mark)
        self.label = QLabel()
        self.label.setStyleSheet("font-weight:600")
        lay.addWidget(self.label, 1)
        self.flash_label = QLabel()
        lay.addWidget(self.flash_label)

        def btn(text, tip, fn):
            b = QToolButton(self)
            b.setText(text)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.setFixedSize(24, 24)
            b.clicked.connect(fn)
            lay.addWidget(b)
            return b

        btn("+", "New note (Ctrl+N)", lambda: note.app.new_note(near=note))
        self.collapse_btn = btn("▴", "Collapse to title (Ctrl+M)", note.toggle_collapsed)
        btn("⋯", "Menu", note.show_menu)
        btn("✕", "Hide (Ctrl+W) - find it again in the tray", note.hide_note)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.note.windowHandle().startSystemMove()
        elif e.button() == Qt.RightButton:
            self.note.show_menu()

    def mouseDoubleClickEvent(self, e):
        self.note.toggle_collapsed()


class FindBar(QWidget):
    def __init__(self, note: "NoteWindow"):
        super().__init__(note)
        self.note = note
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Find in note (Enter = next)")
        self.regex = QCheckBox(".*")
        self.regex.setToolTip("Regular expression")
        self.count = QLabel()
        close = QToolButton()
        close.setText("✕")
        close.setAutoRaise(True)
        close.clicked.connect(self.close_bar)
        for w in (self.edit, self.regex, self.count, close):
            lay.addWidget(w)
        self.edit.textChanged.connect(self.mark)
        self.regex.toggled.connect(self.mark)
        self.edit.returnPressed.connect(self.next)
        self.hide()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close_bar()
        else:
            super().keyPressEvent(e)

    def close_bar(self):
        self.hide()
        self.note.editor.search_hits = []
        self.note.editor.refresh_extra()
        self.note.editor.setFocus()

    def pattern(self):
        t = self.edit.text()
        if not t:
            return None
        try:
            return re.compile(t if self.regex.isChecked() else re.escape(t), re.I)
        except re.error:
            return None

    def mark(self):
        ed = self.note.editor
        ed.search_hits = []
        pat = self.pattern()
        n = 0
        if pat:
            b = ed.document().begin()
            while b.isValid():
                for m in pat.finditer(b.text()):
                    if m.end() == m.start():
                        continue
                    sel = QTextEdit.ExtraSelection()
                    c = QTextCursor(b)
                    c.setPosition(b.position() + m.start())
                    c.setPosition(b.position() + m.end(), QTextCursor.KeepAnchor)
                    sel.cursor = c
                    sel.format.setBackground(QBrush(QColor(255, 200, 0, 140)))
                    ed.search_hits.append(sel)
                    n += 1
                b = b.next()
        self.count.setText(f"{n}" if self.edit.text() else "")
        ed.refresh_extra()

    def next(self):
        ed = self.note.editor
        hits = ed.search_hits
        if not hits:
            return
        pos = ed.textCursor().selectionEnd()
        nxt = next((h for h in hits if h.cursor.selectionStart() >= pos), hits[0])
        ed.setTextCursor(nxt.cursor)

    def open(self):
        self.show()
        sel = self.note.editor.textCursor().selectedText()
        if sel:
            self.edit.setText(sel)
        self.edit.setFocus()
        self.edit.selectAll()
        self.mark()


class LockPanel(QWidget):
    """Shown instead of the editor while a protected note is locked."""

    def __init__(self, note: "NoteWindow"):
        super().__init__(note)
        self.note = note
        lay = QVBoxLayout(self)
        lay.addStretch(1)
        icon = QLabel("🔒")
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet("font-size:28pt")
        lay.addWidget(icon)
        text = QLabel("This note is locked")
        text.setAlignment(Qt.AlignCenter)
        lay.addWidget(text)
        row = QHBoxLayout()
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText("Password")
        self.pw.returnPressed.connect(self.try_unlock)
        btn = QToolButton()
        btn.setText("Unlock")
        btn.clicked.connect(self.try_unlock)
        row.addStretch(1)
        row.addWidget(self.pw, 3)
        row.addWidget(btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.error = QLabel()
        self.error.setAlignment(Qt.AlignCenter)
        self.error.setStyleSheet("color:#c0392b")
        lay.addWidget(self.error)
        lay.addStretch(2)

    def try_unlock(self):
        if self.note.unlock(self.pw.text()):
            self.reset()
        else:
            self.error.setText("Wrong password")
            self.pw.selectAll()
            self.pw.setFocus()

    def reset(self):
        self.pw.clear()
        self.error.clear()

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.pw.setFocus)


class OutputPanel(QWidget):
    def __init__(self, note: "NoteWindow"):
        super().__init__(note)
        self.note = note
        self.proc: QProcess | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 4)
        lay.setSpacing(2)
        top = QHBoxLayout()
        self.status = QLabel()
        self.stop_btn = QToolButton()
        self.stop_btn.setText("■ Stop")
        self.stop_btn.clicked.connect(self.stop)
        close = QToolButton()
        close.setText("✕")
        close.setAutoRaise(True)
        close.clicked.connect(self.close_panel)
        top.addWidget(self.status, 1)
        top.addWidget(self.stop_btn)
        top.addWidget(close)
        lay.addLayout(top)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMaximumHeight(160)
        self.out.setStyleSheet(f"background:{CODE_BG.name()};color:{CODE_FG.name()};font-family:{MONO};font-size:9pt")
        lay.addWidget(self.out)
        self.hide()

    def run(self, code: str, shell: str):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.stop()
        self.out.clear()
        self.show()
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.read)
        self.proc.finished.connect(self.finished)
        prog, args = background_command(code, shell)
        self.status.setText("⏳ running…")
        self.stop_btn.setEnabled(True)
        self.proc.start(prog, args)

    def read(self):
        data = bytes(self.proc.readAllStandardOutput())
        for enc in ("utf-8", "cp850", "cp1252"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = data.decode("utf-8", "replace")
        self.out.moveCursor(QTextCursor.End)
        self.out.insertPlainText(text.replace("\r\n", "\n"))
        self.out.moveCursor(QTextCursor.End)

    def finished(self, code, _status):
        self.status.setText(f"✔ exit {code}" if code == 0 else f"✖ exit {code}")
        self.stop_btn.setEnabled(False)

    def stop(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.processId())],
                           capture_output=True, creationflags=0x08000000)
            self.proc.waitForFinished(2000)
            self.status.setText("■ stopped")

    def close_panel(self):
        self.stop()
        self.hide()


def write_script(code: str, shell: str) -> str:
    suffix = {"powershell": ".ps1", "pwsh": ".ps1", "cmd": ".cmd", "bash": ".sh"}.get(shell, ".ps1")
    fd, path = tempfile.mkstemp(prefix="wnote-", suffix=suffix)
    with os.fdopen(fd, "w", encoding="utf-8-sig" if suffix == ".ps1" else "utf-8", newline="\n" if suffix == ".sh" else "\r\n") as f:
        if suffix == ".cmd":
            f.write("@echo off\r\n")
        f.write(code + "\n")
    return path


def git_bash() -> str:
    for p in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files (x86)\Git\bin\bash.exe"):
        if Path(p).exists():
            return p
    return shutil.which("bash") or "bash"


def background_command(code: str, shell: str):
    path = write_script(code, shell)
    if shell == "cmd":
        return "cmd.exe", ["/c", path]
    if shell == "bash":
        return git_bash(), ["--login", path]
    exe = "pwsh.exe" if shell == "pwsh" and shutil.which("pwsh") else "powershell.exe"
    return exe, ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path]


def terminal_command(code: str, shell: str) -> list[str]:
    path = write_script(code, shell)
    if shell == "cmd":
        inner = ["cmd.exe", "/k", path]
    elif shell == "bash":
        inner = [git_bash(), "--login", "-c", f"source '{Path(path).as_posix()}'; exec bash -i"]
    else:
        exe = "pwsh.exe" if shell == "pwsh" and shutil.which("pwsh") else "powershell.exe"
        inner = [exe, "-NoExit", "-ExecutionPolicy", "Bypass", "-File", path]
    wt = shutil.which("wt")
    return [wt, "new-tab"] + inner if wt else inner


class NoteWindow(QWidget):
    def __init__(self, app: "WNoteApp", data: dict):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool)
        self.app = app
        self.data = data
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setMouseTracking(True)
        self.setMinimumSize(180, 28)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(5, 5, 5, 5)
        outer.setSpacing(0)
        self.frame = QFrame(self)
        self.frame.setObjectName("frame")
        outer.addWidget(self.frame)
        lay = QVBoxLayout(self.frame)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.title = TitleBar(self)
        self.editor = NoteEdit(self)
        self.find = FindBar(self)
        self.output = OutputPanel(self)
        lay.addWidget(self.title)
        self.key: bytes | None = None   # set while a protected note is unlocked
        self.salt: bytes | None = None
        self.lock_panel = LockPanel(self)
        lay.addWidget(self.find)
        lay.addWidget(self.editor, 1)
        lay.addWidget(self.lock_panel, 1)
        lay.addWidget(self.output)

        if data.get("enc"):
            # Protected: starts locked, the content stays encrypted until unlocked
            self.editor.setVisible(False)
            self.editor.setReadOnly(True)
        else:
            self.lock_panel.hide()
            if data.get("html"):
                self.editor.setHtml(data["html"])
                normalize_document(self.editor.document())
            elif data.get("markdown"):
                self.editor.paste_markdown(data["markdown"])
        self.editor.document().clearUndoRedoStacks()
        self.editor.document().setModified(False)
        self.editor.textChanged.connect(self.changed)

        self.setGeometry(data.get("x", 200), data.get("y", 200), data.get("w", 320), data.get("h", 300))
        # Saved on a monitor that is gone: bring the note back onto a screen
        title_strip = QRect(self.x(), self.y(), self.width(), 30)
        if not any(s.availableGeometry().intersects(title_strip) for s in QGuiApplication.screens()):
            a = QGuiApplication.primaryScreen().availableGeometry()
            self.move(a.right() - self.width() - 40, a.top() + 40)
        self.expanded_h = data.get("h", 300)
        self.apply_style()
        self.apply_pin()
        self.apply_opacity()
        if data.get("collapsed"):
            self.set_collapsed(True)
        self.title.label.setText(LOCKED_TITLE if data.get("enc") else data.get("title") or "Untitled")
        self.flash_timer = QTimer(self, singleShot=True, interval=1500)
        self.flash_timer.timeout.connect(lambda: self.title.flash_label.setText(""))
        self.install_shortcuts()

    # ---- look --------------------------------------------------------------
    def apply_style(self):
        body, bar, fg = COLORS.get(self.data.get("color", "yellow"), COLORS["yellow"])
        self.frame.setStyleSheet(
            f"#frame{{background:{body};border:1px solid rgba(0,0,0,60);border-radius:6px}}"
            f"QTextEdit{{background:{body};color:{fg};selection-background-color:#3a7bd5;selection-color:white;font-size:10pt}}"
            f"QLabel{{color:{fg}}} QToolButton{{color:{fg};font-size:12pt}}"
            f"QLineEdit{{background:white;color:black;border:1px solid #999;border-radius:3px;padding:1px 3px}}"
            f"QCheckBox{{color:{fg}}}")
        self.title.setStyleSheet(f"background:{bar};border-top-left-radius:6px;border-top-right-radius:6px")
        self.title.setAutoFillBackground(True)
        self.editor.document().setDefaultStyleSheet(f"a{{color:{'#78aeed' if fg != '#1f1f1f' else '#1a5fb4'}}}")

    def apply_pin(self):
        pinned = self.data.get("pinned", False)
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, pinned)
        self.title.pin_mark.setVisible(pinned)
        if was_visible:
            self.show()

    def apply_opacity(self):
        self.setWindowOpacity(0.72 if self.data.get("seethrough") else 1.0)

    def flash(self, msg):
        self.title.flash_label.setText(msg + "  ")
        self.flash_timer.start()

    # ---- edges: resize -----------------------------------------------------
    def edges_at(self, p: QPoint):
        m = 7
        r = self.rect()
        e = Qt.Edges()
        if p.x() < m:
            e |= Qt.LeftEdge
        if p.x() > r.width() - m:
            e |= Qt.RightEdge
        if p.y() < m:
            e |= Qt.TopEdge
        if p.y() > r.height() - m:
            e |= Qt.BottomEdge
        return e

    def mouseMoveEvent(self, ev):
        e = self.edges_at(ev.position().toPoint())
        shapes = {
            Qt.LeftEdge | Qt.TopEdge: Qt.SizeFDiagCursor, Qt.RightEdge | Qt.BottomEdge: Qt.SizeFDiagCursor,
            Qt.RightEdge | Qt.TopEdge: Qt.SizeBDiagCursor, Qt.LeftEdge | Qt.BottomEdge: Qt.SizeBDiagCursor,
            Qt.LeftEdge: Qt.SizeHorCursor, Qt.RightEdge: Qt.SizeHorCursor,
            Qt.TopEdge: Qt.SizeVerCursor, Qt.BottomEdge: Qt.SizeVerCursor,
        }
        self.setCursor(shapes.get(e, Qt.ArrowCursor))

    def mousePressEvent(self, ev):
        e = self.edges_at(ev.position().toPoint())
        if ev.button() == Qt.LeftButton and e:
            self.windowHandle().startSystemResize(e)

    def moveEvent(self, e):
        super().moveEvent(e)
        self.geometry_changed()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.geometry_changed()

    def geometry_changed(self):
        g = self.geometry()
        self.data.update(x=g.x(), y=g.y(), w=g.width())
        if not self.data.get("collapsed"):
            self.data["h"] = g.height()
        self.app.schedule_save()

    # ---- content -----------------------------------------------------------
    @property
    def protected(self) -> bool:
        return bool(self.data.get("enc")) or self.key is not None

    @property
    def locked(self) -> bool:
        return self.protected and self.key is None

    def changed(self):
        if self.locked:
            return
        self.data["dirty"] = True
        t = note_title(self.editor.document())
        if self.protected:
            # The real title is kept inside the encrypted payload only
            self.title.label.setText("🔒 " + t)
        elif t != self.data.get("title"):
            self.data["title"] = t
            self.title.label.setText(t)
        if self.editor.highlights:
            self.editor.highlights = []
            self.editor.refresh_extra()
        self.app.schedule_save()

    def sync_to_data(self):
        if self.locked:
            return  # nothing in the editor; data["enc"] stays as saved
        if self.data.pop("dirty", False):
            html = self.editor.toHtml()
            if self.key is not None:
                self.data["enc"] = encrypt_payload(
                    self.key, self.salt, {"html": html, "title": note_title(self.editor.document())})
                self.data["title"] = LOCKED_TITLE
                self.data.pop("html", None)
            else:
                self.data.pop("enc", None)
                self.data["html"] = html
            self.data["modified"] = time.time()
            self.data.pop("markdown", None)

    # ---- password protection ----------------------------------------------
    def ask_new_password(self) -> str | None:
        while True:
            pw, ok = QInputDialog.getText(self, "Lock with password", "New password:", QLineEdit.Password)
            if not ok:
                return None
            if len(pw) < 4:
                QMessageBox.warning(self, "wnote", "Use at least 4 characters.")
                continue
            pw2, ok = QInputDialog.getText(self, "Lock with password", "Repeat the password:", QLineEdit.Password)
            if not ok:
                return None
            if pw == pw2:
                return pw
            QMessageBox.warning(self, "wnote", "The passwords differ. Try again.")

    def set_password(self):
        pw = self.ask_new_password()
        if pw is None:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.salt = os.urandom(16)
            self.key = derive_key(pw, self.salt)
        finally:
            QApplication.restoreOverrideCursor()
        self.data["dirty"] = True
        self.app.save()
        self.title.label.setText("🔒 " + note_title(self.editor.document()))
        self.app.refresh_tray()
        QMessageBox.information(
            self, "wnote", "The note is encrypted. It locks when you hide it, press Ctrl+L, "
            "or restart wnote.\n\nThere is no way to recover a forgotten password.")

    def remove_password(self):
        if self.locked:
            return
        pw, ok = QInputDialog.getText(self, "Remove password", "Current password:", QLineEdit.Password)
        if not ok:
            return
        if derive_key(pw, self.salt) != self.key:
            QMessageBox.warning(self, "wnote", "Wrong password.")
            return
        self.key = self.salt = None
        self.data["dirty"] = True
        self.data["title"] = note_title(self.editor.document())
        self.title.label.setText(self.data["title"])
        self.app.save()
        self.app.refresh_tray()
        self.flash("Password removed")

    def unlock(self, pw: str) -> bool:
        from cryptography.exceptions import InvalidTag
        import base64
        enc = self.data["enc"]
        salt = base64.b64decode(enc["salt"])
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            key = derive_key(pw, salt)
            payload = decrypt_payload(key, enc)
        except (InvalidTag, ValueError, KeyError):
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self.key, self.salt = key, salt
        doc = self.editor.document()
        self.editor.blockSignals(True)
        self.editor.setHtml(payload.get("html", ""))
        normalize_document(doc)
        self.editor.blockSignals(False)
        doc.clearUndoRedoStacks()
        self.editor.setReadOnly(False)
        self.lock_panel.hide()
        if not self.data.get("collapsed"):
            self.editor.show()
        self.editor.setFocus()
        self.title.label.setText("🔒 " + (payload.get("title") or "Untitled"))
        return True

    def lock_now(self):
        if not self.protected or self.locked:
            return
        self.data["dirty"] = True
        self.sync_to_data()
        self.app.save()
        self.key = None
        self.salt = None
        self.editor.blockSignals(True)
        self.editor.clear()
        self.editor.blockSignals(False)
        self.editor.document().clearUndoRedoStacks()  # nothing to Ctrl+Z back
        self.editor.setReadOnly(True)
        self.editor.highlights, self.editor.search_hits = [], []
        self.editor.refresh_extra()
        self.editor.code_bar.hide()
        self.find.hide()
        self.output.close_panel()
        self.editor.hide()
        if not self.data.get("collapsed"):
            self.lock_panel.show()
        self.lock_panel.reset()
        self.title.label.setText(LOCKED_TITLE)

    def markdown(self) -> str:
        if self.locked:
            return ""
        return document_to_markdown(self.editor.document())

    def copy_markdown(self):
        QGuiApplication.clipboard().setText(self.markdown())
        self.flash("Copied as Markdown")

    def set_markdown(self, md: str):
        c = QTextCursor(self.editor.document())
        c.beginEditBlock()
        c.select(QTextCursor.Document)
        c.removeSelectedText()
        c.setBlockFormat(QTextBlockFormat())
        c.setBlockCharFormat(QTextCharFormat())
        insert_markdown(c, md)
        c.endEditBlock()

    def append_markdown(self, md: str):
        c = QTextCursor(self.editor.document())
        c.movePosition(QTextCursor.End)
        c.beginEditBlock()
        if c.block().text().strip() or is_code(c.block()) or c.block().textList():
            c.insertBlock(QTextBlockFormat(), self.editor.plain_format_for_block())
        insert_markdown(c, md)
        c.endEditBlock()
        self.editor.setTextCursor(c)
        self.editor.ensureCursorVisible()

    def highlight_md_line(self, line: int):
        """Highlight the block whose text best matches Markdown line `line`."""
        md_lines = self.markdown().split("\n")
        if not 1 <= line <= len(md_lines):
            raise ValueError(f"line {line} out of range 1..{len(md_lines)}")
        target = re.sub(r"^\s*(#+|[-*]|\d+\.)\s+(\[[ x]\]\s+)?", "", md_lines[line - 1])
        target = re.sub(r"[*_`~]|\[([^\]]*)\]\([^)]*\)", r"\1", target).strip()
        b = self.editor.document().begin()
        best = None
        while b.isValid():
            if b.text().strip() == target:
                best = b
                break
            if target and target in b.text() and best is None:
                best = b
            b = b.next()
        if best is None:
            raise ValueError("could not find that line in the note")
        self.editor.highlight_block(best)

    # ---- state -------------------------------------------------------------
    def set_color(self, name):
        self.data["color"] = name
        self.apply_style()
        self.app.schedule_save()

    def toggle_pin(self):
        self.data["pinned"] = not self.data.get("pinned", False)
        self.apply_pin()
        self.app.schedule_save()

    def toggle_seethrough(self):
        self.data["seethrough"] = not self.data.get("seethrough", False)
        self.apply_opacity()
        self.app.schedule_save()

    def set_collapsed(self, on: bool):
        self.data["collapsed"] = on
        self.editor.setVisible(not on and not self.locked)
        self.lock_panel.setVisible(not on and self.locked)
        self.find.setVisible(False)
        self.output.setVisible(False if on else self.output.isVisible())
        self.title.collapse_btn.setText("▾" if on else "▴")
        if on:
            self.setFixedHeight(self.title.height() + 10)
        else:
            self.setMinimumHeight(28)
            self.setMaximumHeight(16777215)
            self.resize(self.width(), self.data.get("h", 300))
        self.app.schedule_save()

    def toggle_collapsed(self):
        self.set_collapsed(not self.data.get("collapsed", False))

    def hide_note(self):
        self.lock_now()
        self.data["hidden"] = True
        self.hide()
        self.app.schedule_save()
        self.app.refresh_tray()
        settings = self.app.store.settings
        if not settings.get("hide_tip_shown"):
            settings["hide_tip_shown"] = True
            self.app.tray.showMessage(
                "wnote", "The note is hidden, not deleted. Click the wnote tray icon (in the ^ area) "
                "to show your notes, or start wnote again.")

    def archive_note(self):
        self.data["archived"] = True
        self.data["hidden"] = True
        self.hide()
        self.app.schedule_save()
        self.app.refresh_tray()

    def delete_note(self):
        if QMessageBox.question(self, "Delete note", f"Delete “{self.data.get('title') or 'Untitled'}” for good?") \
                == QMessageBox.Yes:
            self.app.delete_note(self.data["id"])

    def run_background(self, code: str):
        if self.data.get("collapsed"):
            self.set_collapsed(False)
        self.output.run(code, self.app.store.settings.get("shell", "powershell"))

    def export_markdown(self):
        name = re.sub(r'[\\/:*?"<>|]', "_", self.data.get("title") or "note")[:60]
        p, _ = QFileDialog.getSaveFileName(self, "Export note", str(Path.home() / f"{name}.md"), "Markdown (*.md)")
        if p:
            Path(p).write_text(self.markdown(), encoding="utf-8")

    # ---- menu & keys -------------------------------------------------------
    def show_menu(self):
        m = QMenu(self)
        colors = m.addMenu("Color")
        for name, (body, _, _) in COLORS.items():
            pm = QPixmap(14, 14)
            pm.fill(QColor(body))
            a = colors.addAction(QIcon(pm), name.capitalize())
            a.setCheckable(True)
            a.setChecked(self.data.get("color") == name)
            a.triggered.connect(lambda _=False, n=name: self.set_color(n))
        a = m.addAction("Pin on top\tCtrl+T", self.toggle_pin)
        a.setCheckable(True)
        a.setChecked(self.data.get("pinned", False))
        a = m.addAction("See-through\tCtrl+Shift+O", self.toggle_seethrough)
        a.setCheckable(True)
        a.setChecked(self.data.get("seethrough", False))
        a = m.addAction("Collapse to title\tCtrl+M", self.toggle_collapsed)
        a.setCheckable(True)
        a.setChecked(self.data.get("collapsed", False))
        m.addSeparator()
        if self.locked:
            m.addAction("New note\tCtrl+N", lambda: self.app.new_note(near=self))
            m.addAction("Hide\tCtrl+W", self.hide_note)
            m.addAction("Delete…", self.delete_note)
            m.exec(QCursor.pos())
            return
        m.addAction("Find in note\tCtrl+F", self.find.open)
        m.addAction("Find in all notes…\tCtrl+Shift+F", self.app.open_search)
        m.addSeparator()
        m.addAction("Copy as Markdown\tCtrl+Shift+C", self.copy_markdown)
        m.addAction("Paste Markdown\tCtrl+Shift+V",
                    lambda: self.editor.paste_markdown(QGuiApplication.clipboard().text()))
        m.addAction("Export as Markdown file…", self.export_markdown)
        m.addAction(f"Copy note id ({self.data['id']})",
                    lambda: QGuiApplication.clipboard().setText(self.data["id"]))
        m.addSeparator()
        m.addAction("New note\tCtrl+N", lambda: self.app.new_note(near=self))
        m.addAction("Hide\tCtrl+W", self.hide_note)
        m.addAction("Archive", self.archive_note)
        m.addAction("Delete…", self.delete_note)
        m.addSeparator()
        if not self.protected:
            m.addAction("🔒 Lock with password…", self.set_password)
        elif not self.locked:
            m.addAction("🔒 Lock now\tCtrl+L", self.lock_now)
            m.addAction("Remove password…", self.remove_password)
        m.addSeparator()
        m.addAction("Shortcuts\tF1", self.app.show_help)
        m.exec(QCursor.pos())

    def install_shortcuts(self):
        def sc(seq, fn):
            s = QShortcut(QKeySequence(seq), self)
            s.setContext(Qt.WindowShortcut)
            s.activated.connect(fn)

        sc("Ctrl+N", lambda: self.app.new_note(near=self))
        sc("Ctrl+W", self.hide_note)
        sc("Ctrl+T", self.toggle_pin)
        sc("Ctrl+Shift+O", self.toggle_seethrough)
        sc("Ctrl+M", self.toggle_collapsed)
        sc("Ctrl+F", self.find.open)
        sc("Ctrl+Shift+F", self.app.open_search)
        sc("Ctrl+Shift+C", self.copy_markdown)
        sc("F1", self.app.show_help)
        sc("Ctrl+L", self.lock_now)
        sc("Alt+Left", lambda: self.snap("left"))
        sc("Alt+Right", lambda: self.snap("right"))
        sc("Alt+Up", lambda: self.snap("up"))
        sc("Alt+Down", lambda: self.snap("down"))

    def snap(self, direction):
        scr = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        colw = scr.width() // SNAP_COLUMNS
        g = self.frameGeometry()
        col = max(0, min(SNAP_COLUMNS - 1, round((g.x() - scr.x()) / colw)))
        aligned = abs(g.x() - (scr.x() + col * colw)) < 4 and abs(g.width() - colw) < 4
        if direction == "left" and aligned:
            col = max(0, col - 1)
        elif direction == "right" and aligned:
            col = min(SNAP_COLUMNS - 1, col + 1)
        x = scr.x() + col * colw
        h = g.height()
        y = g.y()
        if direction in ("left", "right"):
            if self.data.get("collapsed"):
                self.setGeometry(x, y, colw, h)
                return
            self.setGeometry(x, y, colw, h)
        elif direction == "up":
            # top half -> full height
            half = scr.height() // 2
            if g.y() == scr.y() and abs(h - half) < 4:
                self.setGeometry(x, scr.y(), colw, scr.height())
            else:
                self.setGeometry(x, scr.y(), colw, half)
        elif direction == "down":
            half = scr.height() // 2
            self.setGeometry(x, scr.y() + half, colw, scr.height() - half)
        if direction in ("up", "down") and self.data.get("collapsed"):
            self.set_collapsed(False)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.AltModifier:
            self.app.cycle_notes(self, 1 if e.angleDelta().y() < 0 or e.angleDelta().x() < 0 else -1)
            return
        super().wheelEvent(e)

    def closeEvent(self, e):
        e.ignore()
        self.hide_note()


class AltWheelFilter(QObject):
    """Alt+wheel anywhere in a note switches to the next note."""

    def __init__(self, app):
        super().__init__()
        self.app = app

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Wheel and e.modifiers() & Qt.AltModifier and isinstance(obj, QWidget):
            note = obj.window()
            if isinstance(note, NoteWindow):
                d = e.angleDelta()
                self.app.cycle_notes(note, 1 if (d.y() or d.x()) < 0 else -1)
                return True
        return False


# ---------------------------------------------------------------------------
# Search in every note
# ---------------------------------------------------------------------------
class SearchDialog(QDialog):
    def __init__(self, app: "WNoteApp"):
        super().__init__(None, Qt.WindowStaysOnTopHint)
        self.app = app
        self.setWindowTitle("Find in all notes")
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Search every note…")
        self.regex = QCheckBox("Regex")
        self.case = QCheckBox("Match case")
        self.hidden = QCheckBox("Hidden & archived")
        self.hidden.setChecked(True)
        for w in (self.edit, self.regex, self.case, self.hidden):
            row.addWidget(w)
        lay.addLayout(row)
        self.results = QListWidget()
        lay.addWidget(self.results)
        self.info = QLabel()
        lay.addWidget(self.info)
        self.edit.textChanged.connect(self.search)
        for cb in (self.regex, self.case, self.hidden):
            cb.toggled.connect(self.search)
        self.results.itemActivated.connect(self.open_item)
        self.edit.returnPressed.connect(lambda: self.results.count() and self.open_item(self.results.item(0)))

    def search(self):
        self.results.clear()
        q = self.edit.text()
        if not q:
            self.info.setText("")
            return
        try:
            hits = self.app.search(q, self.regex.isChecked(), self.case.isChecked(), self.hidden.isChecked())
        except re.error as err:
            self.info.setText(f"Bad expression: {err}")
            return
        for nid, title, state, lineno, line in hits[:500]:
            tag = f" [{state}]" if state else ""
            it = QListWidgetItem(f"{title}{tag}   —   {line.strip()[:120]}")
            it.setData(Qt.UserRole, (nid, lineno, q))
            self.results.addItem(it)
        self.info.setText(f"{len(hits)} matches")

    def open_item(self, it):
        nid, lineno, q = it.data(Qt.UserRole)
        self.app.show_note(nid, unarchive=True)
        w = self.app.windows.get(nid)
        if w:
            w.highlight_md_line(lineno) if lineno else None
            w.find.open()
            w.find.regex.setChecked(self.regex.isChecked())
            w.find.edit.setText(q)
            w.find.next()


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
def make_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#f5d742"))
    p.setPen(QColor("#b39400"))
    p.drawRoundedRect(6, 6, 52, 52, 6, 6)
    p.setPen(QColor("#5a4a00"))
    f = QFont("Consolas", 20, QFont.Bold)
    p.setFont(f)
    p.drawText(QRect(6, 6, 52, 52), Qt.AlignCenter, ">_")
    p.end()
    return QIcon(pm)


class WNoteApp(QObject):
    def __init__(self, qapp: QApplication):
        super().__init__()
        self.qapp = qapp
        self.store = Store()
        self.windows: dict[str, NoteWindow] = {}
        self.save_timer = QTimer(self, singleShot=True, interval=600)
        self.save_timer.timeout.connect(self.save)
        self.search_dlg: SearchDialog | None = None
        self.wheel_filter = AltWheelFilter(self)
        qapp.installEventFilter(self.wheel_filter)

        self.tray = QSystemTrayIcon(make_icon(), self)
        self.tray.setToolTip("wnote")
        self.tray.activated.connect(self.tray_activated)
        self.tray_menu = QMenu()
        self.tray.setContextMenu(self.tray_menu)
        self.refresh_tray()
        self.tray.show()

        self.server = QLocalServer(self)
        QLocalServer.removeServer(SERVER_NAME)
        self.server.listen(SERVER_NAME)
        self.server.newConnection.connect(self.on_connection)

        for n in self.store.notes:
            if not n.get("archived"):
                w = self.window_for(n)
                if not n.get("hidden"):
                    w.show()
        if not self.store.notes:
            self.new_note(markdown=WELCOME)
        elif not any(w.isVisible() for w in self.windows.values()):
            # Started on purpose with every note hidden: show them, or it looks like nothing happened
            self.show_all()
        qapp.aboutToQuit.connect(self.save)

    # ---- notes -------------------------------------------------------------
    def window_for(self, n: dict) -> NoteWindow:
        w = self.windows.get(n["id"])
        if w is None:
            w = NoteWindow(self, n)
            self.windows[n["id"]] = w
        return w

    def new_note(self, near: NoteWindow | None = None, markdown: str = "", color=None) -> dict:
        scr = QGuiApplication.primaryScreen().availableGeometry()
        if near is not None:
            g = near.geometry()
            x, y = g.x() + 30, g.y() + 30
        else:
            k = len([n for n in self.store.notes if not n.get("hidden")])
            x, y = scr.right() - 360 - (k % 6) * 30, scr.top() + 40 + (k % 6) * 30
        n = {"id": new_id(), "x": x, "y": y, "w": 330, "h": 300,
             "color": color or (near.data.get("color") if near else "yellow"),
             "created": time.time(), "markdown": markdown}
        self.store.notes.append(n)
        w = self.window_for(n)
        n["title"] = note_title(w.editor.document())
        w.title.label.setText(n["title"])
        n["dirty"] = True
        w.show()
        w.activateWindow()
        w.editor.setFocus()
        self.schedule_save()
        self.refresh_tray()
        return n

    def show_note(self, nid: str, unarchive=False):
        n = self.store.get(nid)
        if not n:
            raise KeyError(f"no note {nid}")
        if n.get("archived"):
            if not unarchive:
                raise KeyError(f"note {nid} is archived")
            n["archived"] = False
        n["hidden"] = False
        w = self.window_for(n)
        w.show()
        w.raise_()
        w.activateWindow()
        self.schedule_save()
        self.refresh_tray()
        return w

    def delete_note(self, nid: str):
        n = self.store.get(nid)
        if not n:
            return
        w = self.windows.pop(n["id"], None)
        if w:
            w.hide()
            w.deleteLater()
        self.store.notes.remove(n)
        self.schedule_save()
        self.refresh_tray()

    def show_all(self):
        for n in self.store.notes:
            if not n.get("archived"):
                n["hidden"] = False
                w = self.window_for(n)
                w.show()
                w.raise_()
        self.schedule_save()
        self.refresh_tray()

    def cycle_notes(self, current: NoteWindow, step: int):
        vis = [w for w in self.windows.values() if w.isVisible()]
        if len(vis) < 2:
            return
        vis.sort(key=lambda w: (w.x(), w.y()))
        i = vis.index(current) if current in vis else 0
        w = vis[(i + step) % len(vis)]
        w.raise_()
        w.activateWindow()
        w.editor.setFocus()

    # ---- saving ------------------------------------------------------------
    def schedule_save(self):
        self.save_timer.start()

    def save(self):
        for w in self.windows.values():
            w.sync_to_data()
        self.store.save()

    # ---- search ------------------------------------------------------------
    def search(self, q, regex=False, case=False, include_hidden=True):
        flags = 0 if case else re.I
        pat = re.compile(q if regex else re.escape(q), flags)
        hits = []
        for n in self.store.notes:
            if not include_hidden and (n.get("hidden") or n.get("archived")):
                continue
            md = self.note_markdown(n)
            state = "archived" if n.get("archived") else "hidden" if n.get("hidden") else ""
            for i, line in enumerate(md.split("\n"), 1):
                if pat.search(line):
                    hits.append((n["id"], n.get("title") or "Untitled", state, i, line))
        return hits

    def note_markdown(self, n: dict) -> str:
        w = self.windows.get(n["id"])
        if w:
            return w.markdown()
        doc = QTextDocument()
        if n.get("html"):
            doc.setHtml(n["html"])
            normalize_document(doc)
            return document_to_markdown(doc)
        return n.get("markdown", "")

    def open_search(self):
        if self.search_dlg is None:
            self.search_dlg = SearchDialog(self)
        self.search_dlg.show()
        self.search_dlg.raise_()
        self.search_dlg.activateWindow()
        self.search_dlg.edit.setFocus()
        self.search_dlg.edit.selectAll()

    # ---- running code ------------------------------------------------------
    def run_in_terminal(self, code: str):
        cmd = terminal_command(code, self.store.settings.get("shell", "powershell"))
        subprocess.Popen(cmd, creationflags=0x00000010)  # CREATE_NEW_CONSOLE

    def open_link(self, href: str):
        if href.startswith("note:"):
            try:
                self.show_note(href[5:], unarchive=True)
            except KeyError:
                QMessageBox.warning(None, "wnote", "That note no longer exists.")
            return
        url = QUrl(href)
        if url.isLocalFile() or re.match(r"^[a-zA-Z]:[\\/]", href):
            p = url.toLocalFile() if url.isLocalFile() else href
            if Path(p).exists():
                os.startfile(p)
            else:
                QMessageBox.warning(None, "wnote", f"Not found:\n{p}")
            return
        QDesktopServices.openUrl(url)

    # ---- tray --------------------------------------------------------------
    def tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_all()

    def refresh_tray(self):
        m = self.tray_menu
        m.clear()
        m.addAction("New note", lambda: self.new_note())
        m.addAction("Show all notes", self.show_all)
        m.addAction("Find in all notes…", self.open_search)
        hidden = [n for n in self.store.notes if n.get("hidden") and not n.get("archived")]
        archived = [n for n in self.store.notes if n.get("archived")]
        hm = m.addMenu(f"Hidden notes ({len(hidden)})")
        for n in hidden:
            hm.addAction(n.get("title") or "Untitled", lambda nid=n["id"]: self.show_note(nid))
        am = m.addMenu(f"Archived ({len(archived)})")
        for n in archived:
            sub = am.addMenu(n.get("title") or "Untitled")
            sub.addAction("Restore", lambda nid=n["id"]: self.show_note(nid, unarchive=True))
            sub.addAction("Delete for good", lambda nid=n["id"]: self.delete_note(nid))
        m.addSeparator()
        m.addAction("Import Markdown file…", self.import_markdown)
        m.addAction("Export all notes as Markdown…", self.export_all)
        sh = m.addMenu("Run code with")
        for key, label in (("powershell", "Windows PowerShell"), ("pwsh", "PowerShell 7"),
                           ("cmd", "cmd.exe"), ("bash", "Git Bash")):
            a = sh.addAction(label, lambda k=key: self.set_setting("shell", k))
            a.setCheckable(True)
            a.setChecked(self.store.settings.get("shell") == key)
        a = m.addAction("Start at login", self.toggle_autostart)
        a.setCheckable(True)
        a.setChecked(autostart_enabled())
        m.addAction("Install Claude Code skill", self.install_skill)
        m.addAction("Open data folder", lambda: os.startfile(DATA_DIR))
        m.addAction("Shortcuts", self.show_help)
        m.addSeparator()
        m.addAction("Quit", self.quit)

    def set_setting(self, k, v):
        self.store.settings[k] = v
        self.schedule_save()
        self.refresh_tray()

    def toggle_autostart(self):
        set_autostart(not autostart_enabled())
        self.refresh_tray()

    def install_skill(self):
        install_claude_skill()
        self.tray.showMessage("wnote", "Claude Code skill installed in ~/.claude/skills/wnote")

    def import_markdown(self):
        paths, _ = QFileDialog.getOpenFileNames(None, "Import Markdown", str(Path.home()), "Markdown (*.md *.txt)")
        for p in paths:
            self.new_note(markdown=Path(p).read_text(encoding="utf-8", errors="replace"))

    def export_all(self):
        d = QFileDialog.getExistingDirectory(None, "Export all notes to folder")
        if not d:
            return
        used = set()
        skipped = 0
        for n in self.store.notes:
            if n.get("enc"):
                skipped += 1
                continue
            base = re.sub(r'[\\/:*?"<>|]', "_", n.get("title") or "note")[:60].strip() or "note"
            name, k = base, 2
            while name.lower() in used:
                name, k = f"{base} ({k})", k + 1
            used.add(name.lower())
            sub = "archived/" if n.get("archived") else ""
            out = Path(d) / sub / f"{name}.md"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(self.note_markdown(n), encoding="utf-8")
        msg = f"Exported {len(self.store.notes) - skipped} notes to {d}"
        if skipped:
            msg += f"; skipped {skipped} password-protected"
        self.tray.showMessage("wnote", msg)

    def show_help(self):
        box = QMessageBox()
        box.setWindowTitle("wnote shortcuts")
        box.setTextFormat(Qt.RichText)
        box.setText(SHORTCUTS)
        box.setWindowFlag(Qt.WindowStaysOnTopHint)
        box.exec()

    def quit(self):
        self.save()
        self.qapp.quit()

    # ---- CLI / agent -------------------------------------------------------
    def on_connection(self):
        sock = self.server.nextPendingConnection()
        buf = bytearray()

        def ready():
            buf.extend(bytes(sock.readAll()))
            if not buf.endswith(b"\n"):
                return
            try:
                argv = json.loads(buf.decode("utf-8"))["argv"]
                out = self.command(argv)
                reply = {"out": out}
            except Exception as err:  # report every failure to the caller
                reply = {"error": f"{type(err).__name__}: {err}"}
            sock.write(json.dumps(reply).encode("utf-8") + b"\n")
            sock.flush()
            sock.disconnectFromServer()

        sock.readyRead.connect(ready)

    def note_or_fail(self, nid) -> dict:
        n = self.store.get(nid)
        if not n:
            raise KeyError(f"no note with id {nid}")
        return n

    def is_protected(self, n: dict) -> bool:
        w = self.windows.get(n["id"])
        return bool(n.get("enc")) or (w is not None and w.protected)

    def command(self, argv: list[str]) -> str:
        cmd, args = argv[0], argv[1:]
        if cmd == "list":
            allnotes = "--all" in args
            rows = [{"id": n["id"], "title": n.get("title") or "Untitled",
                     "hidden": bool(n.get("hidden")), "archived": bool(n.get("archived")),
                     "color": n.get("color"), "pinned": bool(n.get("pinned")),
                     "protected": bool(n.get("enc"))}
                    for n in self.store.notes if allnotes or not n.get("archived")]
            return json.dumps(rows, ensure_ascii=False, indent=1)
        content_cmds = ("get", "set", "append", "highlight")
        if cmd in content_cmds and args and self.is_protected(self.note_or_fail(args[0])):
            raise PermissionError("this note is password-protected; its content is not available to commands")
        if cmd == "get":
            return self.note_markdown(self.note_or_fail(args[0]))
        if cmd == "new":
            n = self.new_note(markdown=args[0] if args else "")
            self.save()
            return n["id"]
        if cmd == "find":
            regex = "--regex" in args
            q = [a for a in args if a != "--regex"][0]
            return "\n".join(f"{nid}:{ln}: [{title}]{' (' + st + ')' if st else ''} {line}"
                             for nid, title, st, ln, line in self.search(q, regex)
                             if not self.is_protected(self.store.get(nid)))
        n = self.note_or_fail(args[0])
        if cmd in ("set", "append"):
            text = args[1] if len(args) > 1 else ""
            w = self.show_note(n["id"], unarchive=True)
            w.set_markdown(text) if cmd == "set" else w.append_markdown(text)
            self.save()
            return "ok"
        if cmd == "show":
            self.show_note(n["id"], unarchive=True)
        elif cmd == "hide":
            self.window_for(n).hide_note()
        elif cmd == "archive":
            self.window_for(n).archive_note()
        elif cmd == "restore":
            self.show_note(n["id"], unarchive=True)
        elif cmd == "delete":
            self.delete_note(n["id"])
        elif cmd == "color":
            if args[1] not in COLORS:
                raise ValueError(f"color must be one of {', '.join(COLORS)}")
            self.window_for(n).set_color(args[1])
        elif cmd == "pin":
            w = self.window_for(n)
            if bool(n.get("pinned")) != (args[1] == "on"):
                w.toggle_pin()
        elif cmd == "highlight":
            w = self.show_note(n["id"], unarchive=True)
            w.highlight_md_line(int(args[1]))
        else:
            raise ValueError(f"unknown command {cmd!r}; try: help")
        self.save()
        return "ok"


# ---------------------------------------------------------------------------
# Autostart (HKCU Run key)
# ---------------------------------------------------------------------------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_enabled() -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except OSError:
        return False


def set_autostart(on: bool):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, f'"{pythonw()}" "{Path(__file__).resolve()}"')
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except OSError:
                pass


WELCOME = """# Welcome to wnote

Sticky notes for your everyday commands. Hover a code block for **Copy** and **Run**; double-click one line to copy just that command.

```
Get-ChildItem -Force
git status
```

- [ ] Type `/` to insert anything
- [ ] Type Markdown like `**bold**`, `# `, `- `, `[] `
- [ ] Press **F1** for every shortcut

Close a note with ✕ to hide it; find it again in the tray icon.
"""


def main():
    from PySide6.QtNetwork import QLocalSocket
    probe = QLocalSocket()
    probe.connectToServer(SERVER_NAME)
    if probe.waitForConnected(300):
        # Already running: ask it to show the notes and leave
        probe.write(json.dumps({"argv": ["__show_all"]}).encode() + b"\n")
        probe.flush()
        probe.waitForReadyRead(1000)
        return 0
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("wnote.stickynotes")
    qapp = QApplication(sys.argv)
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setApplicationName(APP_NAME)
    qapp.setWindowIcon(make_icon())
    qapp.setFont(QFont("Segoe UI", 10))
    app = WNoteApp(qapp)
    orig = app.command

    def command(argv):
        if argv and argv[0] == "__show_all":
            app.show_all()
            return "ok"
        return orig(argv)

    app.command = command
    return qapp.exec()


if __name__ == "__main__":
    sys.exit(main())
