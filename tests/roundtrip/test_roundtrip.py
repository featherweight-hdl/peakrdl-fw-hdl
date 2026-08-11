"""T-18 / T-19 -- tier F: the front-end round trip.

Run fw-hdl's recognizer (``fw.hdl.fe.reg_mapper``) over the source this exporter
produced and check that the ``RegBlock`` it recovers agrees with the model, field
for field. This is what makes an exported map *lowerable to RTL* rather than only
simulatable, and it is the one property no amount of Python-side testing can
establish on its own.

Needs pyslang and the fw-hdl sources; ``conftest.py`` skips otherwise.
"""

import os
import sys

import pytest

from peakrdl_fw_hdl import fe_compat

import utils

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_STUB = fe_compat.ROOT_STUB
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
FW_HDL_PYTHON = os.path.join(REPO_ROOT, "packages", "fw-hdl", "python")

# every corpus map that is fully representable -- `unsupported` and `bridge` are
# about diagnostics, not about round-tripping
MAPS = ["flat", "fields", "access", "widths", "hier", "arrays", "reuse", "dma"]

pytestmark = pytest.mark.fe


@pytest.fixture(scope="module", autouse=True)
def _fw_hdl_on_path():
    """fw-hdl ships its Python front end in the repo, not as an installed
    distribution."""
    if os.path.isdir(FW_HDL_PYTHON) and FW_HDL_PYTHON not in sys.path:
        sys.path.insert(0, FW_HDL_PYTHON)
    pytest.importorskip("pyslang")


def _export(name, tmp_path):
    package_name = "%s_reg_pkg" % name
    pkg, x = utils.build(name, package_name=package_name)
    path = str(tmp_path / (package_name + ".sv"))
    with open(path, "w") as f:
        f.write(x.render(pkg, package_name + ".sv"))
    return pkg, path


@pytest.mark.parametrize("name", MAPS)
def test_front_end_recovers_the_model(name, tmp_path):
    pkg, path = _export(name, tmp_path)
    problems = fe_compat.check(pkg, [path, ROOT_STUB])
    assert not problems, "%s:\n  %s" % (name, "\n  ".join(problems))


def test_every_emitted_mask_is_constant_foldable(tmp_path):
    """The single-``return`` struct-literal helper form exists precisely so the
    recognizer can fold it. If it ever cannot, the map still simulates but stops
    lowering -- silently. This is the check that would catch that."""
    from fw.hdl.config import FlowConfig
    from fw.hdl.errors import ErrorReporter
    from fw.hdl.fe.reg_mapper import build_reg_blocks

    pkg, path = _export("dma", tmp_path)
    rep = ErrorReporter()
    blocks = build_reg_blocks([path, ROOT_STUB], FlowConfig(), rep)
    assert not rep.has_errors(), rep.report()
    for block in blocks.values():
        for reg in block.registers:
            assert reg.unresolved == (), (block.name, reg.name, reg.unresolved)


def test_channel_array_is_unrolled_by_the_recognizer(tmp_path):
    """The affine ``for (i = 0; i < N; i++)`` form is the only loop the
    recognizer understands, and it is why multi-dimensional arrays are
    linearized into one loop."""
    from fw.hdl.config import FlowConfig
    from fw.hdl.errors import ErrorReporter
    from fw.hdl.fe.reg_mapper import build_reg_blocks

    pkg, path = _export("dma", tmp_path)
    rep = ErrorReporter()
    blocks = build_reg_blocks([path, ROOT_STUB], FlowConfig(), rep)
    top = blocks["dma_regs"]
    assert len(top.subblocks) == 31
    assert [off for off, _b in top.subblocks] == [0x20 + i * 0x20 for i in range(31)]


def test_multidimensional_array_survives(tmp_path):
    pkg, path = _export("arrays", tmp_path)
    problems = fe_compat.check(pkg, [path, ROOT_STUB])
    assert not problems, "\n".join(problems)


def test_check_reports_a_missing_block(tmp_path):
    pkg, path = _export("flat", tmp_path)
    problems = fe_compat.check(pkg, [path, ROOT_STUB], block_name="not_a_block")
    assert problems and "did not recognize" in problems[0]


def test_check_reports_a_parse_failure(tmp_path):
    pkg, path = _export("flat", tmp_path)
    with open(path, "a") as f:
        f.write("\nthis is not systemverilog\n")
    problems = fe_compat.check(pkg, [path, ROOT_STUB])
    assert problems and "could not parse" in problems[0]


# -- T-19: the whole path, RDL -> fw-hdl classes -> RTL ---------------------
@pytest.mark.sv
def test_exported_map_lowers_to_rtl(tmp_path):
    """fw-hdl's `emit/regblock.py` turns the recovered RegBlock into a register
    block module. That the RTL exists *and lints clean* is the proof that an
    exported map is synthesizable, not merely simulatable."""
    import subprocess

    from fw.hdl.config import FlowConfig
    from fw.hdl.emit.regblock import emit_regblock
    from fw.hdl.errors import ErrorReporter
    from fw.hdl.fe.reg_mapper import build_reg_blocks

    from conftest import VERILATOR

    if not VERILATOR:
        pytest.skip("verilator is not available")

    pkg, path = _export("dma", tmp_path)
    rep = ErrorReporter()
    blocks = build_reg_blocks([path, ROOT_STUB], FlowConfig(), rep)
    assert not rep.has_errors(), rep.report()

    for name in ("dma_channel_regs", "dma_regs"):
        sv = emit_regblock(blocks[name])
        assert "module %s_regblock" % name in sv
        assert "s_rdata" in sv and "s_wdata" in sv

        rtl = tmp_path / ("%s_regblock.sv" % name)
        rtl.write_text(sv)
        r = subprocess.run(
            [VERILATOR, "--lint-only", "-Wall", "-Wno-DECLFILENAME",
             "--top-module", "%s_regblock" % name, str(rtl)],
            capture_output=True, text=True)
        assert r.returncode == 0, "%s:\n%s" % (name, r.stderr)
