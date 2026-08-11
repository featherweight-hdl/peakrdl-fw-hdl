"""Identifier hygiene: SystemVerilog keyword avoidance, unique-name allocation,
and the two type-naming policies (``lexical`` / ``hier``).

The naming policies are lifted from PeakRDL-uvm's ``_get_class_name`` so that a
user who knows that exporter finds the same behavior here (design §4.6).
"""

import re
from typing import TYPE_CHECKING, Dict, Optional, Set

if TYPE_CHECKING:
    from systemrdl.node import Node


#: IEEE 1800-2017 reserved words. A SystemRDL identifier is *not* required to
#: avoid these, so anything that collides is suffixed rather than rejected.
SV_KEYWORDS = frozenset("""
accept_on alias always always_comb always_ff always_latch and assert assign
assume automatic before begin bind bins binsof bit break buf bufif0 bufif1 byte
case casex casez cell chandle checker class clocking cmos config const
constraint context continue cover covergroup coverpoint cross deassign default
defparam design disable dist do edge else end endcase endchecker endclass
endclocking endconfig endfunction endgenerate endgroup endinterface endmodule
endpackage endprimitive endprogram endproperty endspecify endsequence endtable
endtask enum event eventually expect export extends extern final first_match for
force foreach forever fork forkjoin function generate genvar global highz0
highz1 if iff ifnone ignore_bins illegal_bins implements implies import incdir
include initial inout input inside instance int integer interconnect interface
intersect join join_any join_none large let liblist library local localparam
logic longint macromodule matches medium modport module nand negedge nettype new
nexttime nmos nor noshowcancelled not notif0 notif1 null or output package
packed parameter pmos posedge primitive priority program property protected
pull0 pull1 pulldown pullup pulsestyle_ondetect pulsestyle_onevent pure rand
randc randcase randsequence rcmos real realtime ref reg reject_on release repeat
restrict return rnmos rpmos rtran rtranif0 rtranif1 s_always s_eventually
s_nexttime s_until s_until_with scalared sequence shortint shortreal
showcancelled signed small soft solve specify specparam static string strong
strong0 strong1 struct super supply0 supply1 sync_accept_on sync_reject_on table
tagged task this throughout time timeprecision timeunit tran tranif0 tranif1 tri
tri0 tri1 triand trior trireg type typedef union unique unique0 unsigned until
until_with untyped use uwire var vectored virtual void wait wait_order wand weak
weak0 weak1 when while wildcard wire with within wor xnor xor
""".split())

#: Identifiers the exporter itself puts into a class scope. Struct members are
#: not at risk -- ``value`` is only synthesized for a register whose type is a
#: plain vector, which by definition has no struct.
RESERVED_MEMBERS = frozenset()


def normalize(name: str) -> str:
    """Make ``name`` a syntactically legal SystemVerilog identifier."""
    s = re.sub(r"\W", "_", name)
    if not s or s[0].isdigit():
        s = "_" + s
    return s


def sv_ident(name: str, suffix: str = "_f") -> str:
    """Legalize ``name`` and push it out of the way of reserved words.

    ``suffix`` is appended (repeatedly, if need be) until the result is neither a
    SystemVerilog keyword nor an exporter-reserved member name.
    """
    s = normalize(name)
    if not suffix and (s in SV_KEYWORDS or s in RESERVED_MEMBERS):
        raise ValueError("cannot legalize %r without a suffix" % name)
    while s in SV_KEYWORDS or s in RESERVED_MEMBERS:
        s += suffix
    return s


class NameAllocator:
    """Hands out names that are unique within one scope (a struct, a class).

    Collisions are resolved by appending ``suffix``, then ``suffix``\\ *N*, so the
    first claimant keeps the name it asked for.
    """

    def __init__(self, suffix: str = "_r") -> None:
        self._used: Set[str] = set()
        self._suffix = suffix

    def reserve(self, name: str) -> None:
        self._used.add(name)

    def alloc(self, name: str) -> str:
        if name not in self._used:
            self._used.add(name)
            return name
        cand = name + self._suffix
        n = 2
        while cand in self._used:
            cand = "%s%s%d" % (name, self._suffix, n)
            n += 1
        self._used.add(cand)
        return cand


class TypeNamer:
    """Class/struct naming plus the type-reuse namespace (design §4.6)."""

    def __init__(self, top: "Node", reuse: bool = True) -> None:
        self.top = top
        self.reuse = reuse
        self.namespace_db: Set[str] = set()
        #: type name -> layout signature, guarding against one name being reached
        #: with two different layouts (e.g. a parameterized type instanced twice)
        self.layout_db: Dict[str, str] = {}

    # -- names ------------------------------------------------------------
    def _hier_name(self, node: "Node") -> str:
        return node.get_rel_path(
            self.top.parent,
            hier_separator="__",
            array_suffix="",
            empty_array_suffix="",
        )

    def type_name(self, node: "Node") -> str:
        """Name of the emitted class / struct type for ``node``."""
        if self.reuse:
            scope_path = node.get_global_type_name("__")
            if scope_path is not None:
                name = scope_path
            else:
                # Not a reusable type -- fall back to the hierarchical path, with
                # a prefix so it cannot collide with a lexical name.
                name = "xtern__" + self._hier_name(node)
        else:
            name = self._hier_name(node)
        return sv_ident(name, suffix="_t_")

    def friendly_name(self, node: "Node") -> str:
        """A human-oriented identification of the type, for a comment."""
        if self.reuse:
            scope_path = node.get_global_type_name("::")
            if scope_path is None:
                scope_path = node.get_rel_path(self.top.parent)
        else:
            scope_path = node.get_rel_path(self.top.parent)
        return "%s - %s" % (node.component_type_name, scope_path)

    def struct_name(self, node: "Node") -> str:
        return self.type_name(node) + "_t"

    # -- reuse ------------------------------------------------------------
    def needs_definition(self, type_name: str) -> bool:
        """True the first time ``type_name`` is seen; registers it as a side effect."""
        if type_name in self.namespace_db:
            return False
        self.namespace_db.add(type_name)
        return True

    def check_layout(self, type_name: str, signature: str) -> Optional[str]:
        """Record ``signature`` for ``type_name``; return the previously recorded
        signature if it differs (a reuse hazard), else ``None``."""
        prev = self.layout_db.get(type_name)
        if prev is None:
            self.layout_db[type_name] = signature
            return None
        if prev != signature:
            return prev
        return None
