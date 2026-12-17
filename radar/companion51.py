"""Optional detachable local guide. No browser, database, model or network access."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)


class Companion(QDialog):
    def __init__(self, parent, session):
        super().__init__(parent, Qt.WindowType.Tool)
        self.owner = parent
        self.session = session
        self.setWindowTitle("观潮助手 · 本机问答")
        self.setMinimumSize(320, 240)
        self.resize(400, 485)
        self.setStyleSheet("""
            QDialog {background:#111d2d;color:#e7eefb}
            QLineEdit,QTextEdit,QPushButton {padding:8px;border-radius:6px;
              background:#0c1424;color:#e4efff;border:1px solid #324a6b}
            QLabel {color:#aaccff} QPushButton:hover {background:#2056a2}
        """)
        self.scope = QLabel()
        self.scope.setWordWrap(True)
        self.scope.setTextFormat(Qt.TextFormat.PlainText)
        self.chat = QTextEdit()
        self.chat.setReadOnly(True)
        self.ask = QLineEdit()
        self.ask.setMaxLength(320)
        self.ask.setPlaceholderText("解释术语、查看资料或查找功能")
        self.ask.textEdited.connect(lambda _: parent.guard.touch())
        self.ask.returnPressed.connect(self.send_question)
        go = QPushButton("提问")
        go.clicked.connect(self.send_question)
        inline = QPushButton("返回主窗")
        inline.clicked.connect(self.go_back)
        for button in (go, inline):
            button.setAutoDefault(False)
        row = QHBoxLayout()
        row.addWidget(self.ask)
        row.addWidget(go)
        box = QVBoxLayout(self)
        box.addWidget(self.scope)
        box.addWidget(self.chat)
        box.addLayout(row)
        box.addWidget(inline)

    def send_question(self):
        question = self.ask.text().strip()
        if question and not self.owner.guard.locked:
            self.owner.guard.touch()
            self.owner.bridge.send(companion51=dict(session=self.session, question=question))
            self.ask.clear()

    def go_back(self):
        self.owner.restore()
        self.done(1)

    def done(self, result):
        if self.session:
            self.owner.bridge.send(companion51=dict(session=self.session, dock=bool(result)))
        self.wipe()
        super().done(result)

    def wipe(self):
        self.session = ""
        self.hide()
        self.ask.clear()
        self.chat.clear()
        self.scope.clear()
        self.deleteLater()

    def paint(self, title, transcript):
        self.scope.setText(title)
        if transcript != self.chat.toPlainText():
            self.chat.setPlainText(transcript)
            scroll = self.chat.verticalScrollBar()
            scroll.setValue(scroll.maximum())


def clear(win):
    panel = getattr(win, "assistant51", None)
    if isinstance(panel, Companion) and panel.session:
        panel.wipe()
    win.assistant51 = None


def request(win, x):
    session = x.get("session")
    if not isinstance(session, str) or not 1 <= len(session) <= 64:
        raise ValueError("悬浮窗已关闭")
    panel = getattr(win, "assistant51", None)
    if x.get("open") is True:
        clear(win)
        panel = win.assistant51 = Companion(win, session)
    if panel and session == panel.session:
        if x.get("close") is True:
            clear(win)
        else:
            panel.paint(str(x.get("context", ""))[:240], str(x.get("text", ""))[-10000:])
            if x.get("open") is True:
                panel.show()
                panel.ask.setFocus()
        return dict(ok=True)
    return dict(ok=False)
