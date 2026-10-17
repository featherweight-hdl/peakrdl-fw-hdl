Limitations
===========

fw-hdl's register contract is four values -- ``reset``, ``sw_wmask``,
``hw_wmask``, ``rclr_mask``. SystemRDL says considerably more than that. This
page is the complete list of what does not fit, what the exporter emits instead,
and what to do about it.

Nothing on this page is silent. Every row produces a message through the
SystemRDL compiler's handler (so it carries file and line), an entry in the
export summary, and -- where it belongs to a field or a register -- an
``// UNSUPPORTED: <code> -- ...`` annotation in the generated source, so the loss
survives into code review.

``--strict`` turns every warning below into an error, and no output file is
written.

Message codes
-------------

.. list-table::
   :header-rows: 1
   :widths: 22 30 48

   * - Code
     - Construct
     - What is emitted, and what to do
   * - ``FWH-ONWRITE``
     - ``onwrite`` = ``woclr`` / ``woset`` / ``wot`` / ``wzc`` / ``wzs`` /
       ``wzt`` / ``wclr`` / ``wset``
     - An ordinary writable field. ``fw_reg_base::write_val`` has no
       write-transform hook. Model the transform in the consumer: attach an
       ``fw_reg_wr_if`` observer and apply it there.
   * - ``FWH-RSET``
     - ``onread = rset``
     - An ordinary field. Only ``rclr`` exists. A read provider
       (``fw_reg_rd_if``) can supply set-on-read behavior from the consumer side.
   * - ``FWH-COUNTER``
     - ``counter``
     - The field's bits are marked hardware-writable. The increment/decrement
       behavior is the consumer's; the register model holds the value.
   * - ``FWH-INTR``
     - ``intr`` / ``enable`` / ``mask`` / ``haltmask``
     - The field itself is mapped normally; the interrupt *aggregation* is not
       modeled. Build the OR tree in the consumer.
   * - ``FWH-SIDEEFFECT``
     - ``swacc``, ``swmod``, and a non-constant ``reset``
     - No side effect is generated. ``swmod`` is close to an ``fw_reg_wr_if``
       observer; ``swacc`` has no equivalent. A referenced reset value becomes 0.
   * - ``FWH-WRITEONLY``
     - ``sw = w`` / ``sw = w1``
     - Reported only for a write-only field in a register that also has a
       readable field: such a field is writable, and readable, so software
       reads return the stored value. This is a fidelity loss rather than a
       correctness one for most uses, but a silently readable write-only
       field can mislead a firmware-facing test -- so it is a warning, not a
       verbose note. A register with *no* readable field is modelled exactly
       (``FW_REG_WO``, see :doc:`mapping`) and is not reported.
   * - ``FWH-WRITEONCE``
     - ``sw = rw1`` / ``sw = w1``
     - Ordinarily writable. There is no once-only latch.
   * - ``FWH-MULTIWORD``
     - ``accesswidth < regwidth``
     - The register is emitted at its full width. ``read_val``/``write_val`` are
       word-atomic, so the model behaves as if it were accessible in a single
       access. Split the register in the RDL if the multi-word protocol matters.
   * - ``FWH-ALIAS``
     - ``alias`` registers
     - The alias and its primary are emitted as two independent registers at
       their two offsets. They will not track each other.
   * - ``FWH-EXTERNAL``
     - an explicitly ``external`` reg / regfile / mem
     - Emitted as an ordinary internal component. (An ``addrmap`` nested in an
       ``addrmap`` is external by definition in SystemRDL and is *not* reported.)
   * - ``FWH-VIRTUAL``
     - virtual registers (inside a ``mem``)
     - Omitted, along with the memory.
   * - ``FWH-BRIDGE``
     - ``bridge`` on the root addrmap
     - The sub-maps are emitted as ordinary nested blocks. fw-hdl has no bridge
       concept; the decode is a plain offset decode.
   * - ``FWH-ENDIAN``
     - ``bigendian`` / ``littleendian``
     - Ignored. ``fw_reg_block`` stores ``bit [W-1:0]``; endianness has no
       meaning in a value-level model. Reported as a note, not a warning.
   * - ``FWH-MEM``
     - ``mem``
     - Skipped, with the memory's name and address range named so the gap is
       visible in the address map. There is no ``fw_reg_block`` counterpart yet.
   * - ``FWH-PAD``
     - a register or block narrower than the map's width
     - Padded into the wider word. A note, because it changes ``size()``
       strides. Also the code for ``--block-width`` being set narrower than the
       widest register, which *is* an error.
   * - ``FWH-NAME``
     - an identifier that had to be renamed
     - The new name, with the original in the member comment. A note.
   * - ``FWH-IGNORED``
     - ``signal``, ``constraint`` and anything else without an address
     - Omitted. They have no place in a value-level register map. A note, and
       only the first one is reported.
   * - ``FWH-REUSE``
     - one type name reached with two different layouts
     - An error. Use ``--type-style hier``, or give the components distinct type
       names.

Structural limits
-----------------

**Word-atomic access.** ``fw_reg_block`` decodes one ``W``-wide word per access.
There are no byte enables and no multi-word bursts.

**One width per map.** Because ``add_block`` takes an ``fw_reg_block #(W)``, the
whole hierarchy shares a width. Mixed-width maps are accepted -- narrow registers
are padded -- but the address stride follows the widest register.

**Memories.** Not yet supported; they need an ``fw_mem_block`` class in fw-hdl
first.

**The consumer side is not generated.** Watch sets (``fw_reg_set``), ``on_write``
observers and read providers are properties of a *design*, not of a register map,
so the exporter does not invent them. The register map alone does not say which
registers a design watches.
