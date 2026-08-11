"""T-10 -- arrays: loop vs unrolled, offset arithmetic, instance names, and the
2-D linearization (design §4.1)."""

import re

import pytest

import utils


@pytest.fixture(scope="module")
def pkg():
    return utils.build("arrays")[0]


@pytest.fixture(scope="module")
def sv():
    return utils.export_to_string("arrays")


def _inst(pkg, name):
    top = utils.block(pkg, "arrays")
    for i in list(top.regs) + list(top.subblocks):
        if i.name == name:
            return i
    raise KeyError(name)


def test_array_geometry_comes_from_the_rdl_model(pkg):
    assert _inst(pkg, "buf_i").array_dims == (8,)
    assert _inst(pkg, "buf_i").array_stride == 4
    assert _inst(pkg, "grid").array_dims == (3, 4)
    assert _inst(pkg, "ch").array_dims == (4,)
    assert _inst(pkg, "ch").array_stride == 0x10


def test_unroll_threshold_selects_the_form(pkg):
    assert _inst(pkg, "buf_i").unrolled is False      # 8 >= 4
    assert _inst(pkg, "pair").unrolled is True        # 2 <  4
    assert _inst(pkg, "ch").unrolled is False
    assert _inst(pkg, "pairblk").unrolled is True


def test_unroll_threshold_is_configurable():
    pkg, _ = utils.build("arrays", unroll_below=1)
    assert _inst(pkg, "pair").unrolled is False
    pkg, _ = utils.build("arrays", unroll_below=100)
    assert _inst(pkg, "buf_i").unrolled is True


def test_every_element_offset_matches_the_rdl_absolute_address(pkg):
    root = utils.compile_rdl("arrays")
    expected = sorted(
        n.absolute_address for n in root.top.descendants(unroll=True)
        if n.__class__.__name__ == "RegNode")
    got = sorted(off for off, _n, _d in pkg.flat_registers())
    assert got == expected


def test_two_dimensional_names_keep_the_rdl_indices(pkg):
    names = [n for _o, n, _d in pkg.flat_registers() if n.startswith("grid")]
    assert names[:5] == ["grid0_0", "grid0_1", "grid0_2", "grid0_3", "grid1_0"]
    assert names[-1] == "grid2_3"


def test_looped_array_emits_a_single_affine_loop(sv):
    assert "for (int i = 0; i < 8; i++) begin" in sv
    assert "buf_i[i] = new($sformatf(\"buf_i%0d\", i), this, 'h0 + i*'h4);" in sv


def test_two_dimensional_array_is_linearized_to_one_loop(sv):
    assert "for (int i = 0; i < 12; i++) begin" in sv
    assert 'grid[i] = new($sformatf("grid%0d_%0d", i/4, i%4), this, \'h80 + i*\'h4);' in sv
    # exactly one loop per array -- nested loops would compile but not lower
    assert len(re.findall(r"for \(int i = 0;", sv)) == 3


def test_unrolled_array_lists_its_elements(sv):
    assert 'pair[0] = new("pair0", this, \'h40' in sv
    assert 'pair[1] = new("pair1", this, \'h44' in sv
    assert "for (int i = 0; i < 2; i++)" not in sv


def test_block_array_uses_add_block_in_the_loop(sv):
    assert 'ch[i] = new($sformatf("ch%0d", i));' in sv
    assert "add_block(ch[i], 'h100 + i*'h10);" in sv


def test_array_declaration_is_flat(sv):
    """A multi-dimensional RDL array is one flat SV array of the total size."""
    assert re.search(r"fw_reg #\(bit \[31:0\]\)\s+grid\[12\];", sv)
    assert re.search(r"chan_rf\s+ch\[4\];", sv)
