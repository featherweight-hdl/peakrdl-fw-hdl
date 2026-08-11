"""T-4 -- block width selection, padding, and the multi-word diagnostic
(design §4.2)."""

import pytest

from peakrdl_fw_hdl.diagnostics import Codes
from peakrdl_fw_hdl.width_listener import DEFAULT_WIDTH, compute_widths

import utils


def test_block_width_is_the_widest_register_in_the_map():
    pkg, _ = utils.build("widths")
    # fw_reg_block #(W) nests only into a block of the same W, so one width
    # spans the whole map
    assert all(b.width == 64 for b in pkg.blocks)
    assert utils.block(pkg, "widths").stride == 8


def test_narrow_registers_are_padded_into_the_block_word():
    pkg, _ = utils.build("widths")
    d = utils.regdef(pkg, "byte_reg")
    assert d.width == 64
    assert [f.name for f in d.fields] == ["reserved_63_8", "b"]
    assert d.sw_wmask == 0xFF


def test_padding_is_reported():
    _pkg, x = utils.build("widths")
    assert x.diagnostics.counts.get(Codes.PAD) == 3   # 8-, 16- and 32-bit regs


def test_multiword_register_is_detected_and_annotated():
    pkg, x = utils.build("widths")
    assert x.diagnostics.counts.get(Codes.MULTIWORD) == 1
    inst = utils.reg(utils.block(pkg, "widths"), "split_reg")
    assert any("FWH-MULTIWORD" in n for n in inst.notes)


def test_block_width_override():
    pkg, x = utils.build("flat", block_width=64)
    assert utils.block(pkg, "flat").width == 64
    assert x.diagnostics.n_errors == 0
    d = utils.regdef(pkg, "ctrl")
    assert d.width == 64
    assert d.fields[0].name == "reserved_63_10"


def test_block_width_override_narrower_than_the_map_is_an_error():
    with pytest.raises(ValueError, match="narrower than the widest register"):
        utils.build("widths", block_width=32)


def test_width_db_records_every_group():
    root = utils.compile_rdl("hier")
    widths = compute_widths(root.top)
    assert widths.width_db[root.top.get_path()] == 32
    assert all(w == 32 for w in widths.width_db.values())
    assert widths.multiword == []


def test_empty_group_falls_back_to_the_default_width():
    # SystemRDL rejects an empty regfile, so this is the listener's own
    # guard rather than something a corpus file can reach.
    from peakrdl_fw_hdl.width_listener import WidthListener

    class _Stub:
        def get_path(self):
            return "top"

    stub = _Stub()
    wl = WidthListener()
    wl.enter_Addrmap(stub)
    wl.exit_Addrmap(stub)
    assert wl.width_db["top"] == DEFAULT_WIDTH
