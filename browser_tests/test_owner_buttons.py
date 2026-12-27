"""Copy, rename and delete: the buttons work for the owner, and nobody else's request does."""
import asyncio
import json
import urllib.error
import urllib.request

import pytest
from test_editor import BASE, USER, account, api, async_playwright  # noqa: F401 (account is a fixture)


def names(folder):
    listing = json.loads(api("GET", f"/user/{USER}/folder/{folder}/program/"))
    return sorted(p["name"] for p in listing["programs"])


@pytest.mark.parametrize("browser_name", ["firefox", "chromium"])
def test_copy_rename_and_delete_buttons(browser_name):
    folder = "buttons" + browser_name
    api("PUT", f"/user/{USER}/folder/{folder}", {"public": True})
    api("PUT", f"/user/{USER}/folder/{folder}/program/first", {"source": "Web VPython 3.2\n"})

    async def main():
        async with async_playwright() as p:
            browser = await getattr(p, browser_name).launch()
            page = await browser.new_page(viewport={"width": 1200, "height": 800})
            page.set_default_timeout(15000)
            errors = []

            async def dialog(d):
                errors.append(d.message)
                await d.dismiss()

            page.on("dialog", dialog)

            async def press(button, confirm, name=None):
                """Click a button on the page, fill in its dialog, and wait for the answer."""
                await page.goto("about:blank")
                await page.goto(f"{BASE}/#/user/{USER}/folder/{folder}/")
                await page.locator(f"#ajaxBody {button}:visible").first.click()
                if name:
                    await page.locator(".ui-dialog:visible input[name=name]").fill(name)
                async with page.expect_response(
                        lambda r: r.request.method in ("PUT", "DELETE") and "/api/user/" in r.url) as answer:
                    await page.locator(".ui-dialog-buttonpane:visible button", has_text=confirm).click()
                status = (await answer.value).status
                assert status == 200, f"{confirm} was answered with {status}"

            try:
                await press(".prog-copy", "Copy", "second")
                assert names(folder) == ["first", "second"]
                await press(".prog-rename", "Rename", "third")
                assert len(names(folder)) == 2 and "third" in names(folder)
                await press(".prog-delete", "Delete")
                await press(".prog-delete", "Delete")
                assert names(folder) == []
                await press(".folder-delete", "Delete")
                assert folder not in json.loads(api("GET", f"/user/{USER}/folder/"))["folders"]
                assert errors == []
            finally:
                await browser.close()

    asyncio.run(main())


@pytest.mark.parametrize("method,path", [
    ("PUT", "/folder/F/program/stolen/option/copy/oldfolder/F/oldprogram/original"),
    ("PUT", "/folder/F/program/stolen/option/rename/oldfolder/F/oldprogram/original"),
    ("DELETE", "/folder/spare"),
])
def test_a_request_without_the_token_is_refused(method, path):
    api("PUT", f"/user/{USER}/folder/spare", {"public": True})
    api("PUT", f"/user/{USER}/folder/F/program/original", {"source": "Web VPython 3.2\n"})
    request = urllib.request.Request(f"{BASE}/api/user/{USER}{path}", method=method)
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(request)
    assert refused.value.code == 401
    assert "original" in names("F") and "stolen" not in names("F")
