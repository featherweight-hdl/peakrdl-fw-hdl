PeakRDL-fw-hdl
==============

A `PeakRDL <https://peakrdl.readthedocs.io>`_ export plug-in that turns a
SystemRDL register model into a **Featherweight-HDL register description** --
the SystemVerilog class form built on ``fw_reg_block #(W)`` / ``fw_reg #(T)``.

The output is class-level model source: not RTL, and not a UVM RAL model. It is
consumed both by simulation testbenches and by fw-hdl's own synthesis front end,
which lowers it to a register-block module.

.. code-block:: bash

    peakrdl fw-hdl my_ip.rdl -o my_ip_reg_pkg.sv

What it is good at
------------------

* Emitting the idiom a person would have hand-written: packed-struct field
  layouts, self-registering ``fw_reg`` constructors with explicit offsets, and
  ``for``-loop arrays.
* Being loud about what does not fit. SystemRDL says more than fw-hdl's four
  behavior words can express; every loss is reported at the field that caused
  it, with a stable code, and annotated in the generated source.

.. toctree::
   :maxdepth: 2
   :caption: Contents

   installation
   usage
   mapping
   limitations
   templates
   api
   dev
