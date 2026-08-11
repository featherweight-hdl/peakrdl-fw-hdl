"""T-15 -- the address map the generated block decodes.

``fw_reg_block::lookup`` matches registers by exact offset and then recurses into
sub-blocks by range, so what matters is that every register in the RDL model has
exactly one offset in the emitted map and that no two collide. The simulated half
of this check is the generated testbench (tests/sv), which reads every sampled
offset back; here it is proved for *every* offset, on the model.
"""

import pytest

import utils

MAPS = ["flat", "fields", "access", "widths", "hier", "arrays", "reuse", "dma"]


@pytest.mark.parametrize("name", MAPS)
def test_no_two_registers_share_an_offset(name):
    pkg, _ = utils.build(name)
    sites = pkg.flat_registers()
    offsets = [off for off, _n, _d in sites]
    assert len(offsets) == len(set(offsets)), "collision in %s" % name


@pytest.mark.parametrize("name", MAPS)
def test_every_rdl_register_appears_exactly_once(name):
    pkg, _ = utils.build(name)
    root = utils.compile_rdl(name)
    expected = sorted(
        n.absolute_address for n in root.top.descendants(unroll=True)
        if n.__class__.__name__ == "RegNode" and not n.is_virtual)
    got = sorted(off for off, _n, _d in pkg.flat_registers())
    assert got == expected


@pytest.mark.parametrize("name", MAPS)
def test_offsets_are_word_aligned(name):
    pkg, _ = utils.build(name)
    stride = pkg.top.stride
    for off, path, _d in pkg.flat_registers():
        assert off % stride == 0, "%s: %s at 0x%x is not %d-byte aligned" % (
            name, path, off, stride)


@pytest.mark.parametrize("name", MAPS)
def test_every_register_lies_inside_the_block_span(name):
    pkg, _ = utils.build(name)
    for off, path, _d in pkg.flat_registers():
        assert 0 <= off < pkg.top.size, "%s: %s at 0x%x is outside size 0x%x" % (
            name, path, off, pkg.top.size)


def test_a_gap_in_the_map_stays_a_gap():
    """`dma` deliberately leaves 0x14..0x1f unmapped between the globals and the
    first channel; nothing may be emitted there."""
    pkg, _ = utils.build("dma")
    offsets = {off for off, _n, _d in pkg.flat_registers()}
    assert not (offsets & set(range(0x14, 0x20)))
