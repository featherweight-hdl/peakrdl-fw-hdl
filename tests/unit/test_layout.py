"""T-5 -- struct layout: reserved-slot insertion, MSB-first order, and the
primitive-type path (design §4.3)."""

import pytest

from peakrdl_fw_hdl.build import _is_primitive
from peakrdl_fw_hdl.model import PRIMITIVE_FIELD_NAME

import utils


@pytest.fixture(scope="module")
def pkg():
    return utils.build("fields")[0]


def _names(d):
    return [f.name for f in d.fields]


def test_layout_covers_exactly_the_word(pkg):
    for _off, _name, d in pkg.flat_registers():
        assert sum(f.width for f in d.fields) == d.width
        # and the members tile the word without overlap
        covered = 0
        for f in d.fields:
            assert covered & f.mask == 0
            covered |= f.mask
        assert covered == d.full_mask


def test_members_are_msb_first(pkg):
    for _off, _name, d in pkg.flat_registers():
        msbs = [f.msb for f in d.fields]
        assert msbs == sorted(msbs, reverse=True)


def test_full_coverage_needs_no_reserved_slot(pkg):
    assert _names(utils.regdef(pkg, "full")) == ["hi", "lo"]


def test_gap_at_the_bottom(pkg):
    assert _names(utils.regdef(pkg, "gap_low")) == ["f", "reserved_3_0"]


def test_gap_at_the_top(pkg):
    assert _names(utils.regdef(pkg, "gap_high")) == ["reserved_31_8", "f"]


def test_interior_and_single_bit_gaps(pkg):
    assert _names(utils.regdef(pkg, "gap_mid")) == [
        "d", "reserved_18", "c", "reserved_16", "b", "reserved_7_4", "a"]


def test_reserved_slots_carry_no_mask_bits(pkg):
    d = utils.regdef(pkg, "gap_mid")
    reserved = sum(f.mask for f in d.fields if f.is_reserved)
    assert d.sw_wmask & reserved == 0
    assert d.hw_wmask & reserved == 0
    assert d.rclr_mask & reserved == 0


def test_single_full_width_field_is_primitive(pkg):
    d = utils.regdef(pkg, "whole")
    assert d.is_primitive
    assert d.sv_type == "bit [31:0]"
    # fw-hdl's front end calls that one field `value`; the model says so too, so
    # a round-trip dump compares equal
    assert _names(d) == [PRIMITIVE_FIELD_NAME]
    assert d.fields[0].orig_name == "data"
    assert d not in pkg.structs


def test_fieldless_register_is_primitive():
    # SystemRDL rejects a register with no fields, so this path is only
    # reachable from the model side -- but it is the same rule.
    assert _is_primitive([], 32) is True


def test_narrow_register_in_a_wide_block_is_not_primitive():
    pkg, _ = utils.build("widths")
    d = utils.regdef(pkg, "word_reg")     # 32-bit register in a 64-bit block
    assert not d.is_primitive
    assert _names(d) == ["reserved_63_32", "wd"]


def test_reserved_name_collision_gets_suffixed():
    # a user field named exactly what the padding slot above it wants to be called
    import textwrap
    import tempfile
    import os
    from systemrdl import RDLCompiler
    from peakrdl_fw_hdl import FwHdlExporter

    src = textwrap.dedent("""
        addrmap collide {
            reg {
                field { sw = rw; hw = r; } reserved_31_1[0:0];
            } r0 @ 0x0;
        };
    """)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "collide.rdl")
        with open(path, "w") as f:
            f.write(src)
        rdlc = RDLCompiler()
        rdlc.compile_file(path)
        pkg = FwHdlExporter().build(rdlc.elaborate(), package_name="p")
    names = _names(utils.regdef(pkg, "r0"))
    assert names == ["reserved_31_1_r", "reserved_31_1"]
