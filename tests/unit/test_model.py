"""T-2 -- the intermediate model itself: mask accumulation, ``is_primitive``,
and the stability of ``to_text()`` (the M4 round-trip's comparison target)."""

from peakrdl_fw_hdl.model import (PRIMITIVE_FIELD_NAME, FwBlockDef, FwBlockInst,
                                  FwField, FwPackage, FwRegDef, FwRegInst,
                                  dim_multipliers)

import utils


def _regdef():
    return FwRegDef(
        type_name="ctrl", width=32,
        fields=[
            FwField("reserved_31_10", 31, 10, is_reserved=True),
            FwField("done", 9, 9, hw_write=True, rclr=True),
            FwField("busy", 8, 8, hw_write=True),
            FwField("reserved_7_3", 7, 3, is_reserved=True),
            FwField("mode", 2, 1, sw_write=True, reset=1),
            FwField("ch_en", 0, 0, sw_write=True),
        ])


def test_masks_accumulate_per_field():
    d = _regdef()
    assert d.sw_wmask == 0b111
    assert d.hw_wmask == 0b11_0000_0000
    assert d.rclr_mask == 0b10_0000_0000
    assert d.reset == 0b010
    assert d.full_mask == 0xFFFF_FFFF


def test_access_classification_matches_fw_hdl():
    f = {x.name: x for x in _regdef().fields}
    assert f["reserved_31_10"].access() == "RESERVED"
    assert f["done"].access() == "ROC"
    assert f["busy"].access() == "RO"
    assert f["ch_en"].access() == "RW"
    assert FwField("x", 0, 0, sw_write=True, hw_write=True).access() == "RW/hw"


def test_primitive_type_has_no_typedef():
    prim = FwRegDef(type_name="word", width=32, is_primitive=True,
                    fields=[FwField(PRIMITIVE_FIELD_NAME, 31, 0, sw_write=True)])
    assert prim.sv_type == "bit [31:0]"
    assert _regdef().sv_type == "ctrl_t"


def test_layout_signature_distinguishes_layouts():
    a = _regdef()
    b = _regdef()
    assert a.layout_signature() == b.layout_signature()
    b.fields[-1] = FwField("ch_en", 0, 0, sw_write=False)
    assert a.layout_signature() != b.layout_signature()


def test_array_element_offsets_are_row_major():
    inst = FwRegInst("grid", 0x80, _regdef(), array_dims=(3, 4), array_stride=4)
    sites = inst.element_offsets()
    assert len(sites) == 12
    assert sites[0] == ("0_0", 0x80)
    assert sites[4] == ("1_0", 0x90)
    assert sites[-1] == ("2_3", 0x80 + 11 * 4)


def test_dim_multipliers():
    assert dim_multipliers((3, 4), 4) == [16, 4]
    assert dim_multipliers((5,), 8) == [8]


def test_compute_size_is_the_fw_reg_block_high_water_mark():
    d = _regdef()
    leaf = FwBlockDef("leaf", 32, regs=[FwRegInst("a", 0, d), FwRegInst("b", 4, d)])
    leaf.size = leaf.compute_size()
    assert leaf.size == 8

    top = FwBlockDef(
        "top", 32,
        regs=[FwRegInst("g", 0, d)],
        subblocks=[FwBlockInst("ch", 0x20, leaf, array_dims=(4,), array_stride=0x20)])
    top.size = top.compute_size()
    # the last sub-block ends at its base + its own size, not at the next stride
    # boundary -- exactly what fw_reg_block::add_block bumps to
    assert top.size == 0x20 + 3 * 0x20 + leaf.size


def test_to_text_matches_the_regblock_dump_format():
    d = _regdef()
    top = FwBlockDef("top", 32, regs=[FwRegInst("ctrl", 0, d)])
    top.size = top.compute_size()
    pkg = FwPackage(name="p", blocks=[top], top=top)
    assert pkg.to_text() == "\n".join([
        "regblock top size=0x4",
        "  0x0000 ctrl.reserved_31_10 [31:10] RESERVED reset=0x0",
        "  0x0000 ctrl.done [9:9] ROC reset=0x0",
        "  0x0000 ctrl.busy [8:8] RO reset=0x0",
        "  0x0000 ctrl.reserved_7_3 [7:3] RESERVED reset=0x0",
        "  0x0000 ctrl.mode [2:1] RW reset=0x1",
        "  0x0000 ctrl.ch_en [0:0] RW reset=0x0",
    ])


def test_to_text_of_a_real_map_is_stable():
    pkg, _ = utils.build("flat")
    assert pkg.to_text().splitlines()[0] == "regblock flat size=0x14"
    assert "  0x0008 scratch.value [31:0] RW reset=0xdeadbeef" in pkg.to_text()
