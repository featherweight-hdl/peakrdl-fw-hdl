from typing import TYPE_CHECKING

from peakrdl.plugins.exporter import ExporterSubcommandPlugin  # pylint: disable=import-error
from peakrdl.config import schema  # pylint: disable=import-error

from .exporter import FwHdlExporter

if TYPE_CHECKING:
    import argparse
    from systemrdl.node import AddrmapNode


class Exporter(ExporterSubcommandPlugin):
    short_desc = "Generate a Featherweight-HDL register description"
    long_desc = (
        "Export the register model as Featherweight-HDL class source: packed-struct "
        "field layouts plus fw_reg_block/fw_reg classes, suitable both for "
        "simulation and for lowering to RTL by fw-hdl's synthesis front end."
    )

    cfg_schema = {
        "user_template_dir": schema.DirectoryPath(),
        "user_template_context": schema.UserMapping(schema.String()),
    }

    def add_exporter_arguments(self, arg_group: 'argparse.ArgumentParser') -> None:
        arg_group.add_argument(
            "--file-type",
            dest="file_type",
            choices=['package', 'header'],
            default="package",
            help="Choose the file container style of the register description. [package]"
        )

        arg_group.add_argument(
            "--type-style",
            dest="type_style",
            choices=['lexical', 'hier'],
            default="lexical",
            help="""Choose how class and struct type names are generated.
            The 'lexical' style uses RDL lexical scope & type names where possible
            and re-uses equivalent definitions. The 'hier' style uses the
            component's hierarchical path and does not re-use. [lexical]
            """
        )

        arg_group.add_argument(
            "--package-name",
            dest="package_name",
            default=None,
            help="Override the package name. [derived from the output file name]"
        )

        arg_group.add_argument(
            "--block-width",
            dest="block_width",
            type=int,
            default=None,
            help="""Force the fw_reg_block data width in bits, instead of deriving
            it from the widest register in the map."""
        )

        arg_group.add_argument(
            "--unroll-below",
            dest="unroll_below",
            type=int,
            default=4,
            help="Emit arrays with fewer than N elements unrolled rather than as a loop. [4]"
        )

        arg_group.add_argument(
            "--strict",
            dest="strict",
            default=False,
            action="store_true",
            help="Treat every construct fw-hdl cannot represent as an error."
        )

        arg_group.add_argument(
            "--fe-compat",
            dest="fe_compat",
            default=False,
            action="store_true",
            help="""After exporting, run fw-hdl's synthesis front end over the
            generated source and check that it recovers the same register map.
            Catches idiom drift after an fw-hdl upgrade. Requires fw-hdl's Python
            package and pyslang."""
        )

        arg_group.add_argument(
            "--no-comments",
            dest="comments",
            default=True,
            action="store_false",
            help="Omit the per-field annotation comments from the generated source."
        )

    def do_export(self, top_node: 'AddrmapNode', options: 'argparse.Namespace') -> None:
        x = FwHdlExporter(
            user_template_dir=self.cfg['user_template_dir'],
            user_template_context=self.cfg['user_template_context'],
        )
        pkg = x.export(
            top_node,
            options.output,
            export_as_package=(options.file_type == "package"),
            reuse_class_definitions=(options.type_style == "lexical"),
            package_name=options.package_name,
            block_width=options.block_width,
            unroll_below=options.unroll_below,
            strict=options.strict,
            emit_comments=options.comments,
        )

        if options.fe_compat:
            self._check_fe_compat(top_node, pkg, options.output)

    @staticmethod
    def _check_fe_compat(top_node: 'AddrmapNode', pkg, output: str) -> None:
        """Run fw-hdl's recognizer over what we just wrote (plan I-24)."""
        from .fe_compat import FeCompatUnavailable, check

        try:
            problems = check(pkg, [output])
        except FeCompatUnavailable as e:
            top_node.env.msg.warning("FWH-FECOMPAT: %s" % e)
            return
        for p in problems:
            top_node.env.msg.error("FWH-FECOMPAT: %s" % p)
        if problems:
            top_node.env.msg.fatal(
                "FWH-FECOMPAT: fw-hdl's front end does not recover the exported "
                "map (%d mismatch(es)); the output will simulate but not lower"
                % len(problems))
