"""Rendering: the emission rules of design §4.5, and the user-template override
mechanism the exporter inherits from PeakRDL-uvm."""

import os

import pytest

from peakrdl_fw_hdl import FwHdlExporter
from peakrdl_fw_hdl.svrender import ctor_args, hex_literal, mask_helpers

import utils


# -- literal forms ---------------------------------------------------------
def test_hex_literal_is_sized_and_grouped():
    assert hex_literal(0xDEADBEEF, 32) == "32'hDEAD_BEEF"
    assert hex_literal(0xFFFC, 16) == "16'hFFFC"
    assert hex_literal(0x3FFFFFFF, 30) == "30'h3FFF_FFFF"
    assert hex_literal(1, 8) == "8'h01"


def test_default_valued_arguments_are_omitted():
    """fw_reg defaults are reset='0, sw_wmask='1, hw_wmask='0, rclr_mask='0."""
    pkg, _ = utils.build("dma")
    blk = utils.block(pkg, "dma_channel_regs")
    assert ctor_args(utils.reg(blk, "desc")) == []


def test_all_ones_and_all_zeros_use_the_unsized_literal():
    pkg, _ = utils.build("dma")
    args = ctor_args(utils.reg(utils.block(pkg, "dma_regs"), "int_src_a"))
    assert args == [".hw_wmask('1)", ".rclr_mask('1)"]

    pkg, _ = utils.build("flat")
    args = ctor_args(utils.reg(utils.block(pkg, "flat"), "status"))
    assert args == [".sw_wmask('0)", ".hw_wmask('1)"]


def test_primitive_registers_use_a_plain_hex_literal():
    pkg, _ = utils.build("flat")
    args = ctor_args(utils.reg(utils.block(pkg, "flat"), "scratch"))
    assert args == [".reset(32'hDEAD_BEEF)"]


def test_struct_registers_use_a_single_return_helper():
    pkg, _ = utils.build("flat")
    blk = utils.block(pkg, "flat")
    assert ctor_args(utils.reg(blk, "ctrl")) == [
        ".reset(flat__ctrl__reset())",
        ".sw_wmask(flat__ctrl__sw_wmask())",
        ".hw_wmask(flat__ctrl__hw_wmask())",
        ".rclr_mask(flat__ctrl__rclr_mask())",
    ]
    helpers = {h["name"]: h for h in mask_helpers(blk)}
    assert helpers["flat__ctrl__sw_wmask"]["type"] == "flat__ctrl_t"
    assert helpers["flat__ctrl__sw_wmask"]["literal"] == [
        "'{ mode:'1, ch_en:1, default:'0 }"]


def test_helpers_are_shared_by_registers_of_the_same_type():
    """Naming helpers per instance would emit 31 identical functions for a
    31-element array."""
    pkg, _ = utils.build("dma")
    blk = utils.block(pkg, "dma_channel_regs")
    names = [h["name"] for h in mask_helpers(blk)]
    assert len(names) == len(set(names))
    assert "dma_addr__sw_wmask" in names
    # a0 and a1 share one type, so one helper
    assert names.count("dma_addr__sw_wmask") == 1


def test_arguments_are_always_named():
    sv = utils.export_to_string("flat")
    for arg in (".reset(", ".sw_wmask(", ".hw_wmask(", ".rclr_mask("):
        assert arg in sv


def test_offsets_are_always_explicit():
    """The auto-assign cursor is convenient for hand-authoring; in generated code
    it turns an address-map bug into an invisible one."""
    import re
    sv = utils.export_to_string("dma")
    for line in sv.splitlines():
        if " = new(\"" in line and "this" in line:
            assert re.search(r"this, 'h[0-9a-f]+", line), line


def test_wide_masks_wrap():
    sv = utils.export_to_string("dma")
    body = sv.split("dma_ch_csr__sw_wmask();")[1].split("endfunction")[0]
    assert len(body.splitlines()) > 2
    for line in sv.splitlines():
        assert len(line) <= 100, line


# -- template overrides ----------------------------------------------------
def test_user_template_dir_overrides_a_base_template(tmp_path):
    override = tmp_path / "masks.sv"
    override.write_text(
        "{% macro helper(h) %}\n"
        "// overridden\n"
        "static function {{h.type}} {{h.name}}();\n"
        "    return {{h.literal[0]}}"
        "{% for line in h.literal[1:] %} {{ line }}{% endfor %};\n"
        "endfunction\n"
        "{% endmacro %}\n")

    root = utils.compile_rdl("flat")
    x = FwHdlExporter(user_template_dir=str(tmp_path))
    pkg = x.build(root, package_name="p")
    sv = x.render(pkg, "p.sv")
    assert "// overridden" in sv


def test_user_template_context_is_available_to_templates(tmp_path):
    override = tmp_path / "struct.sv"
    override.write_text(
        "{% macro definition(s) %}\n"
        "// {{ company }}\n"
        "typedef struct packed {\n"
        "{% for line in struct_members(s, comments) %}\n"
        "    {{ line }}\n"
        "{% endfor %}\n"
        "} {{s.struct_name}};\n"
        "{% endmacro %}\n")

    root = utils.compile_rdl("flat")
    x = FwHdlExporter(user_template_dir=str(tmp_path),
                      user_template_context={"company": "Acme Inc"})
    sv = x.render(x.build(root, package_name="p"), "p.sv")
    assert "// Acme Inc" in sv


def test_base_prefix_reaches_the_shipped_template(tmp_path):
    """`base:` and `user:` prefixes let an override extend rather than replace."""
    override = tmp_path / "masks.sv"
    override.write_text(
        "{% import 'base:masks.sv' as base_masks with context %}\n"
        "{% macro helper(h) %}\n"
        "// from the base template:\n"
        "{{ base_masks.helper(h)|trim }}\n"
        "{% endmacro %}\n")

    root = utils.compile_rdl("flat")
    x = FwHdlExporter(user_template_dir=str(tmp_path))
    sv = x.render(x.build(root, package_name="p"), "p.sv")
    assert "// from the base template:" in sv
    assert "static function flat__ctrl_t flat__ctrl__sw_wmask();" in sv


def test_stray_constructor_kwarg_is_rejected():
    with pytest.raises(TypeError, match="unexpected keyword argument"):
        FwHdlExporter(nonsense=1)


def test_stray_export_kwarg_is_rejected():
    root = utils.compile_rdl("flat")
    with pytest.raises(TypeError, match="unexpected keyword argument"):
        FwHdlExporter().build(root, nonsense=1)
