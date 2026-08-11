"""Fixtures and markers for the test tiers (plan T-20).

Tiers A-C (model, golden, CLI) are pure Python and always run. Tiers D-F need an
EDA toolchain or fw-hdl's Python front end; they are marked ``sv`` / ``fe`` and
skip themselves when the tool is missing, so a clean clone still has a working
test suite.
"""

import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FW_HDL_DIR = os.path.join(REPO_ROOT, "packages", "fw-hdl")
SV_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sv")
SV_GEN_DIR = os.path.join(SV_DIR, "gen")


def _tool(name: str):
    """Resolve a console script, preferring the one beside this interpreter."""
    local = os.path.join(os.path.dirname(sys.executable), name)
    if os.path.exists(local):
        return local
    return shutil.which(name)


DFM = _tool("dfm")
VERILATOR = _tool("verilator")


def pytest_collection_modifyitems(config, items):
    """Skip the toolchain tiers when their tool is absent."""
    no_sv = not (os.path.isdir(FW_HDL_DIR) and DFM)
    try:
        import pyslang  # noqa: F401
        have_pyslang = True
    except ImportError:
        have_pyslang = False
    no_fe = not (have_pyslang and os.path.isdir(FW_HDL_DIR))

    skip_sv = pytest.mark.skip(reason="needs fw-hdl sources and the dv-flow CLI (dfm)")
    skip_fe = pytest.mark.skip(reason="needs pyslang and fw-hdl's Python front end")
    for item in items:
        if no_sv and "sv" in item.keywords:
            item.add_marker(skip_sv)
        if no_fe and "fe" in item.keywords:
            item.add_marker(skip_fe)


@pytest.fixture(scope="session")
def sv_gen_dir():
    """Directory the SV tiers write generated sources into."""
    os.makedirs(SV_GEN_DIR, exist_ok=True)
    return SV_GEN_DIR


@pytest.fixture(scope="session")
def dfm_run():
    """Run a dv-flow task in this repo and return the completed process."""
    def _run(task: str, timeout: int = 900):
        return subprocess.run(
            [DFM, "run", task],
            cwd=REPO_ROOT, capture_output=True, text=True, timeout=timeout,
        )
    return _run


@pytest.fixture
def regen_golden():
    """True when ``PEAKRDL_FW_HDL_REGEN_GOLDEN=1`` -- rewrite instead of compare."""
    return os.environ.get("PEAKRDL_FW_HDL_REGEN_GOLDEN") == "1"
