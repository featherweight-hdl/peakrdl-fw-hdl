"""The intermediate model: the whole of the SystemRDL -> fw-hdl mapping decision,
made explicit so it can be tested without a SystemVerilog toolchain (design §6).

``build.py`` produces this; the Jinja templates only render it. Nothing here holds
a reference to a ``systemrdl`` ``Node``.

``FwPackage.to_text()`` is deliberately shaped like fw-hdl's
``regmap.RegBlock.to_text()`` so the two can be diffed directly in the M4
front-end round-trip test.
"""

from dataclasses import dataclass, field as dc_field
from typing import Dict, List, Optional, Sequence, Tuple

#: Name fw-hdl's front end synthesizes for the single field of a register whose
#: type is a plain vector rather than a packed struct (``reg_mapper._struct_fields``).
PRIMITIVE_FIELD_NAME = "value"


def mask_of(msb: int, lsb: int) -> int:
    return ((1 << (msb - lsb + 1)) - 1) << lsb


@dataclass(frozen=True)
class FwField:
    """One member of a register's packed struct -- a real RDL field or a reserved
    slot inserted to make the layout total exactly ``W`` bits."""

    name: str
    msb: int
    lsb: int
    sw_write: bool = False
    hw_write: bool = False
    rclr: bool = False
    reset: int = 0
    #: software-written bits that never stay set (SystemRDL ``singlepulse``)
    pulse: bool = False
    #: True for a padding member the exporter inserted (no RDL counterpart)
    is_reserved: bool = False
    #: RDL name before identifier legalization, when they differ
    orig_name: Optional[str] = None
    #: ``// UNSUPPORTED: ...`` annotations attached to this member
    notes: Tuple[str, ...] = ()

    @property
    def width(self) -> int:
        return self.msb - self.lsb + 1

    @property
    def mask(self) -> int:
        return mask_of(self.msb, self.lsb)

    def access(self) -> str:
        """Datasheet-style access classification. Mirrors ``regmap.RegField.access``
        so a round-trip dump compares equal."""
        if not self.sw_write and not self.hw_write:
            return "RESERVED"
        if self.rclr:
            return "ROC"
        if self.sw_write and self.hw_write:
            return "RW/hw"
        if self.hw_write:
            return "RO"
        return "RW"


@dataclass
class FwRegDef:
    """A register *type*: the field layout and the four behavior words."""

    type_name: str
    width: int
    fields: List[FwField]           # MSB-first
    friendly_name: str = ""
    #: emitted as ``fw_reg #(bit [W-1:0])`` with no typedef (design §4.3 rule 5)
    is_primitive: bool = False
    notes: Tuple[str, ...] = ()

    @property
    def struct_name(self) -> str:
        return self.type_name + "_t"

    @property
    def sv_type(self) -> str:
        return "bit [%d:0]" % (self.width - 1) if self.is_primitive else self.struct_name

    @property
    def full_mask(self) -> int:
        return (1 << self.width) - 1

    def _accumulate(self, attr: str) -> int:
        v = 0
        for f in self.fields:
            if getattr(f, attr):
                v |= f.mask
        return v

    @property
    def sw_wmask(self) -> int:
        return self._accumulate("sw_write")

    @property
    def hw_wmask(self) -> int:
        return self._accumulate("hw_write")

    @property
    def rclr_mask(self) -> int:
        return self._accumulate("rclr")

    @property
    def pulse_mask(self) -> int:
        return self._accumulate("pulse")

    @property
    def reset(self) -> int:
        v = 0
        for f in self.fields:
            v |= (f.reset & ((1 << f.width) - 1)) << f.lsb
        return v

    def layout_signature(self) -> str:
        """Identity of the layout, for the reuse-hazard guard (design §4.6)."""
        parts = ["w%d" % self.width]
        for f in self.fields:
            parts.append("%s:%d:%d:%d%d%d%d:%x" % (
                f.name, f.msb, f.lsb, f.sw_write, f.hw_write, f.rclr, f.pulse,
                f.reset))
        return "|".join(parts)


class _ArrayInstMixin:
    """Array geometry shared by register and block instances."""

    name: str
    offset: int
    array_dims: Tuple[int, ...]
    array_stride: int

    @property
    def is_array(self) -> bool:
        return bool(self.array_dims)

    @property
    def n_elements(self) -> int:
        n = 1
        for d in self.array_dims:
            n *= d
        return n

    def element_offsets(self) -> List[Tuple[str, int]]:
        """``[(suffix, byte offset)]`` for every element, in RDL index order.

        The suffix is the RDL index tuple (``0_2``), so an unrolled instance is
        named the same way the looped form names it.
        """
        out: List[Tuple[str, int]] = []
        for idx in _index_tuples(self.array_dims):
            out.append(("_".join(str(i) for i in idx), self.offset + _flat_index(
                idx, self.array_dims) * self.array_stride))
        return out


@dataclass
class FwRegInst(_ArrayInstMixin):
    """A register *instance* inside a block."""

    name: str
    offset: int
    regdef: FwRegDef
    #: RDL array dimensions, if this is an array instance
    array_dims: Tuple[int, ...] = ()
    #: byte stride between consecutive elements of the innermost dimension
    array_stride: int = 0
    #: emit the array unrolled rather than as a loop
    unrolled: bool = False
    notes: Tuple[str, ...] = ()
    #: bus directions that decode to this register, as the fw-hdl enum literal
    #: (``FW_REG_RO`` / ``FW_REG_WO``); None is fw_reg's default, ``FW_REG_RW``
    access: Optional[str] = None


@dataclass
class FwBlockInst(_ArrayInstMixin):
    """A nested block instance inside a parent block."""

    name: str
    offset: int
    blockdef: "FwBlockDef"
    array_dims: Tuple[int, ...] = ()
    array_stride: int = 0
    unrolled: bool = False
    notes: Tuple[str, ...] = ()


@dataclass
class FwBlockDef:
    """A block *type*: ``class <type_name> extends fw_reg_block #(width)``."""

    type_name: str
    width: int
    regs: List[FwRegInst] = dc_field(default_factory=list)
    subblocks: List[FwBlockInst] = dc_field(default_factory=list)
    friendly_name: str = ""
    #: byte span as ``fw_reg_block::size()`` computes it: the high-water mark of
    #: every entry's end offset
    size: int = 0
    #: byte span the RDL model reports for the node (may be larger -- an addrmap
    #: can be padded out past its last register)
    rdl_size: int = 0
    notes: Tuple[str, ...] = ()

    @property
    def stride(self) -> int:
        return (self.width + 7) // 8

    def compute_size(self) -> int:
        """The high-water mark ``fw_reg_block`` would arrive at."""
        end = 0
        for r in self.regs:
            for _, off in _instance_sites(r):
                end = max(end, off + self.stride)
        for b in self.subblocks:
            for _, off in _instance_sites(b):
                end = max(end, off + b.blockdef.size)
        return end


@dataclass
class FwPackage:
    """Everything the templates render: the struct typedefs and the block classes
    in leaf-first order (a class must be declared before it is used)."""

    name: str
    structs: List[FwRegDef] = dc_field(default_factory=list)
    blocks: List[FwBlockDef] = dc_field(default_factory=list)
    top: Optional[FwBlockDef] = None
    #: diagnostics raised during the build, as ``(code, message)``
    messages: List[Tuple[str, str]] = dc_field(default_factory=list)

    # -- flat dump ---------------------------------------------------------
    def flatten(self) -> List[Tuple[int, str, str, FwField]]:
        """``[(absolute offset, register path, field name, field)]`` for the top
        block, registers first then sub-blocks -- ``RegBlock.flatten`` order."""
        assert self.top is not None
        return _flatten_block(self.top, 0, "")

    def flat_registers(self) -> List[Tuple[int, str, FwRegDef]]:
        """``[(absolute offset, register path, type)]`` for every register site."""
        assert self.top is not None
        return _flat_registers(self.top, 0, "")

    def to_text(self) -> str:
        """Stable dump, formatted exactly like ``regmap.RegBlock.to_text()``."""
        assert self.top is not None
        lines = ["regblock %s size=0x%x" % (self.top.type_name, self.top.size)]
        for off, reg, fname, f in self.flatten():
            lines.append("  0x%04x %s.%s [%d:%d] %s reset=0x%x" % (
                off, reg, fname, f.msb, f.lsb, f.access(), f.reset))
        return "\n".join(lines)


def _flatten_block(blk: FwBlockDef, base: int, prefix: str
                   ) -> List[Tuple[int, str, str, FwField]]:
    out: List[Tuple[int, str, str, FwField]] = []
    for r in blk.regs:
        for suffix, off in _instance_sites(r):
            qname = "%s%s%s" % (prefix, r.name, suffix)
            for f in r.regdef.fields:
                out.append((base + off, qname, f.name, f))
    for b in blk.subblocks:
        for suffix, off in _instance_sites(b):
            out.extend(_flatten_block(
                b.blockdef, base + off, "%s%s%s." % (prefix, b.name, suffix)))
    return out


def _flat_registers(blk: FwBlockDef, base: int, prefix: str
                    ) -> List[Tuple[int, str, FwRegDef]]:
    out: List[Tuple[int, str, FwRegDef]] = []
    for r in blk.regs:
        for suffix, off in _instance_sites(r):
            out.append((base + off, "%s%s%s" % (prefix, r.name, suffix), r.regdef))
    for b in blk.subblocks:
        for suffix, off in _instance_sites(b):
            out.extend(_flat_registers(
                b.blockdef, base + off, "%s%s%s." % (prefix, b.name, suffix)))
    return out


def _instance_sites(inst) -> List[Tuple[str, int]]:
    if not inst.array_dims:
        return [("", inst.offset)]
    return inst.element_offsets()


def _index_tuples(dims: Sequence[int]) -> List[Tuple[int, ...]]:
    if not dims:
        return [()]
    out: List[Tuple[int, ...]] = [()]
    for d in dims:
        out = [t + (i,) for t in out for i in range(d)]
    return out


def _flat_index(idx: Sequence[int], dims: Sequence[int]) -> int:
    """Row-major flat index -- the same linearization the emitted single loop uses."""
    n = 0
    for i, d in zip(idx, dims):
        n = n * d + i
    return n


def dim_multipliers(dims: Sequence[int], stride: int) -> List[int]:
    """Per-dimension address multipliers: ``[A][B][C] @ +stride`` ->
    ``[B*C*stride, C*stride, stride]`` (PeakRDL-uvm's array offset expression)."""
    out: List[int] = []
    for i in range(len(dims)):
        m = stride
        for j in range(i + 1, len(dims)):
            m *= dims[j]
        out.append(m)
    return out
