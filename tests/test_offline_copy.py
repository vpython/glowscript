"""The offline version ships its own copy of the current library, twice: in its folder and in its zip."""
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
OFFLINE = ROOT / "GlowScriptOffline"
LIBRARIES = ["glow", "RSrun", "RScompiler", "compiler", "symbols"]


@pytest.mark.parametrize("name", LIBRARIES)
def test_the_folder_has_the_current_library(name):
    name = f"{name}.3.2.min.js"
    same = (OFFLINE / "glowscript_libraries" / name).read_bytes() == (ROOT / "package" / name).read_bytes()
    assert same, f"copy package/{name} to GlowScriptOffline/glowscript_libraries"


def test_the_zip_matches_the_folder():
    with zipfile.ZipFile(ROOT / "GlowScriptOffline3.2.zip") as z:
        behind = [n for n in z.namelist() if not n.endswith("/") and (ROOT / n).is_file() and z.read(n) != (ROOT / n).read_bytes()]
    assert behind == [], "rebuild GlowScriptOffline3.2.zip"
