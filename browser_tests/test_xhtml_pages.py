"""Exported programs also run in e-books, whose readers serve the page as XHTML.

XHTML is strict: markup such as <span id=5> or &nbsp; is an error, and any "disabled"
attribute, even disabled="false", disables a control. A program must behave there as it
does on an ordinary HTML page.
"""
import asyncio

import pytest
from test_editor import BASE, async_playwright

PAGE = """<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Exported program</title><meta charset="utf-8" />
<script src="/lib/jquery/2.1/jquery.min.js"></script><script src="/lib/jquery/2.1/jquery-ui.custom.min.js"></script>
<script src="/package/glow.3.2.min.js"></script></head><body><div id="glowscript"></div><script src="/exported-program.js"></script></body></html>"""

PROGRAM = """
window.__context = { glowscript_container: $("#glowscript") };
var ran = [];
function say(what) { return function () { ran.push(what); }; }
var scene = canvas({ width: 200, height: 100 });
var run = button({ text: "Run", bind: function () { ran.push("run"); run.text = "Pause"; status.text = "a&nbsp;b<br>c"; } });
var status = wtext({ text: "ready&nbsp;<b>now</b>" });
var off = button({ text: "Off", bind: say("off"), disabled: true });
var back = button({ text: "Back", bind: say("back"), disabled: true });
back.disabled = false;
slider({ bind: say("slider") });
checkbox({ text: "box&nbsp;", bind: say("checkbox") });
radio({ text: "radio", bind: say("radio") });
winput({ bind: say("winput"), type: "string" });
menu({ choices: ["one", "two"], bind: say("menu") });
scene.append_to_caption("line<br>&omega;");
scene.title = "A&nbsp;title";
window.finished = true;
"""

REPORT = """() => {
    const all = (s) => [...document.querySelectorAll("#glowscript " + s)];
    return {
        finished: window.finished === true,
        controls: all("button, input, select").map((x) => [x.localName, x.type, x.disabled]),
        sliders: all(".ui-slider").length, breaks: all("br").length, bold: all("b").length,
        text: document.querySelector("#glowscript").textContent, ran: window.ran };
}"""


# Not Firefox: in the test container it has no WebGL.
@pytest.mark.parametrize("browser_name", ["chromium", "webkit"])
def test_a_program_behaves_the_same_on_an_xhtml_page(browser_name):
    async def look(browser, content_type):
        page = await browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e).split("\n")[0]))
        await page.route("**/exported-program", lambda r: r.fulfill(body=PAGE, content_type=content_type + "; charset=utf-8"))
        await page.route("**/exported-program.js", lambda r: r.fulfill(body=PROGRAM, content_type="text/javascript; charset=utf-8"))
        await page.goto(f"{BASE}/exported-program")
        assert await page.evaluate("document.contentType") == content_type
        before = await page.evaluate(REPORT)
        await page.evaluate("""() => document.querySelectorAll(
            "#glowscript button, #glowscript input[type=checkbox]").forEach((x) => x.click())""")
        after = await page.evaluate(REPORT)
        await page.close()
        return {"errors": errors, "before": before, "after": after}

    async def main():
        async with async_playwright() as p:
            browser = await getattr(p, browser_name).launch()
            try:
                return await look(browser, "text/html"), await look(browser, "application/xhtml+xml")
            finally:
                await browser.close()

    html, xhtml = asyncio.run(main())
    assert html["errors"] == [] and html["before"]["finished"]
    assert html["after"]["ran"] == ["run", "back", "checkbox"]
    assert xhtml == html
