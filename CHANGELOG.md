# Changelog

## 0.1.0 — unreleased

First working version. Exports a SystemRDL register model as Featherweight-HDL
class source.

**Mapping**

- Packed-struct field layouts, MSB-first, with `reserved_<msb>_<lsb>` padding to
  the block word; a register that is one full-width field (or fieldless) is
  emitted as `fw_reg #(bit [W-1:0])` with no typedef.
- `sw`/`hw`/`onread`/`we`/`hwset`/`hwclr`/`counter`/`next` → the four fw-hdl
  behavior words (`reset`, `sw_wmask`, `hw_wmask`, `rclr_mask`).
- Nested regfiles and addrmaps, register arrays and block arrays (loop or
  unrolled below `--unroll-below`), multi-dimensional arrays linearized to one
  affine loop.
- One data width per map, from the widest `regwidth`; narrower registers padded.
- Lexical type reuse (`--type-style lexical`) or per-instance naming (`hier`).
- Explicit offsets and named constructor arguments throughout.

**Diagnostics**

- 16 stable message codes for everything fw-hdl cannot represent, each carrying a
  SystemRDL source reference and an `// UNSUPPORTED:` annotation in the generated
  source. `--strict` promotes them to errors and suppresses the output file.

**Verification**

- The generated map compiles and simulates under Verilator against the fw-hdl
  library, checked by a testbench generated from the same model.
- `--fe-compat` runs fw-hdl's synthesis front end over the output and checks that
  it recovers the same register map, so an export that stops being *lowerable*
  cannot do so silently.

**Requires** a fw-hdl containing the `fe/reg_mapper.py` fixes described in
`docs/design.md` §5.1 (constructor arguments resolved by formal name;
self-registering registers discovered at their construction site; arrayed
register members recognized).
