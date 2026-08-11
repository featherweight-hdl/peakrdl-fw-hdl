"""Front-end compatibility self-check (plan I-24).

Goal 3 of the design is that fw-hdl's synthesis front end can recover a
``RegBlock`` from what this exporter emits -- so an exported map can be lowered
to RTL, not only simulated. That is a property of two moving parts, and the only
honest way to know it holds is to run the recognizer on the output and compare.

This module is optional: it imports ``fw.hdl`` lazily, so the exporter itself
does not depend on fw-hdl's Python package or on pyslang. Where fw-hdl is not
importable, :func:`check` raises :class:`FeCompatUnavailable` and the caller
decides whether that is a problem.

What is compared is the **flat field table**, keyed by absolute offset and field
name -- not register names. The recognizer cannot constant-fold the
``$sformatf("ch%0d", i)`` that names an array element, and it names a sub-block
after its class rather than its instance, so register *paths* legitimately
differ. Everything that decides behavior -- where a field is, how wide it is, who
may write it, what it resets to -- does not.
"""

import os
from typing import TYPE_CHECKING, List, Optional, Sequence

if TYPE_CHECKING:
    from .model import FwPackage

#: A generated register package has no component of its own, so fw-hdl's
#: auto-included `fw_root` module has nothing to bind. This stub supplies an
#: empty component so the compilation unit elaborates; it is shipped with the
#: package precisely so the check works on a user's output, not only on ours.
ROOT_STUB = os.path.join(os.path.dirname(__file__), "fe_root_stub.sv")


class FeCompatUnavailable(RuntimeError):
    """fw-hdl's Python front end (or pyslang) is not importable."""


def check(pkg: "FwPackage", sv_files: Sequence[str],
          block_name: Optional[str] = None) -> List[str]:
    """Recover a ``RegBlock`` from ``sv_files`` and diff it against ``pkg``.

    Parameters
    ----------
    pkg:
        The model that produced the source.
    sv_files:
        The generated package, plus whatever else the compilation unit needs.
        :data:`ROOT_STUB` is appended automatically.
    block_name:
        Which recovered block to compare. Defaults to the model's top block.

    Returns
    -------
    list of str
        Human-readable mismatches -- empty when the round trip is exact.
    """
    try:
        from fw.hdl.config import FlowConfig
        from fw.hdl.errors import ErrorReporter
        from fw.hdl.fe.reg_mapper import build_reg_blocks
    except ImportError as e:
        raise FeCompatUnavailable(
            "fw-hdl's Python front end is not importable (%s); the "
            "compatibility check needs fw-hdl and pyslang installed" % e) from e

    assert pkg.top is not None
    want_name = block_name or pkg.top.type_name

    reporter = ErrorReporter()
    files = list(sv_files)
    if ROOT_STUB not in files:
        files.append(ROOT_STUB)
    blocks = build_reg_blocks(files, FlowConfig(), reporter)
    if reporter.has_errors():
        return ["fw-hdl's front end could not parse the generated source:\n%s"
                % reporter.report()]
    if want_name not in blocks:
        return ["fw-hdl's front end did not recognize a register block named "
                "%r (it found: %s)" % (want_name, ", ".join(sorted(blocks)) or "none")]

    recovered = blocks[want_name]
    problems: List[str] = []

    if recovered.size != pkg.top.size:
        problems.append("block span: model says 0x%x, front end recovered 0x%x"
                        % (pkg.top.size, recovered.size))

    want = {(off, fname): _model_row(f)
            for off, _reg, fname, f in pkg.flatten()}
    got = {(ff.abs_offset, ff.field): _recovered_row(ff)
           for ff in recovered.flatten()}

    for key in sorted(set(want) - set(got)):
        problems.append("0x%04x %s: in the model, not recovered" % key)
    for key in sorted(set(got) - set(want)):
        problems.append("0x%04x %s: recovered, not in the model" % key)
    for key in sorted(set(want) & set(got)):
        if want[key] != got[key]:
            problems.append("0x%04x %s: model %s != recovered %s" % (
                key[0], key[1], want[key], got[key]))

    for reg in recovered.registers:
        if reg.unresolved:
            problems.append(
                "register %r: the front end could not constant-fold %s -- the "
                "emitted form is not one it understands"
                % (reg.name, ", ".join(reg.unresolved)))
    return problems


def _model_row(f):
    return (f.lsb, f.width, f.sw_write, f.hw_write, f.rclr, f.reset, f.access())


def _recovered_row(ff):
    return (ff.lsb, ff.width, ff.sw_write, ff.hw_write, ff.rclr, ff.reset,
            ff.access)
