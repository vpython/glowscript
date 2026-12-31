"""Sliders fit the page and are easy to grab, and the focused control is easy to see."""
from pathlib import Path

import pytest
import test_captions_and_sliders as page

# docker-compose.yml puts these two here. Programs that run or are exported use
# the first; the offline version has its own copy.
STYLES = Path("/styles")


@pytest.fixture(params=["site", "offline"])
def styled(request, monkeypatch):
    css = (STYLES / f"{request.param}.css").read_text()
    monkeypatch.setattr(page, "PAGE", page.PAGE.replace("<head>", "<head><style>" + css + "</style>")
                        .replace('<div id="glowscript"', '<div id="glowscript" class="glowscript"'))


BOXES = """() => {
    const box = (x) => { const r = x.getBoundingClientRect(); return { left: r.left, right: r.right, width: r.width, height: r.height, x: r.left + r.width / 2, y: r.top + r.height / 2, bottom: r.bottom }; };
    return { edge: box(document.querySelector("#glowscript")).right,
             sliders: [...document.querySelectorAll(".ui-slider")].map((s) => ({ asked: parseFloat(s.style.width), track: box(s), handle: box(s.querySelector(".ui-slider-handle")) })) };
}"""


@page.browsers
def test_a_long_slider_fits_the_page(styled, browser_name):
    found = page.run(browser_name, """slider({ bind: function () {}, length: 900, min: 0, max: 10, value: 10 });
slider({ bind: function () {}, length: 200 });""", BOXES)
    long, short = found["sliders"]
    assert long["handle"]["right"] <= found["edge"] + 0.5, "the handle runs past the edge of the page"
    assert short["track"]["width"] == pytest.approx(short["asked"] + 2, abs=1), "a slider that already fits changed length"


@page.browsers
def test_slider_handles_are_large_and_centered(styled, browser_name):
    found = page.run(browser_name, """slider({ bind: function () {}, min: 0, max: 10, value: 5 });
slider({ bind: function () {}, min: 0, max: 10, value: 5, vertical: true });""", BOXES)
    for one in found["sliders"]:
        assert (one["handle"]["width"], one["handle"]["height"]) == (24, 24)
        assert one["handle"]["x"] == pytest.approx(one["track"]["x"], abs=1)
        assert one["handle"]["y"] == pytest.approx(one["track"]["y"], abs=1)


@page.browsers
def test_the_focus_outline_stands_clear_of_the_control(styled, browser_name):
    found = page.run(browser_name, "button({ bind: function () {}, text: 'Run' });", """() => {
        const b = document.querySelector("#glowscript button"); b.focus(); const s = getComputedStyle(b);
        return [s.outlineStyle, s.outlineWidth, s.outlineColor, s.outlineOffset];
    }""")
    assert found == ["solid", "3px", "rgb(0, 4, 255)", "2px"]


@page.browsers
def test_handles_of_stacked_sliders_do_not_touch(styled, browser_name):
    found = page.run(browser_name, """slider({ bind: function () {}, length: 200 }); wtext({ text: "one\\n" });
slider({ bind: function () {}, length: 200 }); wtext({ text: "two\\n" });
slider({ bind: function () {}, length: 200, top: 40 });""", BOXES)
    one, two, three = [s["handle"] for s in found["sliders"]]
    assert two["y"] - one["y"] >= 25, "the handles touch"
    assert three["y"] - two["y"] >= 50, "a top margin the program asked for was ignored"


@page.browsers
def test_slider_lengths_are_unchanged(styled, browser_name):
    """200 less the margins the library has always taken off, plus the border."""
    found = page.run(browser_name, "slider({ bind: function () {}, length: 200 }); slider({ bind: function () {}, length: 200, vertical: true });", BOXES)
    flat, upright = [s["track"] for s in found["sliders"]]
    assert (flat["width"], upright["height"]) == (154, 170)
