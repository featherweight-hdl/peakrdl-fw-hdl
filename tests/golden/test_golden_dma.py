"""T-12 -- the M2 exit criterion.

Export ``dma.rdl`` and compare the *model* (not the text) against the hand-written
``packages/fw-hdl/tests/reg_dma/dma_regmap.svh`` + ``reg_dma_pkg.sv``, transcribed
below. This is the best available check that the exporter emits what a person
would have written.

Two divergences are deliberate and asserted as such:

* the hand-written map leaves ``sw_wmask`` at its all-ones default on ``sz`` and
  the address registers, so software may write their reserved bits. The RDL has
  no field there, so the exporter masks them off. The exporter is stricter.
* ``stop`` is ``sw = w`` in the RDL, which fw-hdl cannot express; it degrades to
  ordinarily writable, which is what the hand-written map does too.
"""

import pytest

import utils

W = 32

# ---- transcribed from reg_dma_pkg.sv: dma_ch_csr_t, MSB-first ---------------
CSR_LAYOUT = [
    ("reserved_31_23", 31, 23),
    ("int_chk_done", 22, 22), ("int_done", 21, 21), ("int_err", 20, 20),
    ("ine_chk_done", 19, 19), ("ine_done", 18, 18), ("ine_err", 17, 17),
    ("rest_en", 16, 16), ("prio", 15, 13),
    ("err", 12, 12), ("done", 11, 11), ("busy", 10, 10), ("stop", 9, 9),
    ("sz_wb", 8, 8), ("use_ed", 7, 7), ("ars", 6, 6), ("mode", 5, 5),
    ("inc_src", 4, 4), ("inc_dst", 3, 3), ("src_sel", 2, 2), ("dst_sel", 1, 1),
    ("ch_en", 0, 0),
]

# ---- transcribed from dma_regmap.svh: the three csr mask helpers ------------
CSR_HW_WMASK_BITS = ["busy", "done", "err", "int_chk_done", "int_done", "int_err"]
CSR_SW_WMASK_BITS = ["ine_chk_done", "ine_done", "ine_err", "rest_en", "prio",
                     "stop", "sz_wb", "use_ed", "ars", "mode", "inc_src",
                     "inc_dst", "src_sel", "dst_sel", "ch_en"]
CSR_RCLR_BITS = ["int_chk_done", "int_done", "int_err", "err"]

# ---- the channel register file, offsets from dma_regmap.svh ----------------
CHANNEL_REGS = [
    ("csr", 0x00), ("sz", 0x04), ("a0", 0x08), ("am0", 0x0C),
    ("a1", 0x10), ("am1", 0x14), ("desc", 0x18), ("swptr", 0x1C),
]
GLOBAL_REGS = [
    ("csr", 0x00), ("int_msk_a", 0x04), ("int_msk_b", 0x08),
    ("int_src_a", 0x0C), ("int_src_b", 0x10),
]
NCH = 31
CH_BASE = 0x20
CH_STRIDE = 0x20


@pytest.fixture(scope="module")
def pkg():
    return utils.build("dma", package_name="dma_reg_pkg")[0]


def _mask_of(layout, names):
    m = 0
    for name, msb, lsb in layout:
        if name in names:
            m |= ((1 << (msb - lsb + 1)) - 1) << lsb
    return m


def test_csr_field_layout_matches_the_hand_written_struct(pkg):
    d = utils.regdef(pkg, "ch0.csr")
    assert [(f.name, f.msb, f.lsb) for f in d.fields] == CSR_LAYOUT


def test_csr_masks_match_the_hand_written_helpers(pkg):
    d = utils.regdef(pkg, "ch0.csr")
    assert d.hw_wmask == _mask_of(CSR_LAYOUT, CSR_HW_WMASK_BITS)
    assert d.sw_wmask == _mask_of(CSR_LAYOUT, CSR_SW_WMASK_BITS)
    assert d.rclr_mask == _mask_of(CSR_LAYOUT, CSR_RCLR_BITS)
    assert d.reset == 0


def test_channel_register_offsets(pkg):
    blk = utils.block(pkg, "dma_channel_regs")
    assert [(r.name, r.offset) for r in blk.regs] == CHANNEL_REGS
    assert blk.size == 0x20


def test_address_mask_registers_reset_all_ones_above_bit_two(pkg):
    """`am0`/`am1` are `.reset(32'hFFFF_FFFC)` in the hand-written map."""
    for name in ("am0", "am1"):
        d = utils.regdef(pkg, "ch0." + name)
        assert d.reset == 0xFFFF_FFFC
        assert d.sw_wmask == 0xFFFF_FFFC
    for name in ("a0", "a1"):
        assert utils.regdef(pkg, "ch0." + name).reset == 0


def test_plain_word_registers_use_the_primitive_type(pkg):
    for name in ("desc", "swptr"):
        d = utils.regdef(pkg, "ch0." + name)
        assert d.is_primitive and d.sv_type == "bit [31:0]"
        assert (d.reset, d.sw_wmask, d.hw_wmask, d.rclr_mask) == (0, 0xFFFF_FFFF, 0, 0)


def test_top_level_globals(pkg):
    blk = utils.block(pkg, "dma_regs")
    assert [(r.name, r.offset) for r in blk.regs] == GLOBAL_REGS
    for name in ("int_src_a", "int_src_b"):
        d = utils.regdef(pkg, name)
        # `.hw_wmask('1), .rclr_mask('1)` with sw_wmask left at its default
        assert (d.sw_wmask, d.hw_wmask, d.rclr_mask) == (0xFFFF_FFFF,) * 3


def test_channel_array_geometry(pkg):
    blk = utils.block(pkg, "dma_regs")
    assert len(blk.subblocks) == 1
    ch = blk.subblocks[0]
    assert (ch.name, ch.offset, ch.array_dims, ch.array_stride) == (
        "ch", CH_BASE, (NCH,), CH_STRIDE)
    assert ch.unrolled is False
    assert blk.size == CH_BASE + (NCH - 1) * CH_STRIDE + 0x20


def test_every_channel_register_lands_where_the_hand_written_map_puts_it(pkg):
    sites = {name: off for off, name, _d in pkg.flat_registers()}
    for i in range(NCH):
        for name, off in CHANNEL_REGS:
            assert sites["ch%d.%s" % (i, name)] == CH_BASE + i * CH_STRIDE + off


def test_the_generated_constructor_reads_like_the_hand_written_one(pkg):
    sv = utils.export_to_string("dma", package_name="dma_reg_pkg")
    assert "class dma_channel_regs extends fw_reg_block #(32);" in sv
    assert "class dma_regs extends fw_reg_block #(32);" in sv
    assert "for (int i = 0; i < 31; i++) begin" in sv
    assert 'ch[i] = new($sformatf("ch%0d", i));' in sv
    assert "add_block(ch[i], 'h20 + i*'h20);" in sv
    assert ".hw_wmask('1), .rclr_mask('1)" in sv


def test_the_exporter_is_stricter_about_reserved_bits(pkg):
    """Deliberate divergence: the hand-written `sz` leaves sw_wmask at '1, which
    lets software write bits no field owns. The RDL says those bits are unclaimed
    and the exporter masks them off."""
    d = utils.regdef(pkg, "ch0.sz")
    assert d.sw_wmask == 0x01FF_0FFF          # chk_sz[24:16] | tot_sz[11:0]
    assert d.sw_wmask != 0xFFFF_FFFF


def test_write_only_stop_bit_is_reported(pkg):
    from peakrdl_fw_hdl.diagnostics import Codes
    _pkg, x = utils.build("dma")
    assert x.diagnostics.counts.get(Codes.WRITE_ONLY) == 1
