"""T-11 -- type reuse under both naming policies, and the layout-signature guard."""

import pytest

from peakrdl_fw_hdl.diagnostics import Codes

import utils


def test_lexical_emits_one_definition_per_rdl_type():
    sv = utils.export_to_string("reuse")
    assert sv.count("class bank_rf extends") == 1
    assert sv.count("typedef struct packed") == 3   # cfg, and the two sized_reg


def test_hier_emits_one_definition_per_instance():
    sv = utils.export_to_string("reuse", reuse_class_definitions=False)
    assert sv.count("class reuse__a extends") == 1
    assert sv.count("class reuse__b extends") == 1
    assert "class bank_rf extends" not in sv


def test_reused_class_is_instanced_twice():
    pkg, _ = utils.build("reuse")
    top = utils.block(pkg, "reuse")
    assert [s.blockdef.type_name for s in top.subblocks] == ["bank_rf", "bank_rf"]
    assert top.subblocks[0].blockdef is top.subblocks[1].blockdef


def test_a_parameterized_type_does_not_collapse():
    """Two parameterizations have different layouts, so they must not share a
    struct -- the compiler's type name keeps them apart."""
    pkg, x = utils.build("reuse")
    names = {d.type_name for d in pkg.structs}
    sized = {n for n in names if n.startswith("sized_reg")}
    assert len(sized) == 2
    assert not x.diagnostics.has_code(Codes.REUSE)

    narrow = utils.regdef(pkg, "narrow")
    wide = utils.regdef(pkg, "wide")
    assert narrow.sw_wmask == 0xFF
    assert wide.sw_wmask == 0xFFFF
    assert narrow.layout_signature() != wide.layout_signature()


def test_layout_guard_fires_when_one_name_reaches_two_layouts():
    """The guard is defensive -- the compiler's naming normally prevents this --
    so it is exercised directly."""
    from peakrdl_fw_hdl.build import Builder
    from peakrdl_fw_hdl.diagnostics import Diagnostics
    from peakrdl_fw_hdl.model import FwField, FwRegDef

    diag = Diagnostics()
    root = utils.compile_rdl("flat")
    b = Builder(root.top, "p", diag)
    b.width = 32
    b._regdefs["flat__ctrl"] = FwRegDef(
        type_name="flat__ctrl", width=32,
        fields=[FwField("other", 31, 0, sw_write=True)])

    reg = [n for n in root.top.children() if n.inst_name == "ctrl"][0]
    b._build_regdef(reg)
    assert diag.has_code(Codes.REUSE)
    assert diag.n_errors == 1
