"""Long captions wrap, and a slider tells screen readers whether it can be used."""
import asyncio

import pytest
from test_editor import BASE, async_playwright

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<script src="/lib/jquery/2.1/jquery.min.js"></script><script src="/lib/jquery/2.1/jquery-ui.custom.min.js"></script>
<script src="/package/glow.3.2.min.js"></script></head><body><div id="glowscript" style="width:400px"></div><script>
window.__context = { glowscript_container: $("#glowscript") };
var scene = canvas({ width: 300, height: 100 });
sphere();  // the title and caption appear once there is something to draw
PROGRAM
</script></body></html>"""


def run(browser_name, program, look):
    async def main():
        async with async_playwright() as p:
            browser = await getattr(p, browser_name).launch()
            try:
                page = await browser.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                await page.route("**/small-program", lambda r: r.fulfill(body=PAGE.replace("PROGRAM", program), content_type="text/html"))
                await page.goto(f"{BASE}/small-program")
                found = await page.evaluate(look)
                assert errors == []
                return found
            finally:
                await browser.close()

    return asyncio.run(main())


# Not Firefox: in the test container it has no WebGL.
browsers = pytest.mark.parametrize("browser_name", ["chromium", "webkit"])


@browsers
@pytest.mark.parametrize("place", ["title", "caption"])
def test_long_text_wraps_and_keeps_its_spacing(browser_name, place):
    program = f"""scene.append_to_{place}('<span id="long">' + 'word '.repeat(60) + '</span>\\n<span id="a">a</span>     <span id="b">b</span>');"""
    found = run(browser_name, program, """() => {
        const box = (id) => document.getElementById(id).getBoundingClientRect(), long = box("long");
        return { right: long.right, edge: document.querySelector("#glowscript").getBoundingClientRect().right,
                 newLine: box("a").top >= long.bottom - 2, gap: box("b").left - box("a").right };
    }""")
    assert found["right"] <= found["edge"] + 1, "the text runs past the edge"
    assert found["newLine"], "a line break in the text was lost"
    assert found["gap"] > 12, "repeated spaces were lost"


@browsers
def test_a_slider_handle_says_whether_it_is_disabled(browser_name):
    program = """
var one = slider({ bind: function () {} }), two = slider({ bind: function () {}, disabled: true });
window.states = [];
function note() { states.push([...document.querySelectorAll(".ui-slider-handle")].map((x) => x.getAttribute("aria-disabled"))); }
note(); one.disabled = true; two.disabled = false; note();"""
    assert run(browser_name, program, "() => window.states") == [["false", "true"], ["true", "false"]]


@browsers
def test_a_choice_box_stays_wide_enough_for_its_choices(browser_name):
    """Programs ask for narrow boxes and rely on the choices keeping them wide."""
    program = """
var box = fieldset({ legend: "Pick one", width: 100 });
for (const name of ["first", "second", "third"]) radio({ bind: function () {}, text: name + " ", name: "g", pos: box.pos });
var wide = fieldset({ legend: "Wide", width: 300 });
var narrow = fieldset({ legend: "Many", width: 100 });
for (let i = 0; i < 20; i++) radio({ bind: function () {}, text: "choice ", name: "h", pos: narrow.pos });"""
    found = run(browser_name, program, """() => {
        const boxes = [...document.querySelectorAll("fieldset")], tops = [...boxes[0].querySelectorAll("input")].map((x) => Math.round(x.getBoundingClientRect().top));
        return { lines: new Set(tops).size, wide: boxes[1].getBoundingClientRect().width, right: boxes[2].getBoundingClientRect().right,
                 edge: document.querySelector("#glowscript").getBoundingClientRect().right };
    }""")
    assert found["lines"] == 1, "the choices no longer fit on one line"
    assert found["wide"] >= 300, "a width the program asked for was ignored"
    assert found["right"] <= found["edge"] + 1, "a long row of choices runs past the edge"
