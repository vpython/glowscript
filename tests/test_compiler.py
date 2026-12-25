"""Python arithmetic through the bundled RapydScript compiler.

Runs the compiler under node, compiles each expression, executes the
JavaScript, and compares with CPython's answer. Both copies are checked:
lib/rapydscript/compiler.js (the source) and package/RScompiler.3.2.min.js,
which is what a "GlowScript 3.2 VPython" program actually loads. The package
is built from lib by build_original_py3.py; a fix to lib alone does not reach
users until the package is rebuilt and committed.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
COMPILERS = {
    "lib": ROOT / "lib" / "rapydscript" / "compiler.js",
    "package-3.2": ROOT / "package" / "RScompiler.3.2.min.js",
}

RUNNER = r"""
// The package is a browser bundle: load it into a vm context, take the
// RapydScript it defines, and run the compiled code in that same context so it
// sees the bundle's built-ins (abs, ...). The lib source is a node module.
function load(path) {
  const body = (js) => '(function(){' + js + '\nreturn [r, x];})()';
  if (!path.endsWith('.min.js')) {
    const m = require(path);
    return { m, run: (js) => new Function('return ' + body(js))() };
  }
  const vm = require('vm');
  const ctx = { console, navigator: { userAgent: 'node' }, document: {}, setTimeout, clearTimeout };
  ctx.window = ctx; ctx.self = ctx; vm.createContext(ctx);
  vm.runInContext(require('fs').readFileSync(path, 'utf8'), ctx);
  return { m: ctx, run: (js) => vm.runInContext(body(js), ctx) };
}
const { m, run } = load(process.argv[1]);
const ec = (m.RapydScript || m).create_embedded_compiler();
const out = {};
for (const expr of JSON.parse(process.argv[2])) {
  try {
    const js = ec.compile('x = 5\nr = ' + expr + '\n', {keep_baselib: false});
    out[expr] = Array.from(run(js));
  } catch (e) {
    out[expr] = String(e);
  }
}
console.log(JSON.stringify(out));
"""


def compile_and_run(compiler, exprs):
    proc = subprocess.run(
        ["node", "-e", RUNNER, str(COMPILERS[compiler]), json.dumps(exprs)],
        capture_output=True, text=True, timeout=60, check=True,
    )
    return json.loads(proc.stdout)


# Repeated sign operators: before the fix, RapydScript printed "- -x" as
# "--x", which is a pre-decrement in JavaScript (a wrong answer that also
# changes x) or, for a literal, a syntax error.
SIGNS = ["- -3", "- -x", "- - -x", "+ +x", "- +x", "+ -x", "-(-x)", "x - -x", "x + +x", "-(- -x)"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("compiler", COMPILERS)
def test_repeated_sign_operators_match_python(compiler):
    x = 5
    expected = {e: [eval(e), x] for e in SIGNS}
    assert compile_and_run(compiler, SIGNS) == expected


# Python's ** binds tighter than a unary operator on its left and groups right
# to left. RapydScript parsed unary minus first and repaired only a bare
# "-x**2" on output, so "-(x+1)**2" came out positive (#170 had hidden this).
POWERS = [
    "-x**2", "-(x)**2", "-(x+1)**2", "-(-x)**2", "- -x**2", "- - -x**2", "-(2)**2",
    "(-x)**2", "-2**2", "(-2)**2", "-x**-2", "2*-x**2", "1 - -x**2", "-x**2**0.5",
    "2**3**2", "2**-1**2", "2**-x", "+x**2", "-(x-3)**2/8", "-x**2 + 1", "-abs(-3)**2",
]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("compiler", COMPILERS)
def test_unary_operators_and_power_match_python(compiler):
    x = 5
    got = compile_and_run(compiler, POWERS)
    wrong = {e: got[e] for e in POWERS
             if not (isinstance(got[e], list) and got[e][1] == x
                     and got[e][0] == pytest.approx(eval(e), rel=1e-12))}
    assert wrong == {}


# A list comprehension is compiled by RapydScript to a plain IIFE. The await
# transform adds await to calls inside it (user functions, and imported helpers
# such as random.randint), which made the whole program a SyntaxError. The
# compiler must make those comprehension IIFEs async and await the call.
GLOW_RUNNER = r"""
const fs = require("fs"), vm = require("vm");
const args = JSON.parse(process.env.GLOW_ARGS);
const ctx = { console, setTimeout, clearTimeout, navigator: { userAgent: "node" },
              document: {}, location: { href: "http://localhost/" } };
ctx.window = ctx; ctx.self = ctx; vm.createContext(ctx);
for (const f of args.files) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
const out = ctx.glowscript_compile(args.src, { lang: "vpython" });
const result = {
  async_comprehensions: (out.match(/\(await \(async function\(\) \{\s*var ρσ_Iter/g) || []).length,
  plain_comprehensions: (/\(\s*function\(\) \{\s*var ρσ_Iter/.test(out)),
};
try {
  new vm.Script(out);
  result.parses = true;
} catch (e) {
  result.parses = false;
  result.error = e.message;
}
console.log(JSON.stringify(result));
"""

GLOW_BUNDLES = [
    ROOT / "package" / "RScompiler.3.2.min.js",
    ROOT / "package" / "compiler.3.2.min.js",
]

GLOW_CASES = [
    # The two cases from the issue: an imported helper and a user function.
    ("from random import randint\nprint([randint(-2, 2) for i in range(20)])\n", 1, False),
    ("def f(a):\n    return a\nprint([f(i) for i in range(3)])\n", 1, False),
    # Nested comprehension: both IIFEs must become async.
    ("def f(a):\n    return a\nprint([[f(j) for j in range(i)] for i in range(3)])\n", 2, False),
    # A built-in-only comprehension has no await and stays a plain IIFE.
    ("from random import random\nprint([random() for i in range(3)])\n", 0, True),
]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("body,async_count,has_plain", GLOW_CASES)
def test_list_comprehension_with_awaited_calls_parses(body, async_count, has_plain):
    import os

    env = os.environ.copy()
    env["GLOW_ARGS"] = json.dumps({
        "files": [str(f) for f in GLOW_BUNDLES],
        "src": "GlowScript 3.2 VPython\n" + body,
    })
    proc = subprocess.run(
        ["node", "-e", GLOW_RUNNER],
        capture_output=True, text=True, timeout=60, check=True, env=env,
    )
    result = json.loads(proc.stdout)
    assert result["parses"] is True, result.get("error")
    assert result["async_comprehensions"] == async_count
    assert result["plain_comprehensions"] is has_plain
