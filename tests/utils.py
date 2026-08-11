"""Shared helpers for the test tiers: compile an RDL corpus file and export it."""

import os
from typing import Any, Dict, Optional, Tuple

from systemrdl import RDLCompiler

from peakrdl_fw_hdl import FwHdlExporter
from peakrdl_fw_hdl.model import FwBlockDef, FwPackage, FwRegDef, FwRegInst

RDL_DIR = os.path.join(os.path.dirname(__file__), "rdl")
GOLDEN_DIR = os.path.join(os.path.dirname(__file__), "golden")


def rdl_path(name: str) -> str:
    return os.path.join(RDL_DIR, name if name.endswith(".rdl") else name + ".rdl")


def compile_rdl(name: str, top: Optional[str] = None, **params: Any):
    """Compile a corpus file and elaborate it. Returns the ``RootNode``."""
    rdlc = RDLCompiler()
    rdlc.compile_file(rdl_path(name))
    return rdlc.elaborate(top_def_name=top, parameters=params or None)


def build(name: str, package_name: str = "test_pkg", **kwargs
          ) -> Tuple[FwPackage, FwHdlExporter]:
    """Compile ``name`` and build the model. Returns ``(package, exporter)`` --
    the exporter carries ``.diagnostics``."""
    root = compile_rdl(name)
    x = FwHdlExporter()
    pkg = x.build(root, package_name=package_name, **kwargs)
    return pkg, x


def export_to_string(name: str, package_name: str = "test_pkg",
                     export_as_package: bool = True, **kwargs) -> str:
    """Compile ``name`` and render it, without touching the filesystem."""
    emit_comments = kwargs.get("emit_comments", True)
    pkg, x = build(name, package_name, **kwargs)
    return x.render(pkg, package_name + ".sv",
                    export_as_package=export_as_package,
                    emit_comments=emit_comments)


# -- model navigation ------------------------------------------------------
def block(pkg: FwPackage, type_name: str) -> FwBlockDef:
    for b in pkg.blocks:
        if b.type_name == type_name:
            return b
    raise KeyError("no block %r in %r" % (
        type_name, [b.type_name for b in pkg.blocks]))


def reg(blk: FwBlockDef, name: str) -> FwRegInst:
    for r in blk.regs:
        if r.name == name:
            return r
    raise KeyError("no register %r in block %r (%r)" % (
        name, blk.type_name, [r.name for r in blk.regs]))


def regdef(pkg: FwPackage, path: str) -> FwRegDef:
    """Look a register type up by its flattened instance path (``ch0.csr``)."""
    for _off, name, d in pkg.flat_registers():
        if name == path:
            return d
    raise KeyError("no register at %r" % path)


def fields(d: FwRegDef) -> Dict[str, Any]:
    return {f.name: f for f in d.fields}


def masks(d: FwRegDef) -> Dict[str, int]:
    return {
        "reset": d.reset,
        "sw_wmask": d.sw_wmask,
        "hw_wmask": d.hw_wmask,
        "rclr_mask": d.rclr_mask,
    }
