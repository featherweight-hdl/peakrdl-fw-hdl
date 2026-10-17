"""SystemVerilog surface syntax: literals, declarations, constructor statements.

Everything here is a pure function of the :mod:`model` -- no ``systemrdl`` nodes,
no I/O. The Jinja templates call these so a user override can rearrange the
output without re-deriving what to emit (design §4.5).
"""

import textwrap
from typing import List, Tuple

from .model import FwBlockDef, FwField, FwRegDef, FwRegInst

#: fw_reg constructor arguments, in formal order:
#: (argument, FwRegDef attribute, FwField attribute, default; -1 == all ones)
MASK_ARGS = (
    ("reset", "reset", None, 0),
    ("sw_wmask", "sw_wmask", "sw_write", -1),
    ("hw_wmask", "hw_wmask", "hw_write", 0),
    ("rclr_mask", "rclr_mask", "rclr", 0),
    ("pulse_mask", "pulse_mask", "pulse", 0),
)


# -- literals --------------------------------------------------------------
def hex_literal(value: int, width: int) -> str:
    """``32'hFFFF_FFFC`` -- sized, and grouped so a reader can count nibbles."""
    digits = (width + 3) // 4
    s = "%0*X" % (digits, value)
    groups = []
    while s:
        groups.insert(0, s[-4:])
        s = s[:-4]
    return "%d'h%s" % (width, "_".join(groups))


#: Room a struct literal has on one line, once ``masks.sv`` has placed it after
#: ``return `` inside a class in a package (12 columns of indent + 11).
_LITERAL_WIDTH = 62


def mask_struct_literal(regdef: FwRegDef, attr: str) -> List[str]:
    """``'{ ch_en:1, prio:'1, default:'0 }`` for one of the mask words."""
    parts = []
    for f in regdef.fields:
        if getattr(f, attr):
            parts.append("%s:%s" % (f.name, "1" if f.width == 1 else "'1"))
    parts.append("default:'0")
    return _struct_literal(parts)


def reset_struct_literal(regdef: FwRegDef) -> List[str]:
    """``'{ prio:4'h3, default:'0 }`` -- reset read field by field, not as a blob."""
    parts = []
    for f in regdef.fields:
        if f.reset:
            parts.append("%s:%s" % (f.name, hex_literal(f.reset, f.width)))
    parts.append("default:'0")
    return _struct_literal(parts)


def _struct_literal(parts: List[str]) -> List[str]:
    """Join ``parts`` into a ``'{...}`` literal, wrapped across lines so a wide
    mask stays readable. The template aligns the continuation lines."""
    lines: List[str] = []
    cur = "'{ "
    for i, p in enumerate(parts):
        item = p + ("," if i != len(parts) - 1 else "")
        if cur.strip() not in ("'{",) and len(cur) + len(item) > _LITERAL_WIDTH:
            lines.append(cur.rstrip())
            cur = ""
        cur += item + " "
    lines.append(cur + "}")
    return lines


# -- constructor arguments -------------------------------------------------
def helper_name(regdef: FwRegDef, arg: str) -> str:
    """Mask helpers are named after the register *type*, not the instance.

    Two instances of one register type have, by construction, identical masks --
    naming per instance would emit 31 identical functions for a 31-element
    channel array.
    """
    return "%s__%s" % (regdef.type_name, arg)


def mask_helpers(block: FwBlockDef) -> List[dict]:
    """The static single-``return`` helpers a block needs, in declaration order.

    Only struct-typed registers get helpers; a primitive register's masks are
    plain literals in the constructor call.
    """
    out: List[dict] = []
    seen = set()
    for inst in block.regs:
        d = inst.regdef
        if d.is_primitive:
            continue
        for arg, attr, field_attr, default in MASK_ARGS:
            value = getattr(d, attr)
            if _is_trivial(value, default, d.full_mask):
                continue
            if value in (0, d.full_mask):
                continue                      # emitted as '0 / '1 inline
            name = helper_name(d, arg)
            if name in seen:
                continue
            seen.add(name)
            literal = (reset_struct_literal(d) if field_attr is None
                       else mask_struct_literal(d, field_attr))
            out.append({
                "name": name,
                "type": d.struct_name,
                "literal": literal,
                "reg": inst.name,
                "arg": arg,
            })
    return out


def _is_trivial(value: int, default: int, full: int) -> bool:
    """True when the value equals ``fw_reg``'s default and can be omitted."""
    return value == (full if default == -1 else default)


def ctor_args(inst: FwRegInst) -> List[str]:
    """Named constructor arguments beyond ``name``/``parent``/``offset``.

    Named, always: a positional call would silently re-bind if fw-hdl ever
    inserts an argument (design §4.5).
    """
    d = inst.regdef
    args: List[str] = []
    for arg, attr, _field_attr, default in MASK_ARGS:
        value = getattr(d, attr)
        if _is_trivial(value, default, d.full_mask):
            continue
        if value == 0:
            expr = "'0"
        elif value == d.full_mask:
            expr = "'1"
        elif d.is_primitive:
            expr = hex_literal(value, d.width)
        else:
            expr = "%s()" % helper_name(d, arg)
        args.append(".%s(%s)" % (arg, expr))
    if inst.access is not None:
        args.append(".access(%s)" % inst.access)
    return args


# -- declarations ----------------------------------------------------------
def struct_members(regdef: FwRegDef, comments: bool = True) -> List[str]:
    """Formatted struct member lines, MSB-first, column-aligned.

    An ``// UNSUPPORTED:`` annotation goes on its own line above the member it
    belongs to: appended to the member line it would push the bit range off the
    right of the screen, which is exactly where nobody reads it.
    """
    types = [_member_type(f) for f in regdef.fields]
    tw = max(len(t) for t in types) if types else 0
    nw = max((len(f.name) for f in regdef.fields), default=0)
    lines = []
    for f, t in zip(regdef.fields, types):
        line = "%-*s %s;" % (tw, t, f.name)
        if comments:
            for note in f.notes:
                lines.extend(note_lines(note))
            line = "%-*s // %s" % (tw + nw + 2, line, field_comment(f))
        lines.append(line.rstrip())
    return lines


def _member_type(f: FwField) -> str:
    return "bit" if f.width == 1 else "bit [%d:%d]" % (f.width - 1, 0)


def field_comment(f: FwField) -> str:
    """``31:23 RESERVED`` / ``0 RW reset=0x1 (was 'type')``."""
    bits = "%d" % f.msb if f.width == 1 else "%d:%d" % (f.msb, f.lsb)
    parts = [bits, f.access()]
    if f.reset:
        parts.append("reset=0x%x" % f.reset)
    if f.orig_name:
        parts.append("(rdl: %s)" % f.orig_name)
    return " ".join(parts)


def decl_parts(inst) -> Tuple[str, str]:
    """``("fw_reg #(ctrl_t)", "ctrl;")`` -- split so a block's declarations line
    up in two columns, the way the hand-written maps are written."""
    if isinstance(inst, FwRegInst):
        type_str = "fw_reg #(%s)" % inst.regdef.sv_type
    else:
        type_str = inst.blockdef.type_name
    name = inst.name if not inst.is_array else "%s[%d]" % (inst.name, inst.n_elements)
    return (type_str, name + ";")


def decl_columns(block: FwBlockDef) -> Tuple[int, int]:
    insts = list(block.regs) + list(block.subblocks)
    if not insts:
        return (0, 0)
    parts = [decl_parts(i) for i in insts]
    return (max(len(t) for t, _ in parts), max(len(n) for _, n in parts))


def decl_lines(block: FwBlockDef, inst, comments: bool = True) -> List[str]:
    """One member declaration, preceded by any ``// UNSUPPORTED:`` annotations."""
    tw, nw = decl_columns(block)
    type_str, name = decl_parts(inst)
    line = "%-*s %-*s" % (tw, type_str, nw, name)
    if not comments:
        return [line.rstrip()]
    out: List[str] = []
    for n in inst.notes:
        out.extend(note_lines(n))
    out.append("%s // %s" % (line, decl_comment(inst)))
    return out


def note_lines(note: str, width: int = 84) -> List[str]:
    """Wrap an ``UNSUPPORTED:`` annotation. A diagnostic that runs off the right
    of the screen is a diagnostic nobody reads."""
    wrapped = textwrap.wrap(note, width=width) or [note]
    return ["// " + wrapped[0]] + ["//   " + w for w in wrapped[1:]]


def decl_comment(inst) -> str:
    if inst.is_array:
        return "0x%04x stride 0x%x [%s]" % (
            inst.offset, inst.array_stride,
            "][".join(str(d) for d in inst.array_dims))
    return "0x%04x" % inst.offset


# -- constructor statements ------------------------------------------------
#: budget for one constructor line, excluding the 8 spaces the class body adds
MAX_LINE = 88


def construct(inst) -> List[str]:
    """The constructor statements that create (and place) one instance."""
    if not inst.is_array:
        return _new_lines(inst, inst.name, _quoted(inst.name), inst.offset)
    if inst.unrolled:
        lines: List[str] = []
        for i, (suffix, off) in enumerate(inst.element_offsets()):
            lines.extend(_new_lines(
                inst, "%s[%d]" % (inst.name, i),
                _quoted(inst.name + suffix), off))
        return lines
    return _loop(inst)


def _quoted(s: str) -> str:
    return '"%s"' % s


def _new_lines(inst, lhs: str, name_expr: str, offset, indent: str = "") -> List[str]:
    off = "'h%x" % offset if isinstance(offset, int) else offset
    if not isinstance(inst, FwRegInst):
        # A sub-block is constructed, then placed: fw_reg_block does not
        # self-register the way fw_reg does.
        return ["%s%s = new(%s);" % (indent, lhs, name_expr),
                "%sadd_block(%s, %s);" % (indent, lhs, off)]

    head = "%s%s = new(" % (indent, lhs)
    args = [name_expr, "this", off] + ctor_args(inst)
    one = head + ", ".join(args) + ");"
    if len(one) <= MAX_LINE:
        return [one]
    # Too long: the fixed arguments stay on the first line, each named mask
    # argument gets its own, aligned under the opening paren.
    pad = " " * len(head)
    lines = [head + ", ".join(args[:3]) + ","]
    rest = args[3:]
    for i, a in enumerate(rest):
        lines.append(pad + a + (");" if i == len(rest) - 1 else ","))
    return lines


def _loop(inst) -> List[str]:
    n = inst.n_elements
    name_expr = _sformatf(inst)
    off_expr = _offset_expr(inst)
    body = _new_lines(inst, "%s[i]" % inst.name, name_expr, off_expr, indent="    ")
    return ["for (int i = 0; i < %d; i++) begin" % n] + body + ["end"]


def _sformatf(inst) -> str:
    """``$sformatf("ch%0d", i)`` -- multi-dimensional arrays keep their RDL
    indices (``ch0_2``), decomposed from the single flat loop variable."""
    dims = inst.array_dims
    if len(dims) == 1:
        return '$sformatf("%s%%0d", i)' % inst.name
    fmt = inst.name + "_".join(["%0d"] * len(dims))
    args = ", ".join(_index_expr(dims, j) for j in range(len(dims)))
    return '$sformatf("%s", %s)' % (fmt, args)


def _index_expr(dims: Tuple[int, ...], j: int) -> str:
    """Recover RDL index ``j`` from the flat loop variable ``i``."""
    div = 1
    for d in dims[j + 1:]:
        div *= d
    expr = "i" if div == 1 else "i/%d" % div
    if j > 0:
        expr = "(%s)%%%d" % (expr, dims[j]) if div != 1 else "%s%%%d" % (expr, dims[j])
    return expr


def _offset_expr(inst) -> str:
    """``'h20 + i*'h20`` -- multi-dimensional arrays are contiguous row-major, so
    the flat index needs a single term."""
    return "'h%x + i*'h%x" % (inst.offset, inst.array_stride)


def sizeof_comment(block: FwBlockDef) -> str:
    return "size 0x%x bytes" % block.size
