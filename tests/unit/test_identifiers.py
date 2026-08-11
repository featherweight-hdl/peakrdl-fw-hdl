"""T-3 -- identifier hygiene and the two type-naming policies."""

import pytest

from peakrdl_fw_hdl.identifiers import (SV_KEYWORDS, NameAllocator, TypeNamer,
                                        normalize, sv_ident)

import utils


def test_keyword_collision_is_suffixed():
    assert sv_ident("logic") == "logic_f"
    assert sv_ident("module") == "module_f"
    assert sv_ident("ch_en") == "ch_en"
    # a suffix that would not make progress is rejected rather than looped on
    with pytest.raises(ValueError):
        sv_ident("logic", suffix="")


def test_illegal_characters_are_normalized():
    assert normalize("a.b") == "a_b"
    assert normalize("9lives") == "_9lives"
    assert normalize("") == "_"


def test_allocator_gives_the_first_claimant_the_name():
    a = NameAllocator("_r")
    assert a.alloc("f") == "f"
    assert a.alloc("f") == "f_r"
    assert a.alloc("f") == "f_r2"


def test_keyword_field_names_reach_the_generated_struct():
    sv = utils.export_to_string("fields")
    assert "bit [7:0]  logic_f;" in sv
    assert "(rdl: logic)" in sv
    assert "bit [7:0]  module_f;" in sv


def test_lexical_naming_reuses_one_class_per_rdl_type():
    pkg, _ = utils.build("reuse")
    names = [b.type_name for b in pkg.blocks]
    assert names.count("bank_rf") == 1
    top = utils.block(pkg, "reuse")
    assert [b.blockdef.type_name for b in top.subblocks] == ["bank_rf", "bank_rf"]


def test_hier_naming_emits_one_class_per_instance():
    pkg, _ = utils.build("reuse", reuse_class_definitions=False)
    names = [b.type_name for b in pkg.blocks]
    assert "reuse__a" in names and "reuse__b" in names
    assert "bank_rf" not in names


def test_xtern_fallback_for_an_unnamed_type():
    # An anonymous (inline-defined) component has no recoverable lexical type
    # name, so the lexical policy falls back to the hierarchical path.
    pkg, _ = utils.build("flat")
    assert utils.block(pkg, "flat") is not None


def test_namespace_db_registers_on_first_query():
    namer = TypeNamer(top=None, reuse=True)
    assert namer.needs_definition("x") is True
    assert namer.needs_definition("x") is False


def test_layout_guard_reports_a_conflicting_reuse():
    namer = TypeNamer(top=None, reuse=True)
    assert namer.check_layout("t", "sig-a") is None
    assert namer.check_layout("t", "sig-a") is None
    assert namer.check_layout("t", "sig-b") == "sig-a"
