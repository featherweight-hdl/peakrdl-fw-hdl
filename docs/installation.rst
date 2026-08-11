Installation
============

From PyPI
---------

.. code-block:: bash

    pip install peakrdl-fw-hdl[cli]

The ``cli`` extra pulls in `peakrdl-cli`, which provides the ``peakrdl`` command
and discovers this package through the ``peakrdl.exporters`` entry point. Without
it the exporter is still usable as a library (see :doc:`api`).

Inside a Featherweight-HDL workspace
------------------------------------

The project is an `ivpm <https://github.com/fvutils/ivpm>`_ package. In a
workspace that already has fw-hdl checked out:

.. code-block:: bash

    ivpm update
    packages/python/bin/pip install -e .

``ivpm.yaml`` pulls in ``peakrdl``, ``peakrdl-uvm`` (as the structural
reference), ``fw-hdl`` (needed by the SystemVerilog test tiers) and
``dv-flow-librdl``.

fw-hdl version compatibility
----------------------------

The generated source is written against a specific generation of the fw-hdl
class API, so the two move together. As of |release| the exporter emits:

* ``fw_reg_base::new(name, parent, offset, reset, sw_wmask, hw_wmask,
  rclr_mask)`` -- registers **self-register** with the parent block, so the
  generated constructor never calls ``add()``;
* ``fw_reg_block::add_block(block, offset)`` for nested blocks;
* ``fw_reg #(T)`` where ``T`` is a 2-state packed struct, or a plain
  ``bit [W-1:0]`` when the register has no layout worth a typedef.

If fw-hdl's constructor signature changes, generated source stops compiling
rather than binding to the wrong argument -- every call uses **named** arguments
precisely so that a signature change cannot go unnoticed. :doc:`dev` lists the
fw-hdl files this output depends on and what to check when fw-hdl moves.
