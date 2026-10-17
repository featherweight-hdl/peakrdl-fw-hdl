Mapping reference
=================

This is the normative description of what the exporter emits. Every rule here is
pinned by a test; where a table is the specification, the test file that owns it
is named.

The fw-hdl register contract
----------------------------

``fw_reg_base`` models a register as one canonical value plus three masks:

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Member
     - Meaning
   * - ``reset``
     - reset value of the word
   * - ``sw_wmask``
     - bits **software** may write (through the bus, ``write_val``)
   * - ``hw_wmask``
     - bits **hardware** may write (``update_val``); hardware wins on overlap
   * - ``rclr_mask``
     - bits cleared as a side effect of a *software* read
   * - ``pulse_mask``
     - software-written bits that are never stored (``singlepulse``): write
       observers (``fw_reg_wr_if``) receive them set, every read sees 0

That is the whole behavioral vocabulary. Everything SystemRDL expresses is either
mapped onto these five words or reported (see :doc:`limitations`). ``hwclr``
needs no word of its own: it makes the field hardware-writable, and the design
clears it with ``update_val``.

Decode access
-------------

Each register also has a decode *access* (``fw_reg_access_e``): which bus
directions its block routes to it. It is a named constructor argument,
emitted only when it is not the default (``tests/unit/test_split.py``):

.. list-table::
   :header-rows: 1
   :widths: 40 20 40

   * - Register
     - ``.access``
     - Effect
   * - has readable and writable fields
     - (``FW_REG_RW``)
     - as before: reads and writes both decode to it
   * - no sw-readable field
     - ``FW_REG_WO``
     - writes decode to it; a read at its offset reaches the read-only
       register sharing the offset, or returns 0
   * - no sw-writable field, and it shares its offset
     - ``FW_REG_RO``
     - reads decode to it; writes reach the write-only partner
   * - no sw-writable field, alone at its offset
     - (``FW_REG_RW``)
     - unchanged: ``sw_wmask`` is 0, so a write changes nothing, but it still
       reaches the register's write observers

SystemRDL allows two registers at one offset only as such a pair (10.1-h): one
with no sw-writable field and one with no sw-readable field. Examples are a
UART's RX/TX data register and the OpenCores I2C core's TXR/RXR and CR/SR.

Hierarchy
---------

.. list-table::
   :header-rows: 1
   :widths: 34 66

   * - SystemRDL
     - fw-hdl
   * - top ``addrmap``
     - ``class <top> extends fw_reg_block #(W)``
   * - nested ``addrmap`` / ``regfile``
     - nested block class + ``add_block(inst, offset)``
   * - ``reg``
     - ``fw_reg #(T) inst;`` + ``inst = new("inst", this, OFFSET, ...)``
   * - ``field``
     - a member of the packed struct ``T``
   * - array of ``reg``
     - ``fw_reg #(T) inst[N];`` + a ``for`` loop
   * - array of ``regfile`` / ``addrmap``
     - ``sub_t inst[N];`` + a ``for`` loop of ``add_block``
   * - ``mem``
     - skipped, with a warning naming its range
   * - ``signal``, ``constraint``
     - ignored

Classes are emitted **leaf-first**, because a SystemVerilog class must be
declared before it is used.

Offsets are **always explicit**, never left to ``fw_reg_block``'s auto-assign
cursor. The cursor is convenient for hand-authoring; in generated code it turns
an address-map bug into an invisible one. Offsets are parent-relative
(``raw_address_offset``), so a block class is position-independent and one class
can serve every instance of a component.

Arrays
------

An array is emitted as a single affine loop:

.. code-block:: systemverilog

    for (int i = 0; i < 31; i++) begin
        ch[i] = new($sformatf("ch%0d", i));
        add_block(ch[i], 'h20 + i*'h20);
    end

A multi-dimensional RDL array is **linearized into one loop** over the flat,
row-major index. fw-hdl's recognizer only understands
``for (i = 0; i < N; i++)``, so nested loops would compile but not lower. The
instance names keep the RDL indices (``ch0_2``), recovered from the flat loop
variable by division and modulo.

Arrays with fewer than ``--unroll-below`` elements (default 4) are emitted
unrolled, which reads better and sidesteps the loop recognizer entirely.

*Pinned by* ``tests/unit/test_arrays.py``.

Register width and block width
------------------------------

``fw_reg_block #(W)`` carries a single width, and ``add_block`` takes an
``fw_reg_block #(W)`` -- so **one width spans the whole map**: the maximum
``regwidth`` in the top's subtree.

* A register narrower than ``W`` is padded into the word with a high reserved
  slot; its masks are zero there and its offset is unaffected.
* A block whose own registers are narrower is still emitted at the map's ``W``.
  This is reported, because it changes the block's ``size()`` stride.
* ``--block-width N`` forces a width. Narrower than the widest register is an
  error and no file is written.
* ``accesswidth < regwidth`` -- a register accessed in several bus words -- is
  **not representable**: ``read_val``/``write_val`` are word-atomic over ``W``.
  Warned per register (``FWH-MULTIWORD``); the model then behaves as if the
  register were accessible in a single access.

*Pinned by* ``tests/unit/test_widths.py``.

Fields to packed struct
-----------------------

#. One ``typedef struct packed`` per unique register **type**, MSB-first,
   totalling exactly ``W`` bits. ``bit``, not ``logic``: fw-hdl's front end
   requires 2-state so field offsets are recoverable from the member layout.
#. Unclaimed bit ranges become ``bit [w-1:0] reserved_<msb>_<lsb>;``
   (single-bit: ``bit reserved_<n>;``). If a user field already has that name,
   the padding slot is suffixed ``_r``.
#. Each member carries a trailing comment: bit range, derived access, reset, and
   the original RDL name if it had to be changed.
#. A field name that is a SystemVerilog keyword gets an ``_f`` suffix.
#. A register that is **one full-width field** -- or that has no fields at all --
   gets no typedef. It is emitted as ``fw_reg #(bit [W-1:0])``: a struct wrapping
   a single member buys nothing, and fw-hdl's front end already models a
   non-struct ``T`` as one ``value`` field spanning the word, so the lowered
   description is identical either way.

.. code-block:: systemverilog

    typedef struct packed {
        bit [8:0] reserved_31_23; // 31:23 RESERVED
        bit       int_done;       // 21 ROC
        bit [2:0] prio;           // 15:13 RW
        bit       ch_en;          // 0 RW
    } dma_ch_csr_t;

*Pinned by* ``tests/unit/test_layout.py``.

Access to masks
---------------

.. list-table::
   :header-rows: 1
   :widths: 44 56

   * - Condition
     - Effect
   * - ``sw`` in {``rw``, ``w``, ``rw1``, ``w1``}
     - field bits set in ``sw_wmask``
   * - ``hw`` in {``rw``, ``w``}
     - field bits set in ``hw_wmask``
   * - ``we`` / ``wel`` / ``hwset`` / ``hwclr`` / ``counter`` / ``next`` present
     - field bits set in ``hw_wmask`` -- hardware drives it
   * - ``onread == rclr``
     - field bits set in ``rclr_mask``
   * - ``reset`` property
     - the field's slice of the reset word
   * - neither actor writes (a constant field)
     - no mask bits; fw-hdl classifies it ``RESERVED``

The derived access class in the member comment is the same classification
fw-hdl's own ``regmap.RegField.access()`` produces, so a round-trip dump compares
equal: ``RW``, ``RO``, ``RW/hw``, ``ROC``, ``RESERVED``.

*This table is* ``tests/unit/test_access.py``. That file is parametrized over
these rows one for one; it is the specification of the tool.

Mask and reset emission
-----------------------

* All-ones is ``'1``; all-zeros is ``'0``; a value equal to ``fw_reg``'s default
  is omitted entirely. The defaults are ``reset='0``, ``sw_wmask='1``,
  ``hw_wmask='0``, ``rclr_mask='0`` -- note that ``sw_wmask`` defaults to *all*
  writable, so a read-only register passes ``.sw_wmask('0)`` explicitly.
* A register with no struct (the primitive case) uses a sized hex literal:
  ``.reset(32'hDEAD_BEEF)``.
* Anything else comes from a **single-**\ ``return`` **static helper** returning
  a struct literal:

  .. code-block:: systemverilog

      static function dma_ch_csr_t dma_ch_csr__sw_wmask();
          return '{ ine_done:1, prio:'1, ch_en:1, default:'0 };
      endfunction

  This is the exact form fw-hdl's recognizer constant-folds, and it keeps the
  constructor readable. Helpers are named after the register *type*, not the
  instance, so a 31-element array does not produce 31 identical functions.

* Constructor arguments are **always named** (``.reset(...)``,
  ``.sw_wmask(...)``), so a signature change in fw-hdl cannot silently re-bind
  them.

*Pinned by* ``tests/unit/test_templates.py``.

Naming and type reuse
---------------------

``--type-style lexical`` (default)
    The class or struct name is the RDL global type name with ``__`` separators,
    so two instances of one component type share a class and a typedef. When a
    type name is not recoverable, the hierarchical path is used with an
    ``xtern__`` prefix.

``--type-style hier``
    The name comes from the instance's path relative to the top; nothing is
    reused.

Struct typedefs get one extra guard: if the same type name is ever reached with
two different layouts, that is an error (``FWH-REUSE``) rather than a silently
mismatched reuse.

Generated names are ``<Type>`` for classes and ``<Type>_t`` for structs.

*Pinned by* ``tests/unit/test_reuse.py`` *and* ``tests/unit/test_identifiers.py``.
