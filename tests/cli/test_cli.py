"""T-6 / T-17 -- the PeakRDL plug-in: entry point, argument wiring, exit status.

The CLI holds no logic; what it must get right is that every flag reaches the
matching ``FwHdlExporter.export()`` keyword. That is what these tests pin down.
"""

import argparse
import os
import subprocess
import sys

import pytest

import utils

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PEAKRDL = os.path.join(os.path.dirname(sys.executable), "peakrdl")


def _has_cli():
    try:
        import peakrdl  # noqa: F401
    except ImportError:
        return False
    return os.path.exists(PEAKRDL)


pytestmark = pytest.mark.skipif(not _has_cli(), reason="peakrdl-cli is not installed")


# -- entry point -----------------------------------------------------------
def test_exporter_is_discoverable_through_the_entry_point():
    from peakrdl.plugins.entry_points import get_entry_points

    # get_entry_points yields (EntryPoint, Distribution) pairs
    names = {ep.name for ep, _dist in get_entry_points("peakrdl.exporters")}
    assert "fw-hdl" in names


def test_entry_point_resolves_to_our_exporter():
    from peakrdl.plugins.entry_points import get_entry_points

    ep = [e for e, _d in get_entry_points("peakrdl.exporters")
          if e.name == "fw-hdl"][0]
    from peakrdl_fw_hdl.__peakrdl__ import Exporter
    assert ep.load() is Exporter


def test_subcommand_is_listed_in_help():
    out = subprocess.run([PEAKRDL, "--help"], capture_output=True, text=True)
    assert "fw-hdl" in out.stdout


def test_output_argument_is_required():
    out = subprocess.run(
        [PEAKRDL, "fw-hdl", utils.rdl_path("flat")],
        capture_output=True, text=True)
    assert out.returncode != 0
    assert "-o" in out.stderr or "output" in out.stderr


# -- argument -> kwarg wiring ---------------------------------------------
def _capture_export_kwargs(monkeypatch, **overrides):
    """Run ``do_export`` with a captured FwHdlExporter and return its kwargs."""
    import peakrdl_fw_hdl.__peakrdl__ as plugin

    captured = {}

    class _Fake:
        def __init__(self, **kwargs):
            captured["ctor"] = kwargs

        def export(self, node, path, **kwargs):
            captured["node"] = node
            captured["path"] = path
            captured["kwargs"] = kwargs

    monkeypatch.setattr(plugin, "FwHdlExporter", _Fake)

    options = argparse.Namespace(
        output="out.sv", file_type="package", type_style="lexical",
        package_name=None, block_width=None, unroll_below=4, strict=False,
        comments=True, fe_compat=False)
    for k, v in overrides.items():
        setattr(options, k, v)

    exporter = plugin.Exporter()
    exporter.cfg = {"user_template_dir": None, "user_template_context": {}}
    exporter.do_export(utils.compile_rdl("flat").top, options)
    return captured


def test_defaults_map_to_export_kwargs(monkeypatch):
    c = _capture_export_kwargs(monkeypatch)
    assert c["path"] == "out.sv"
    assert c["kwargs"] == {
        "export_as_package": True,
        "reuse_class_definitions": True,
        "package_name": None,
        "block_width": None,
        "unroll_below": 4,
        "strict": False,
        "emit_comments": True,
    }


@pytest.mark.parametrize("flag,value,kwarg,expected", [
    ("file_type", "header", "export_as_package", False),
    ("type_style", "hier", "reuse_class_definitions", False),
    ("package_name", "my_pkg", "package_name", "my_pkg"),
    ("block_width", 64, "block_width", 64),
    ("unroll_below", 16, "unroll_below", 16),
    ("strict", True, "strict", True),
    ("comments", False, "emit_comments", False),
])
def test_each_flag_reaches_its_kwarg(monkeypatch, flag, value, kwarg, expected):
    c = _capture_export_kwargs(monkeypatch, **{flag: value})
    assert c["kwargs"][kwarg] == expected


def test_config_reaches_the_exporter_constructor(monkeypatch, tmp_path):
    import peakrdl_fw_hdl.__peakrdl__ as plugin

    captured = {}

    class _Fake:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def export(self, *a, **k):
            pass

    monkeypatch.setattr(plugin, "FwHdlExporter", _Fake)
    exporter = plugin.Exporter()
    exporter.cfg = {"user_template_dir": str(tmp_path),
                    "user_template_context": {"company": "Acme"}}
    exporter.do_export(
        utils.compile_rdl("flat").top,
        argparse.Namespace(output="out.sv", file_type="package",
                           type_style="lexical", package_name=None,
                           block_width=None, unroll_below=4, strict=False,
                           comments=True, fe_compat=False))
    assert captured == {"user_template_dir": str(tmp_path),
                        "user_template_context": {"company": "Acme"}}


def test_cfg_schema_declares_the_documented_keys():
    from peakrdl_fw_hdl.__peakrdl__ import Exporter
    assert set(Exporter.cfg_schema) == {"user_template_dir", "user_template_context"}


# -- end to end ------------------------------------------------------------
def test_end_to_end_export(tmp_path):
    out = tmp_path / "flat_reg_pkg.sv"
    r = subprocess.run(
        [PEAKRDL, "fw-hdl", utils.rdl_path("flat"), "-o", str(out)],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    text = out.read_text()
    assert "package flat_reg_pkg;" in text
    assert "class flat extends fw_reg_block #(32);" in text


def test_package_name_is_derived_from_the_output_file(tmp_path):
    out = tmp_path / "my-ip.regs.sv"
    r = subprocess.run(
        [PEAKRDL, "fw-hdl", utils.rdl_path("flat"), "-o", str(out)],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "package my_ip_regs;" in out.read_text()


def test_header_file_type(tmp_path):
    out = tmp_path / "flat_regs.svh"
    r = subprocess.run(
        [PEAKRDL, "fw-hdl", utils.rdl_path("flat"), "-o", str(out),
         "--file-type", "header"],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    text = out.read_text()
    assert "`ifndef FLAT_REGS_SVH" in text
    assert "`endif // FLAT_REGS_SVH" in text.rstrip()
    assert "package flat_regs;" not in text and "endpackage" not in text


# -- T-17: exit status -----------------------------------------------------
def test_clean_map_exits_zero(tmp_path):
    r = subprocess.run(
        [PEAKRDL, "fw-hdl", utils.rdl_path("flat"), "-o", str(tmp_path / "o.sv")],
        capture_output=True, text=True)
    assert r.returncode == 0


def test_unsupported_map_warns_but_still_exports(tmp_path):
    out = tmp_path / "o.sv"
    r = subprocess.run(
        [PEAKRDL, "fw-hdl", utils.rdl_path("unsupported"), "-o", str(out)],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "FWH-" in r.stderr
    assert out.exists()


def test_strict_fails_the_run(tmp_path):
    out = tmp_path / "o.sv"
    r = subprocess.run(
        [PEAKRDL, "fw-hdl", utils.rdl_path("unsupported"), "-o", str(out),
         "--strict"],
        capture_output=True, text=True)
    assert r.returncode != 0
    assert "FWH-" in r.stderr
