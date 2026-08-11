"""T-7 -- the access -> mask mapping, one case per row of design §4.4.

This is the specification of the exporter, in executable form. A change here is a
change to what the tool means; a change anywhere else that moves a value here is
a bug until proven otherwise.
"""

import pytest

from peakrdl_fw_hdl.diagnostics import Codes

import utils

# (register, field, sw_write, hw_write, rclr) -- design §4.4
ACCESS_ROWS = [
    # sw = rw, hw = r          -> software writable only
    ("basic", "sw_rw", True, False, False),
    # sw = r,  hw = w          -> hardware writable only
    ("basic", "hw_wo", False, True, False),
    # sw = rw, hw = rw         -> both (hardware wins on overlap)
    ("basic", "sw_hw", True, True, False),
    # sw = r,  hw = r          -> neither: a constant, classified RESERVED
    ("basic", "ro_const", False, False, False),
    # onread = rclr            -> read-to-clear, on top of hw ownership
    ("basic", "roc", False, True, True),
    # hardware-driver properties imply hw_wmask even when `hw` does not
    ("drivers", "with_we", True, True, False),
    ("drivers", "with_wel", True, True, False),
    ("drivers", "with_hwset", True, True, False),
    ("drivers", "with_hwclr", True, True, False),
    # sw = w / rw1 / w1        -> writable, with a fidelity warning
    ("lossy", "write_only", True, False, False),
    ("lossy", "once", True, False, False),
    ("lossy", "wo_once", True, False, False),
    # onwrite transforms and rset degrade to plain writable
    ("transforms", "w1c", True, False, False),
    ("transforms", "w1s", True, False, False),
    ("transforms", "rs", True, False, False),
    # a counter is hardware-driven
    ("transforms", "cnt", False, True, False),
]


@pytest.fixture(scope="module")
def pkg():
    return utils.build("access")[0]


@pytest.mark.parametrize("regname,fieldname,sw,hw,rclr", ACCESS_ROWS,
                         ids=["%s.%s" % (r, f) for r, f, _, _, _ in ACCESS_ROWS])
def test_access_row(pkg, regname, fieldname, sw, hw, rclr):
    f = utils.fields(utils.regdef(pkg, regname))[fieldname]
    assert (f.sw_write, f.hw_write, f.rclr) == (sw, hw, rclr)


def test_masks_are_the_union_of_their_fields(pkg):
    d = utils.regdef(pkg, "basic")
    m = utils.masks(d)
    assert m["sw_wmask"] == 0b1111_0000_0101        # sw_rw, sw_hw, reset_val[11:8]
    assert m["hw_wmask"] == 0b0010_0110             # hw_wo, sw_hw, roc
    assert m["rclr_mask"] == 0b0010_0000            # roc
    assert m["reset"] == 0xA00                      # reset_val = 4'hA at [11:8]


def test_reserved_field_contributes_no_bits(pkg):
    d = utils.regdef(pkg, "basic")
    f = utils.fields(d)["ro_const"]
    assert f.access() == "RESERVED"
    assert d.sw_wmask & f.mask == 0
    assert d.hw_wmask & f.mask == 0


@pytest.mark.parametrize("code,expected", [
    (Codes.WRITE_ONLY, 2),      # write_only (sw=w) and wo_once (sw=w1)
    (Codes.WRITE_ONCE, 2),      # once (sw=rw1) and wo_once (sw=w1)
    (Codes.ONWRITE, 2),         # woclr, woset
    (Codes.ONREAD_RSET, 1),
    (Codes.COUNTER, 1),
])
def test_lossy_rows_are_reported(code, expected):
    _pkg, x = utils.build("access")
    assert x.diagnostics.counts.get(code) == expected


def test_lossy_rows_are_annotated_in_the_source():
    sv = utils.export_to_string("access")
    assert "// UNSUPPORTED: FWH-WRITEONLY" in sv
    assert "// UNSUPPORTED: FWH-ONWRITE" in sv
    assert "// UNSUPPORTED: FWH-RSET" in sv
    assert "// UNSUPPORTED: FWH-COUNTER" in sv


def test_no_comments_drops_the_annotations():
    sv = utils.export_to_string("access", emit_comments=False)
    assert "UNSUPPORTED" not in sv


def test_strict_turns_every_lossy_row_into_an_error():
    _pkg, x = utils.build("access", strict=True)
    assert x.diagnostics.n_errors == 8
    assert x.diagnostics.n_warnings == 0
