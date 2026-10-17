"""T-13 / T-14 -- the SystemVerilog tiers.

Tier D (compile) and tier E (simulate) are the same dv-flow task chain: a
Verilator image over the exported package plus its generated self-checking
testbench, linked against fw-hdl's ``hdl.sv-src``. Compilation alone catches
struct-width mismatches, name collisions, and bad literals; the simulation then
proves the four behavior words actually mean what the model says.

These need Verilator and the fw-hdl sources; ``conftest.py`` skips them otherwise.
"""

import os
import sys

import pytest

import utils

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gen_tb  # noqa: E402

# the corpus maps that get compiled and simulated -- must match tests/sv/flow.yaml
MAPS = ["flat", "fields", "access", "widths", "hier", "arrays", "dma", "split"]


def _generate(rdl: str, gen_dir: str) -> None:
    package_name = "%s_reg_pkg" % rdl
    module_name = "%s_tb" % rdl
    pkg, x = utils.build(rdl, package_name=package_name)
    with open(os.path.join(gen_dir, package_name + ".sv"), "w") as f:
        f.write(x.render(pkg, package_name + ".sv"))
    with open(os.path.join(gen_dir, module_name + ".sv"), "w") as f:
        f.write(gen_tb.generate(pkg, package_name, module_name))


def test_generate_all_sources(sv_gen_dir):
    """Not a check in itself -- it is what the dv-flow tasks consume."""
    for rdl in MAPS:
        _generate(rdl, sv_gen_dir)
    for rdl in MAPS:
        assert os.path.exists(os.path.join(sv_gen_dir, "%s_reg_pkg.sv" % rdl))
        assert os.path.exists(os.path.join(sv_gen_dir, "%s_tb.sv" % rdl))


@pytest.mark.sv
@pytest.mark.parametrize("rdl", MAPS)
def test_compiles_and_simulates(rdl, sv_gen_dir, dfm_run):
    _generate(rdl, sv_gen_dir)
    r = dfm_run("sv.%s" % rdl)
    assert r.returncode == 0, "dfm run sv.%s failed:\n%s\n%s" % (
        rdl, r.stdout, r.stderr)

    log = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "rundir", "peakrdl-fw-hdl.sv.%s" % rdl, "sim.log")
    assert os.path.exists(log), "no simulation log at %s" % log
    with open(log) as f:
        text = f.read()
    assert "[%s_tb] PASS" % rdl in text, text
