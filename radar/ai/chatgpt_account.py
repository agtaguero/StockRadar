"""Qt-owner control for browser sign-in and account lifecycle. No credential in UI messages."""

import threading

from radar.ai import chatgpt_proxy as route662
from radar.ai import chatgpt_responses as responses662
from radar.ai import chatgpt_session as subscription662
from radar.ai import chatgpt_signin as signin662

OP = "account662"
LOGIN = "planLogin662"
MODELS = "planModels662"
LOGOUT = "planLogout662"
CHECK = "planCheck662"
JOBS = {LOGIN, MODELS, LOGOUT, CHECK}


def _open(url):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    if not (url == responses662.USAGE or url.startswith(responses662.AUTHORIZE + "?")):
        raise ValueError("无法识别 ChatGPT 官方页面")
    if not QDesktopServices.openUrl(QUrl.fromEncoded(url.encode("ascii"))):
        raise ValueError("请检查系统默认浏览器能否打开网页")


def _revoke_in_background(client, refresh, route):
    if refresh:
        threading.Thread(
            target=subscription662.revoke,
            args=(client, refresh, threading.Event(), route),
            daemon=True,
        ).start()


def _discard(plan):
    if plan is not None:
        _revoke_in_background(*plan.close(), plan.route)


class Control:
    def __init__(self, b, owner):
        self.b, self.owner = b, owner
        self.device = None
        self.plan = None
        self.note = ""
        self.sent = None

    def detach(self):
        for name in JOBS:
            if name in self.b.jobs:
                self.b.jobs[name].set()
        if self.plan:
            self.plan.close()
        self.plan = self.sent = None
        self.note = ""

    def _device(self):
        if not self.device:
            self.device = signin662.Device(self.b.core.home)
        return self.device

    def state(self):
        busy = next((j for j in JOBS if j in self.b.jobs), "")
        current = self.plan.status() if self.plan else {}
        return dict(accounts=self._device().options(), busy=busy, note=self.note, **current)

    def authorize(self, x, model):
        if x.get("key") or x.get("auth", "memory") != "memory":
            raise ValueError("ChatGPT 订阅只用浏览器登录，不能填写密钥或环境变量")
        plan = self.plan
        if not plan or x.get("session") != plan.id or JOBS.intersection(self.b.jobs):
            raise ValueError("请先完成 ChatGPT 登录，再核对账号并单独启用")
        if problem := plan.reason(model):
            raise ValueError(problem)
        return plan

    def _change(self, plan=None):
        old, self.plan = self.plan, plan
        self.sent = None
        if not old:
            return None
        revoked = old.close()
        self.owner.disconnect_plan()
        return (*revoked, old.route)

    def changed(self, *, welcome=False, force=False):
        if not self.plan and not force:
            return
        stamp = self.plan.status() if self.plan else {}
        if stamp != self.sent or force:
            self.sent = stamp
            self.b.send(planChanged662=self.state(), planWelcome662=welcome, jobs=list(self.b.jobs))

    def request(self, x):
        action = x.get("action", "state")
        if action == "usage":
            _open(responses662.USAGE)
            return {}
        if action == "state":
            return self.state()
        if action == "cancel":
            for name in (LOGIN, MODELS, CHECK):
                if name in self.b.jobs:
                    self.b.jobs[name].set()
            return self.state()
        if JOBS.intersection(self.b.jobs):
            raise ValueError("ChatGPT 正在处理，请先等待或取消")
        plan = self.plan
        if action == "check":
            if x.get("confirm") is not True:
                raise ValueError("请确认检查 OpenAI 登录网络")
            route = route662.select(x.get("systemProxy", False))
            self.note = ""
            self.b.hub.run(CHECK, lambda cancel, post: signin662.check_network(cancel, route))
        elif action == "login":
            key = x.get("id", "")
            if not isinstance(key, str) or x.get("confirm") is not True:
                raise ValueError("请先确认使用系统浏览器登录 ChatGPT")
            route = route662.select(x.get("systemProxy", False))
            attempt = signin662.Attempt(
                self._device(), key, consent=x.get("consent") is True, route=route
            )
            self.note = ""
            try:
                _open(attempt.url)

                def work(cancel, post):
                    session = subscription662.authorize(attempt, cancel)
                    if cancel.is_set():
                        _discard(session)
                        raise InterruptedError("已取消登录")
                    return session

                self.b.hub.run(LOGIN, work)
            except Exception:
                attempt.close()
                raise
        elif action in ("refresh", "logout"):
            if not plan or x.get("session") != plan.id or x.get("confirm") is not True:
                raise ValueError("请核对所选 ChatGPT 账号并确认")
            self.note = ""
            if action == "refresh":
                self.b.hub.run(MODELS, lambda cancel, post: plan.catalog(cancel))
            else:
                client, refresh, route = self._change()
                self.b.hub.run(
                    LOGOUT, lambda cancel, post: subscription662.revoke(client, refresh, cancel, route)
                )
                self.changed(force=True)
        else:
            raise ValueError("请检查 ChatGPT 账号操作")
        return self.state()

    def receive(self, name, event, data, token):
        if token is not self.b.jobs.get(name) or event == "progress":
            return
        del self.b.jobs[name]
        welcome = False
        if token.is_set():
            if name == LOGIN and isinstance(data, subscription662.Session):
                _discard(data)
            self.note = "已取消本次操作"
        elif event != "done":
            self.note = str(data)[:200]
        elif name in (LOGOUT, CHECK):
            self.note = data
        elif name == MODELS:
            self.note = "已刷新可用模型"
        elif name == LOGIN:
            try:
                data.key, welcome = self._device().bind(data.client, data.identity, data.granted)
            except ValueError as exc:
                _discard(data)
                self.note = str(exc)
            else:
                revoked = self._change(data)
                if revoked:
                    _revoke_in_background(*revoked)
                self.note = ""
        self.changed(welcome=welcome, force=True)
