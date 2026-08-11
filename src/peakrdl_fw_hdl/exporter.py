"""``FwHdlExporter`` -- the library API and the Jinja rendering layer.

The Jinja setup (loader chain with ``base:``/``user:`` prefixes, ``StrictUndefined``,
``user_template_dir`` / ``user_template_context``) is PeakRDL-uvm's, so a user of
that exporter already knows how to override a template here.
"""

import os
import re
from typing import TYPE_CHECKING, Optional

import jinja2 as jj
from systemrdl.node import Node, RootNode

from . import svrender
from .__about__ import __version__
from .build import Builder
from .diagnostics import Diagnostics
from .model import FwBlockDef, FwPackage

if TYPE_CHECKING:
    pass


class FwHdlExporter:
    def __init__(self, **kwargs) -> None:
        """
        Parameters
        ----------
        user_template_dir: str
            Path to a directory of template overrides.
        user_template_context: dict
            Extra variables to load into the template namespace.
        """
        user_template_dir = kwargs.pop("user_template_dir", None)
        self.user_template_context = kwargs.pop("user_template_context", {})

        if kwargs:
            raise TypeError("got an unexpected keyword argument '%s'"
                            % list(kwargs.keys())[0])

        base_dir = os.path.join(os.path.dirname(__file__), "templates")
        loaders = []
        if user_template_dir:
            loaders.append(jj.FileSystemLoader(user_template_dir))
        loaders.append(jj.FileSystemLoader(base_dir))
        prefixes = {"base": jj.FileSystemLoader(base_dir)}
        if user_template_dir:
            prefixes["user"] = jj.FileSystemLoader(user_template_dir)
        loaders.append(jj.PrefixLoader(prefixes, delimiter=":"))

        self.jj_env = jj.Environment(
            loader=jj.ChoiceLoader(loaders),
            undefined=jj.StrictUndefined,
            # Block tags own their line: a `{% for %}` on its own line emits
            # nothing, so the templates can be indented for readability without
            # that indentation leaking into the generated source.
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True,
        )

        #: the model produced by the most recent export -- the library-facing
        #: result, and what the tests assert on
        self.package: Optional[FwPackage] = None
        #: diagnostics from the most recent export
        self.diagnostics: Optional[Diagnostics] = None

    # -- API ---------------------------------------------------------------
    def build(self, node: Node, **kwargs) -> FwPackage:
        """Produce the :class:`~peakrdl_fw_hdl.model.FwPackage` model without writing anything.

        Accepts the same keyword arguments as :meth:`export`, minus the ones that
        only affect the output file.
        """
        package_name = kwargs.pop("package_name", None) or "fw_hdl_reg_pkg"
        strict = kwargs.pop("strict", False)
        reuse_class_definitions = kwargs.pop("reuse_class_definitions", True)
        block_width = kwargs.pop("block_width", None)
        unroll_below = kwargs.pop("unroll_below", 4)
        emit_comments = kwargs.pop("emit_comments", True)
        if kwargs:
            raise TypeError("got an unexpected keyword argument '%s'"
                            % list(kwargs.keys())[0])

        if isinstance(node, RootNode):
            node = node.top

        self.diagnostics = Diagnostics(strict=strict)
        builder = Builder(
            node,
            package_name,
            self.diagnostics,
            reuse_class_definitions=reuse_class_definitions,
            block_width=block_width,
            unroll_below=unroll_below,
            emit_comments=emit_comments,
        )
        self.package = builder.build()
        return self.package

    def export(self, node: Node, path: str, **kwargs) -> FwPackage:
        """Export ``node`` to ``path``.

        Parameters
        ----------
        node: systemrdl.Node
            The top-level ``RootNode`` or any internal ``AddrmapNode``.
        path: str
            Output file.
        export_as_package: bool
            If True (default), emit a SystemVerilog package named after the
            output file. If False, emit an include-guarded header.
        package_name: str
            Override the package name derived from ``path``.
        reuse_class_definitions: bool
            If True (default), class and struct names come from the RDL lexical
            type name and equivalent definitions are emitted once.
        block_width: int
            Force the ``fw_reg_block`` data width instead of deriving it from the
            widest register in the map.
        unroll_below: int
            Arrays with fewer than this many elements are emitted unrolled.
        strict: bool
            Treat every unsupported construct as an error.
        emit_comments: bool
            If False, omit the per-field annotation comments.
        """
        export_as_package = kwargs.pop("export_as_package", True)
        emit_comments = kwargs.get("emit_comments", True)
        if "package_name" not in kwargs or kwargs.get("package_name") is None:
            kwargs["package_name"] = _package_name(path)

        if isinstance(node, RootNode):
            node = node.top

        pkg = self.build(node, **kwargs)

        # An error means the map cannot be represented, so writing a file would
        # only hand the user something that is quietly wrong. Routed through the
        # compiler's message handler so the CLI exits non-zero (plan I-21).
        assert self.diagnostics is not None
        if self.diagnostics.n_errors:
            node.env.msg.fatal(
                "%s -- no output written" % self.diagnostics.summary())

        text = self.render(pkg, path, export_as_package=export_as_package,
                           emit_comments=emit_comments)
        with open(path, "w") as f:
            f.write(text)
        return pkg

    def render(self, pkg: FwPackage, path: str = "", export_as_package: bool = True,
               emit_comments: bool = True) -> str:
        """Render a built :class:`~peakrdl_fw_hdl.model.FwPackage` to SystemVerilog text."""
        context = {
            "pkg": pkg,
            "version": __version__,
            "comments": emit_comments,
            "package_name": pkg.name,
            "include_guard": _include_guard(path or (pkg.name + ".svh")),
            # rendering helpers (svrender): pure functions of the model
            "struct_members": svrender.struct_members,
            "decl_lines": svrender.decl_lines,
            "decl_comment": svrender.decl_comment,
            "decl_parts": svrender.decl_parts,
            "construct": svrender.construct,
            "mask_helpers": svrender.mask_helpers,
            "sizeof_comment": svrender.sizeof_comment,
            "hex_literal": svrender.hex_literal,
        }
        context.update(self.user_template_context)

        template = self.jj_env.get_template(
            "top_pkg.sv" if export_as_package else "top_include.svh")
        return template.render(context)


def _package_name(path: str) -> str:
    s = os.path.splitext(os.path.basename(path))[0]
    return re.sub(r"\W", "_", s)


def _include_guard(path: str) -> str:
    return re.sub(r"\W", "_", os.path.basename(path)).upper()
