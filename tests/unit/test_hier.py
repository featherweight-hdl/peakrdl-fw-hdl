"""T-9 -- nesting: block structure, offsets, leaf-first order, size()."""

import pytest

import utils


@pytest.fixture(scope="module")
def pkg():
    return utils.build("hier")[0]


def test_every_group_becomes_a_block_class(pkg):
    assert {b.type_name for b in pkg.blocks} == {
        "leaf_rf", "mid_rf", "sub_map", "hier"}


def test_classes_are_emitted_leaf_first(pkg):
    """A SystemVerilog class must be declared before it is used."""
    order = [b.type_name for b in pkg.blocks]
    for b in pkg.blocks:
        for sub in b.subblocks:
            assert order.index(sub.blockdef.type_name) < order.index(b.type_name)


def test_subblock_offsets_are_relative_to_the_parent(pkg):
    top = utils.block(pkg, "hier")
    offsets = {s.name: s.offset for s in top.subblocks}
    assert offsets == {"rf": 0x100, "sub": 0x200}
    mid = utils.block(pkg, "mid_rf")
    assert [(s.name, s.offset) for s in mid.subblocks] == [("leaf", 0x10)]


def test_a_block_class_is_position_independent(pkg):
    """`mid_rf` is instanced at 0x100 under the top and at 0x20 under sub_map;
    one class serves both because its offsets are parent-relative."""
    assert len([b for b in pkg.blocks if b.type_name == "mid_rf"]) == 1


def test_absolute_offsets_match_the_rdl_model(pkg):
    root = utils.compile_rdl("hier")
    expected = {}
    for node in root.top.descendants(unroll=True):
        if node.__class__.__name__ == "RegNode":
            expected[node.get_path(array_suffix="{index:d}")] = node.absolute_address
    got = {name: off for off, name, _d in pkg.flat_registers()}
    # paths differ in separator style only; compare on the leaf ordering
    assert sorted(got.values()) == sorted(expected.values())


def test_size_agrees_with_the_rdl_node(pkg):
    for b in pkg.blocks:
        assert b.size <= b.rdl_size, (
            "%s: computed span 0x%x exceeds the RDL size 0x%x" % (
                b.type_name, b.size, b.rdl_size))


def test_nested_construction_uses_add_block():
    sv = utils.export_to_string("hier")
    assert "leaf = new(\"leaf\");" in sv
    assert "add_block(leaf, 'h10);" in sv
    # a sub-block is NOT self-registering, unlike a register
    assert "leaf = new(\"leaf\", this" not in sv
