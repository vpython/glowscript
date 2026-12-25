"""The editor must never lose code, whatever the timing of saves and navigation.

These run a real browser against a local site (see run.sh). API calls are slowed
down, because the bugs here only showed when the user was faster than a save.
Each test types markers (#one, #two) and compares what is on the screen with what
is in the database.
"""
import asyncio
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

pytest.importorskip("playwright")
from playwright.async_api import async_playwright  # noqa: E402

BASE = os.environ.get("EDITOR_URL")
if not BASE:
    pytest.skip("EDITOR_URL is not set; use browser_tests/run.sh", allow_module_level=True)

USER = "tester"
FOLDER = f"/user/{USER}/folder/F/"
ORIGINAL = "Web VPython 3.2\n" + "".join(f"x{i} = {i}\n" for i in range(1, 16))
GET_DELAY, PUT_DELAY = 0.4, 0.9  # seconds
SETTLED = 2600  # ms; longer than the 1 s autosave delay plus a save


def api(method, path, data=None):
    headers, body = {}, None
    if method == "PUT":
        with urllib.request.urlopen(BASE + "/api/login") as r:
            headers["X-CSRF-Token"] = json.load(r).get("secret", "")
        body = urllib.parse.urlencode({"program": json.dumps(data or {})}).encode()
    request = urllib.request.Request(BASE + "/api" + path, data=body, headers=headers, method=method)
    with urllib.request.urlopen(request) as r:
        return r.read().decode()


@pytest.fixture(scope="session", autouse=True)
def account():
    """The local site signs everyone in as one user; give that user a name and a folder."""
    deadline = time.time() + 60
    while True:
        try:
            try:
                api("PUT", f"/user/{USER}")
            except urllib.error.HTTPError as e:
                if e.code != 403:  # 403: another test process already made it
                    raise
            api("PUT", f"/user/{USER}/folder/F", {"public": True})
            return
        except OSError:
            if time.time() > deadline:
                raise
            time.sleep(1)


class Editor:
    """One browser page and one program."""

    def __init__(self, page, program):
        self.page, self.program = page, program
        self.path = FOLDER + "program/" + program
        self.offline = False
        self.dialogs = []

    async def start(self):
        async def network(route):
            put = route.request.method == "PUT"
            if put and self.offline:
                return await route.abort()
            await asyncio.sleep(PUT_DELAY if put else GET_DELAY)
            await route.continue_()

        async def dialog(d):
            self.dialogs.append(d.type)
            await d.dismiss()

        self.page.on("dialog", dialog)
        await self.page.route("**/api/user/**", network)

    async def home(self):
        await self.page.goto(BASE + "/#/")
        await self.page.wait_for_function("() => !!window.ace")
        await self.wait(300)

    async def go(self, path):
        await self.page.evaluate("h => { location.hash = h }", path)

    async def open(self):
        await self.go(self.path + "/edit")
        await self.ready()

    async def ready(self):
        await self.page.wait_for_selector("#ajaxBody .ace_editor .ace_line", timeout=8000)
        await self.wait(700)

    async def type(self, text):
        await self.page.keyboard.press("Control+End")
        await self.page.keyboard.type(text)

    async def run(self):
        await self.page.click("#ajaxBody .prog-run")

    async def wait(self, ms):
        await self.page.wait_for_timeout(ms)

    def saved(self):
        return json.loads(api("GET", self.path))["source"]

    async def check(self, *markers):
        """One editor, in the page, showing the same complete program as the database."""
        await self.wait(SETTLED)
        editors = await self.page.evaluate("() => document.querySelectorAll('#ajaxBody .ace_editor').length")
        shown = await self.page.evaluate("() => ace.edit(document.querySelector('#ajaxBody .ace_editor')).getValue()")
        saved = self.saved()
        assert ORIGINAL.strip() in saved, "original lines were lost"
        assert [m for m in markers if m in saved] == list(markers), "typing was not saved"
        assert [m for m in markers if m in shown] == list(markers), "typing is not on the screen"
        assert editors == 1


async def opened_directly(e):
    await e.page.goto(BASE + "/#" + e.path + "/edit")
    await e.page.wait_for_selector("#ajaxBody .ace_editor .ace_line", timeout=20000)
    await e.ready()
    await e.type("#one")
    await e.check("#one")


async def back_during_save(e, pause=150):
    await e.home()
    await e.open()
    await e.type("#one")
    await e.run()
    await e.wait(pause)
    await e.page.go_back()
    await e.wait(2800)
    await e.ready()
    await e.type("#two")
    await e.check("#one", "#two")


async def back_later_in_save(e):
    await back_during_save(e, pause=500)


async def left_before_loading(e):
    await e.home()
    await e.go(e.path + "/edit")
    await e.wait(150)
    await e.go(FOLDER)
    await e.wait(1500)
    await e.open()
    await e.wait(700)
    await e.type("#two")
    await e.check("#two")


async def run_then_edit(e):
    await e.home()
    await e.open()
    await e.type("#one")
    await e.run()
    await e.page.click("#ajaxBody .prog-edit", timeout=9000)
    await e.wait(600)
    await e.ready()
    await e.type("#two")
    await e.check("#one", "#two")


async def save_fails_once(e):
    await e.home()
    await e.open()
    e.offline = True
    await e.type("#one")
    await e.wait(2000)
    e.offline = False
    await e.type("#two")
    await e.check("#one", "#two")


async def save_fails_then_idle(e):
    await e.home()
    await e.open()
    e.offline = True
    await e.type("#one")
    await e.wait(1800)
    e.offline = False
    await e.wait(5000)  # nothing more is typed; the editor retries by itself
    await e.check("#one")


async def leaving_while_offline_can_be_cancelled(e):
    await e.home()
    await e.open()
    e.offline = True
    await e.type("#one")
    await e.run()
    await e.wait(1200)
    assert "confirm" in e.dialogs, "the user was not asked"
    assert (await e.page.evaluate("() => location.hash")).endswith("/edit")
    e.offline = False
    await e.page.click("#ajaxBody .ace_content")
    await e.type("#two")
    await e.check("#one", "#two")
    await e.run()
    await e.page.wait_for_selector("#ajaxBody .prog-edit", timeout=5000)


async def run_while_saving(e):
    await e.home()
    await e.open()
    await e.type("#one")
    await e.wait(1250)  # the autosave has started
    await e.type("#two")
    await e.wait(100)
    await e.run()
    await e.type("#three")  # still in the editor, so more typing must not cancel the run
    await e.page.wait_for_selector("#ajaxBody .prog-edit", timeout=7000)
    saved = e.saved()
    assert "#one" in saved and "#two" in saved


SCENARIOS = [
    opened_directly, back_during_save, back_later_in_save, left_before_loading, run_then_edit,
    save_fails_once, save_fails_then_idle, leaving_while_offline_can_be_cancelled, run_while_saving,
]


@pytest.mark.parametrize("browser_name", ["firefox", "chromium"])
@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.__name__)
def test_no_code_is_lost(scenario, browser_name):
    async def main():
        program = scenario.__name__.replace("_", "") + browser_name  # "_" means a space in the site's URLs
        api("PUT", FOLDER + "program/" + program, {"source": ORIGINAL})
        async with async_playwright() as p:
            browser = await getattr(p, browser_name).launch()
            try:
                e = Editor(await browser.new_page(viewport={"width": 1200, "height": 800}), program)
                await e.start()
                await scenario(e)
            finally:
                await browser.close()

    asyncio.run(main())
