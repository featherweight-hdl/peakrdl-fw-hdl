"""The SystemRDL -> fw-hdl mapping. Every mapping decision lives here (design §4);
``exporter.py`` only renders what this produces.

The walk is post-order so that block classes come out leaf-first, which is the
order SystemVerilog needs them declared in.
"""

from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from systemrdl.node import (AddrmapNode, AddressableNode, FieldNode, MemNode,
                            RegfileNode, RegNode, RootNode)
from systemrdl.rdltypes import AccessType, OnReadType

from .diagnostics import Codes, Diagnostics
from .identifiers import NameAllocator, TypeNamer, sv_ident
from .model import (PRIMITIVE_FIELD_NAME, FwBlockDef, FwBlockInst, FwField,
                    FwPackage, FwRegDef, FwRegInst)
from .width_listener import DEFAULT_WIDTH, compute_widths

if TYPE_CHECKING:
    from systemrdl.node import Node

#: sw access types that let software write the field
_SW_WRITABLE = (AccessType.rw, AccessType.w, AccessType.rw1, AccessType.w1)
#: sw access types with write-once semantics fw-hdl cannot latch
_SW_WRITE_ONCE = (AccessType.rw1, AccessType.w1)
#: sw access types software cannot read back
_SW_WRITE_ONLY = (AccessType.w, AccessType.w1)
#: hw access types that let hardware write the field
_HW_WRITABLE = (AccessType.rw, AccessType.w)

#: field properties that mean "hardware drives these bits" even when ``hw`` alone
#: does not say so
_HW_DRIVER_PROPS = ("we", "wel", "hwset", "hwclr", "counter", "next")


class Builder:
    """Turns an elaborated ``AddrmapNode`` into an :class:`FwPackage`."""

    def __init__(
        self,
        top: "Node",
        package_name: str,
        diag: Diagnostics,
        reuse_class_definitions: bool = True,
        block_width: Optional[int] = None,
        unroll_below: int = 4,
        emit_comments: bool = True,
    ) -> None:
        self.top = top
        self.package_name = package_name
        self.diag = diag
        self.namer = TypeNamer(top, reuse=reuse_class_definitions)
        self.block_width_override = block_width
        self.unroll_below = unroll_below
        self.emit_comments = emit_comments

        self.width = DEFAULT_WIDTH
        self.width_db: Dict[str, int] = {}
        self._regdefs: Dict[str, FwRegDef] = {}
        self._blockdefs: Dict[str, FwBlockDef] = {}
        self._blocks: List[FwBlockDef] = []      # leaf-first
        self._structs: List[FwRegDef] = []
        #: node path -> ``// UNSUPPORTED:`` annotations for its declaration
        self._inst_notes: Dict[str, List[str]] = {}
        self._noted_ignored = False

    # -- entry point -------------------------------------------------------
    def build(self) -> FwPackage:
        widths = compute_widths(self.top)
        self.width_db = widths.width_db

        # `fw_reg_block #(W)` nests only into a block of the *same* W (add_block
        # takes an `fw_reg_block #(W)`), so one width spans the whole map: the max
        # regwidth of the top's subtree. Narrower registers are padded into it.
        natural = widths.width_db.get(self.top.get_path(), DEFAULT_WIDTH)
        if self.block_width_override is not None:
            self.width = self.block_width_override
            if self.width < natural:
                # There is no defensible way to emit a 64-bit register into a
                # 32-bit word, so this stops rather than producing a map that
                # quietly drops the top half.
                text = ("--block-width %d is narrower than the widest register in "
                        "the map (%d bits)" % (self.width, natural))
                self.diag.error(self.top, Codes.PAD, text)
                raise ValueError(text)
        else:
            self.width = natural

        for reg in widths.multiword:
            self._inst_notes.setdefault(reg.get_path(), []).append(self.diag.warn(
                reg, Codes.MULTIWORD,
                "register '%s' has accesswidth %d < regwidth %d; fw_reg_block "
                "access is word-atomic, so the model behaves as if the register "
                "were accessible in a single access" % (
                    reg.inst_name, reg.get_property("accesswidth"),
                    reg.get_property("regwidth")),
                prop="accesswidth"))

        self._check_endianness(self.top)
        # `bridge` is legal only on the root addrmap, so this is the only place it
        # can appear.
        if isinstance(self.top, AddrmapNode) and self.top.get_property("bridge"):
            self.diag.warn(
                self.top, Codes.BRIDGE,
                "addrmap '%s' is a bridge; fw-hdl has no bridge concept, so the "
                "sub-maps are emitted as ordinary nested blocks" %
                self.top.inst_name, prop="bridge")

        top_def = self._build_block(self.top)

        pkg = FwPackage(
            name=self.package_name,
            structs=self._structs,
            blocks=self._blocks,
            top=top_def,
            messages=list(self.diag.records),
        )
        return pkg

    # -- blocks ------------------------------------------------------------
    def _build_block(self, node: "Node") -> FwBlockDef:
        type_name = self.namer.type_name(node)
        existing = self._blockdefs.get(type_name)

        regs: List[FwRegInst] = []
        subblocks: List[FwBlockInst] = []
        member_names = NameAllocator("_i")

        for child in node.children(unroll=False):
            if isinstance(child, RegNode):
                inst = self._build_reg_inst(child, member_names)
                if inst is not None:
                    regs.append(inst)
            elif isinstance(child, (RegfileNode, AddrmapNode)):
                inst = self._build_block_inst(child, member_names)
                if inst is not None:
                    subblocks.append(inst)
            elif isinstance(child, MemNode):
                self.diag.warn(
                    child, Codes.MEM,
                    "memory '%s' (0x%x bytes at 0x%x) has no fw_reg_block "
                    "counterpart and is omitted from the generated map" % (
                        child.inst_name, child.total_size,
                        child.raw_address_offset))
            elif not self._noted_ignored:
                # Signals and constraints carry no address and have no place in a
                # value-level register model. Noted once, not once per instance.
                self._noted_ignored = True
                self.diag.note(
                    child, Codes.IGNORED,
                    "'%s' (%s) has no address and is not part of the register "
                    "map; components of this kind are ignored" % (
                        child.inst_name, type(child).__name__))

        # Declaration order follows the address map, not the RDL declaration
        # order: a generated map is read as an address map.
        regs.sort(key=lambda r: r.offset)
        subblocks.sort(key=lambda b: b.offset)

        natural = self.width_db.get(node.get_path(), self.width)
        if natural < self.width:
            self.diag.note(
                node, Codes.PAD,
                "block '%s' is naturally %d bits wide but is emitted at the map "
                "width of %d; its registers are padded and its size() stride "
                "grows accordingly" % (node.inst_name, natural, self.width))

        blk = FwBlockDef(
            type_name=type_name,
            width=self.width,
            regs=regs,
            subblocks=subblocks,
            friendly_name=self.namer.friendly_name(node),
            rdl_size=node.size,
        )
        blk.size = blk.compute_size()

        if existing is not None:
            # Same type name reached twice. Under `lexical` that is the point of
            # the exercise -- but only if the two really are the same block.
            if _block_signature(existing) != _block_signature(blk):
                self.diag.error(
                    node, Codes.REUSE,
                    "type name '%s' is reached with two different layouts; use "
                    "--type-style hier, or give the component distinct type "
                    "names" % type_name)
            return existing

        self._blockdefs[type_name] = blk
        self._blocks.append(blk)          # post-order == leaf-first
        return blk

    def _build_block_inst(self, node: "AddressableNode",
                          member_names: NameAllocator) -> Optional[FwBlockInst]:
        notes = self._check_common(node)
        self._check_endianness(node)
        blockdef = self._build_block(node)
        dims, stride = _array_geometry(node)
        return FwBlockInst(
            name=member_names.alloc(sv_ident(node.inst_name, "_i")),
            offset=node.raw_address_offset,
            blockdef=blockdef,
            array_dims=dims,
            array_stride=stride,
            unrolled=bool(dims) and _n_elements(dims) < self.unroll_below,
            notes=tuple(notes) if self.emit_comments else (),
        )

    # -- registers ---------------------------------------------------------
    def _build_reg_inst(self, node: "RegNode",
                        member_names: NameAllocator) -> Optional[FwRegInst]:
        notes = self._check_common(node)
        notes.extend(self._inst_notes.get(node.get_path(), ()))
        if node.is_alias:
            notes.append(self.diag.warn(
                node, Codes.ALIAS,
                "register '%s' is an alias of '%s'; fw-hdl has no aliasing, so "
                "the two are emitted as independent registers" % (
                    node.inst_name, node.alias_primary.inst_name)))
        if node.is_virtual:
            self.diag.warn(
                node, Codes.VIRTUAL,
                "register '%s' is virtual (inside a mem) and is omitted" %
                node.inst_name)
            return None

        regdef = self._build_regdef(node)
        dims, stride = _array_geometry(node)
        access = _reg_access(node)
        return FwRegInst(
            name=member_names.alloc(sv_ident(node.inst_name, "_i")),
            offset=node.raw_address_offset,
            regdef=regdef,
            array_dims=dims,
            array_stride=stride,
            unrolled=bool(dims) and _n_elements(dims) < self.unroll_below,
            notes=tuple(notes) if self.emit_comments else (),
            access=access,
        )

    def _build_regdef(self, node: "RegNode") -> FwRegDef:
        type_name = self.namer.type_name(node)
        cached = self._regdefs.get(type_name)

        regwidth = node.get_property("regwidth")
        W = self.width
        if regwidth < W:
            self.diag.note(
                node, Codes.PAD,
                "register '%s' is %d bits wide and is padded into the %d-bit "
                "block word" % (node.inst_name, regwidth, W))
        elif regwidth > W:
            # Only reachable with an explicit --block-width; already reported.
            regwidth = W

        rdl_fields = sorted(node.fields(), key=lambda f: f.low)
        fields = self._layout(node, rdl_fields, W)
        is_primitive = _is_primitive(rdl_fields, W)
        if is_primitive:
            f = fields[0]
            fields = [FwField(
                name=PRIMITIVE_FIELD_NAME, msb=W - 1, lsb=0,
                sw_write=f.sw_write, hw_write=f.hw_write, rclr=f.rclr,
                pulse=f.pulse, reset=f.reset, orig_name=f.orig_name or f.name, notes=f.notes)]

        regdef = FwRegDef(
            type_name=type_name,
            width=W,
            fields=fields,
            friendly_name=self.namer.friendly_name(node),
            is_primitive=is_primitive,
        )

        if cached is not None:
            if cached.layout_signature() != regdef.layout_signature():
                self.diag.error(
                    node, Codes.REUSE,
                    "register type name '%s' is reached with two different "
                    "layouts; use --type-style hier, or give the component "
                    "distinct type names" % type_name)
            return cached

        self._regdefs[type_name] = regdef
        if not is_primitive:
            self._structs.append(regdef)
        return regdef

    def _layout(self, node: "RegNode", rdl_fields: List["FieldNode"],
                W: int) -> List[FwField]:
        """Pack ``rdl_fields`` into a ``W``-bit struct, MSB-first, with reserved
        slots for every unclaimed range (design §4.3)."""
        names = NameAllocator("_r")
        legal: List[Tuple["FieldNode", str]] = []
        for f in rdl_fields:
            name = names.alloc(sv_ident(f.inst_name, "_f"))
            if name != f.inst_name:
                self.diag.note(
                    f, Codes.NAME,
                    "field '%s' is emitted as struct member '%s'" % (
                        f.inst_name, name))
            legal.append((f, name))

        out: List[FwField] = []          # ascending, reversed at the end
        next_bit = 0
        for f, name in legal:
            if f.low > next_bit:
                out.append(_reserved(names, next_bit, f.low - 1))
            out.append(self._build_field(f, name))
            next_bit = f.high + 1
        if next_bit < W:
            out.append(_reserved(names, next_bit, W - 1))

        total = sum(f.width for f in out)
        if total != W:
            raise ValueError("layout of %s is %d bits, expected %d" % (
                node.get_path(), total, W))
        out.reverse()
        return out

    def _build_field(self, f: "FieldNode", name: str) -> FwField:
        sw = f.get_property("sw")
        hw = f.get_property("hw")
        onread = f.get_property("onread")
        onwrite = f.get_property("onwrite")

        sw_write = sw in _SW_WRITABLE
        hw_write = hw in _HW_WRITABLE or any(
            _is_set(f.get_property(p)) for p in _HW_DRIVER_PROPS)
        rclr = onread == OnReadType.rclr

        notes: List[str] = []
        if onwrite is not None:
            notes.append(self.diag.warn(
                f, Codes.ONWRITE,
                "field '%s': onwrite=%s has no fw-hdl equivalent; the field is "
                "emitted as an ordinary writable field" % (
                    f.inst_name, onwrite.name), prop="onwrite"))
        if onread == OnReadType.rset:
            notes.append(self.diag.warn(
                f, Codes.ONREAD_RSET,
                "field '%s': onread=rset has no fw-hdl equivalent (only rclr "
                "exists)" % f.inst_name, prop="onread"))
        if f.get_property("counter"):
            notes.append(self.diag.warn(
                f, Codes.COUNTER,
                "field '%s' is a counter; fw-hdl models the value only, not the "
                "increment/decrement behavior" % f.inst_name, prop="counter"))
        if f.get_property("intr"):
            notes.append(self.diag.warn(
                f, Codes.INTR,
                "field '%s' is an interrupt field; enable/mask/haltmask "
                "aggregation is not modeled" % f.inst_name, prop="intr"))
        for prop in ("swacc", "swmod"):
            if f.get_property(prop):
                notes.append(self.diag.warn(
                    f, Codes.SIDE_EFFECT,
                    "field '%s': '%s' side effect is not modeled" % (
                        f.inst_name, prop), prop=prop))
        if sw in _SW_WRITE_ONLY and _reg_sw_readable(f.parent):
            # A register with no readable field at all is emitted FW_REG_WO and
            # reads as 0 (_reg_access); only a write-only field in a register
            # software also reads is lossy.
            notes.append(self.diag.warn(
                f, Codes.WRITE_ONLY,
                "field '%s' is write-only (sw=%s); fw-hdl has no write-only "
                "concept, so software reads return the stored value" % (
                    f.inst_name, sw.name), prop="sw"))
        if sw in _SW_WRITE_ONCE:
            notes.append(self.diag.warn(
                f, Codes.WRITE_ONCE,
                "field '%s' is write-once (sw=%s); fw-hdl has no once-only "
                "latch, so it is emitted as ordinarily writable" % (
                    f.inst_name, sw.name), prop="sw"))

        return FwField(
            name=name,
            msb=f.high,
            lsb=f.low,
            sw_write=sw_write,
            hw_write=hw_write,
            rclr=rclr,
            pulse=bool(f.get_property("singlepulse")),
            reset=self._reset_of(f),
            orig_name=f.inst_name if f.inst_name != name else None,
            notes=tuple(notes) if self.emit_comments else (),
        )

    def _reset_of(self, f: "FieldNode") -> int:
        reset = f.get_property("reset")
        if reset is None:
            return 0
        if isinstance(reset, int):
            return reset & ((1 << f.width) - 1)
        # A reset that references another field/signal is a hardware behavior, not
        # a value -- fw_reg only holds a constant.
        self.diag.warn(
            f, Codes.SIDE_EFFECT,
            "field '%s' has a non-constant reset; 0 is used instead" %
            f.inst_name, prop="reset")
        return 0

    # -- shared checks -----------------------------------------------------
    def _check_common(self, node: "AddressableNode") -> List[str]:
        notes: List[str] = []
        # An addrmap instanced inside an addrmap is external by definition in
        # SystemRDL, so that alone says nothing about implementation. Only an
        # explicitly external reg/regfile/mem is a construct with no fw-hdl form.
        if node.external and not isinstance(node, AddrmapNode):
            notes.append(self.diag.warn(
                node, Codes.EXTERNAL,
                "'%s' is external; fw-hdl has no external-component hook, so it "
                "is emitted as an ordinary internal component" % node.inst_name))
        return notes

    def _check_endianness(self, node: "Node") -> None:
        if not isinstance(node, AddrmapNode):
            return
        for prop in ("bigendian", "littleendian"):
            if node.get_property(prop):
                self.diag.note(
                    node, Codes.ENDIAN,
                    "'%s' on '%s' has no meaning in a value-level register model "
                    "and is ignored" % (prop, node.inst_name))


# -- helpers ---------------------------------------------------------------
def _reserved(names: NameAllocator, lsb: int, msb: int) -> FwField:
    base = "reserved_%d" % lsb if msb == lsb else "reserved_%d_%d" % (msb, lsb)
    return FwField(name=names.alloc(base), msb=msb, lsb=lsb, is_reserved=True)


def _is_primitive(rdl_fields: List["FieldNode"], W: int) -> bool:
    """A register with no layout worth a typedef (design §4.3 rule 5)."""
    if not rdl_fields:
        return True
    if len(rdl_fields) != 1:
        return False
    f = rdl_fields[0]
    return f.low == 0 and f.high == W - 1


def _is_set(value) -> bool:
    """True if an RDL property that may be a bool *or* a reference is present."""
    return value is not None and value is not False


def _array_geometry(node: "AddressableNode") -> Tuple[Tuple[int, ...], int]:
    if not node.is_array:
        return ((), 0)
    return (tuple(node.array_dimensions or ()), node.array_stride or 0)


def _n_elements(dims: Tuple[int, ...]) -> int:
    n = 1
    for d in dims:
        n *= d
    return n


def _reg_sw_readable(node: "RegNode") -> bool:
    return any(f.is_sw_readable for f in node.fields())


def _reg_access(node: "RegNode") -> Optional[str]:
    """The fw-hdl decode access of a register (``fw_reg_access_e``).

    A register with no sw-readable field is write-only: the block decodes no
    read to it, so a read there returns 0 (or reaches a read-only register at
    the same offset). A register with no sw-writable field is marked read-only
    only when it shares its offset (SystemRDL 10.1-h, which allows exactly an
    sw=r / sw=w pair); a lone read-only register stays FW_REG_RW, so bus writes
    still reach it and its write hooks, as before this existed.
    """
    readable = _reg_sw_readable(node)
    writable = any(f.is_sw_writable for f in node.fields())
    if writable and not readable:
        return "FW_REG_WO"
    if readable and not writable and node.has_overlaps:
        return "FW_REG_RO"
    return None


def _block_signature(blk: FwBlockDef) -> str:
    parts = ["w%d" % blk.width]
    for r in blk.regs:
        parts.append("r:%s:%x:%s:%s:%s" % (
            r.name, r.offset, r.regdef.type_name, ",".join(map(str, r.array_dims)),
            r.access or ""))
    for b in blk.subblocks:
        parts.append("b:%s:%x:%s:%s" % (
            b.name, b.offset, b.blockdef.type_name, ",".join(map(str, b.array_dims))))
    return "|".join(parts)


def build_package(node: "Node", package_name: str, diag: Diagnostics,
                  **kwargs) -> FwPackage:
    """Convenience wrapper: elaborate ``node`` into an :class:`FwPackage`."""
    if isinstance(node, RootNode):
        node = node.top
    return Builder(node, package_name, diag, **kwargs).build()
