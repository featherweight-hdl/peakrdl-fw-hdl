"""Diagnostic routing (design §4.4, plan I-17..I-21).

Every message about a construct fw-hdl cannot represent goes through the
SystemRDL compiler's message handler, so it carries a file/line source reference,
and is *also* recorded here so tests can assert on codes rather than on text.

Under ``strict``, warnings become errors -- the same construct, a different
policy, never a different message.
"""

from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

if TYPE_CHECKING:
    from systemrdl.node import Node


class Codes:
    """Stable, greppable message codes (plan I-20)."""

    ONWRITE = "FWH-ONWRITE"          # onwrite transform has no fw-hdl equivalent
    ONREAD_RSET = "FWH-RSET"         # onread=rset; only rclr exists
    COUNTER = "FWH-COUNTER"          # counter fields are not modeled
    INTR = "FWH-INTR"                # intr/enable/mask/haltmask
    SIDE_EFFECT = "FWH-SIDEEFFECT"   # swacc/swmod/singlepulse
    WRITE_ONLY = "FWH-WRITEONLY"     # sw=w reads back the stored value
    WRITE_ONCE = "FWH-WRITEONCE"     # rw1/w1 have no once-only latch
    MULTIWORD = "FWH-MULTIWORD"      # accesswidth < regwidth
    ALIAS = "FWH-ALIAS"              # alias registers
    EXTERNAL = "FWH-EXTERNAL"        # external components
    VIRTUAL = "FWH-VIRTUAL"          # virtual registers (in a mem)
    BRIDGE = "FWH-BRIDGE"            # bridge addrmaps
    ENDIAN = "FWH-ENDIAN"            # bigendian/littleendian are meaningless here
    MEM = "FWH-MEM"                  # mem nodes are skipped
    PAD = "FWH-PAD"                  # register/block padded to a wider block width
    IGNORED = "FWH-IGNORED"          # signal/constraint and friends
    NAME = "FWH-NAME"                # identifier was renamed to stay legal
    REUSE = "FWH-REUSE"              # one type name, two layouts (always an error)


class Diagnostics:
    def __init__(self, msg_handler=None, strict: bool = False) -> None:
        self.msg_handler = msg_handler
        self.strict = strict
        #: every message raised, as ``(code, text)`` -- the test-facing record
        self.records: List[Tuple[str, str]] = []
        self.counts: Dict[str, int] = {}
        self.n_errors = 0
        self.n_warnings = 0
        self.n_notes = 0

    # -- raising ----------------------------------------------------------
    def warn(self, node: Optional["Node"], code: str, text: str,
             prop: Optional[str] = None) -> str:
        """Report an unsupported/lossy construct.

        Returns the annotation string to attach to the generated declaration, so
        the loss survives into code review (plan I-19).
        """
        if self.strict:
            return self.error(node, code, text, prop)
        self._record(code, text)
        self.n_warnings += 1
        handler = self._handler(node)
        if handler is not None:
            handler.warning("%s: %s" % (code, text), _src_ref(node, prop))
        return "UNSUPPORTED: %s -- %s" % (code, text)

    def error(self, node: Optional["Node"], code: str, text: str,
              prop: Optional[str] = None) -> str:
        self._record(code, text)
        self.n_errors += 1
        handler = self._handler(node)
        if handler is not None:
            handler.error("%s: %s" % (code, text), _src_ref(node, prop))
        return "UNSUPPORTED: %s -- %s" % (code, text)

    def note(self, node: Optional["Node"], code: str, text: str) -> None:
        """Informational only: never escalated by ``--strict``, never annotated."""
        self._record(code, text)
        self.n_notes += 1
        handler = self._handler(node)
        if handler is not None:
            # MessageHandler.info() carries no source reference, so the node path
            # goes into the text instead.
            where = " (%s)" % node.get_path() if node is not None else ""
            handler.info("%s: %s%s" % (code, text, where))

    # -- state ------------------------------------------------------------
    def has_code(self, code: str) -> bool:
        return code in self.counts

    def summary(self) -> str:
        if not self.counts:
            return "PeakRDL-fw-hdl: no diagnostics"
        parts = ", ".join("%s x%d" % (c, n) for c, n in sorted(self.counts.items()))
        return "PeakRDL-fw-hdl: %d error(s), %d warning(s), %d note(s) [%s]" % (
            self.n_errors, self.n_warnings, self.n_notes, parts)

    def _record(self, code: str, text: str) -> None:
        self.records.append((code, text))
        self.counts[code] = self.counts.get(code, 0) + 1

    def _handler(self, node: Optional["Node"]):
        if self.msg_handler is not None:
            return self.msg_handler
        if node is not None:
            return node.env.msg
        return None


def _src_ref(node: Optional["Node"], prop: Optional[str]):
    if node is None:
        return None
    if prop is not None:
        return node.property_src_ref.get(prop, node.inst_src_ref)
    return node.inst_src_ref
