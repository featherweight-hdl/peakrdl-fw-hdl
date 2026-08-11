Developing
==========

Repository layout
-----------------

.. code-block:: text

    src/peakrdl_fw_hdl/
        __peakrdl__.py    the PeakRDL plug-in: CLI arguments and cfg schema
        exporter.py       FwHdlExporter -- the library API and Jinja setup
        build.py          the RDL walk; every mapping decision lives here
        model.py          the intermediate model the templates render
        svrender.py       SystemVerilog surface syntax (literals, declarations)
        width_listener.py per-block data width
        identifiers.py    name legalization and the type-naming policies
        diagnostics.py    message routing, codes, --strict
        templates/        the Jinja templates
    tests/
        rdl/              the RDL corpus
        unit/             tier A -- the model
        golden/           tier B -- checked-in expected output
        cli/              tier C -- the plug-in
        sv/               tiers D/E -- Verilator compile and simulate

The split that matters is ``build.py`` versus ``svrender.py`` and the templates:
the mapping is real logic and is the part most likely to be wrong, so it produces
an explicit model that can be asserted on without a SystemVerilog compiler.
Templates then do nothing but render.

Running the tests
-----------------

.. code-block:: bash

    pytest tests/unit tests/golden tests/cli    # tiers A-C: fast, pure Python
    pytest tests/sv                             # tiers D/E: needs Verilator
    pytest                                      # everything available

Tiers D and E shell out to ``dfm`` (dv-flow) and need the fw-hdl sources; they
skip themselves when either is missing, so a clean clone still has a working test
suite. Tiers A-C are the working loop; D-F are the truth. A mapping bug that only
D-F catch means tier A is missing a case -- add it there too.

Regenerating goldens
--------------------

.. code-block:: bash

    PEAKRDL_FW_HDL_REGEN_GOLDEN=1 pytest tests/golden

Golden files are reviewed as source. A diff in one during review is a question to
answer, not noise to accept.

The SystemVerilog tiers
-----------------------

``pytest tests/sv`` writes the exported package and a generated self-checking
testbench into ``tests/sv/gen/``, then runs the dv-flow task that Verilates and
simulates them. The testbench's expected values are computed from the same
``FwPackage`` that generated the model, so the two cannot drift.

To run one map by hand:

.. code-block:: bash

    pytest tests/sv -k dma      # regenerate the sources
    dfm run sv.dma              # compile + simulate

The fw-hdl coupling
-------------------

The generated output is written against these fw-hdl files. When fw-hdl moves,
check them:

.. list-table::
   :header-rows: 1
   :widths: 34 66

   * - fw-hdl file
     - What this exporter depends on
   * - ``src/fw_reg_base.svh``
     - the constructor signature
       ``new(name, parent, offset, reset, sw_wmask, hw_wmask, rclr_mask)``, and
       that a register **self-registers** with its parent (so the generated
       constructor must not also call ``add()``)
   * - ``src/fw_reg.svh``
     - ``fw_reg #(T, W = $bits(T))``: ``T`` is 2-state and ``$bits(T)`` must
       equal the block's ``W``
   * - ``src/fw_reg_block.svh``
     - ``add_block(b, offset)``, the uniform ``W/8`` stride, and the
       registers-first decode order
   * - ``python/fw/hdl/fe/reg_mapper.py``
     - the recognizer: single-``return`` struct-literal mask helpers, explicit
       offsets, and ``for (i = 0; i < N; i++)`` loops are emitted in the exact
       forms it constant-folds

The compile tier (T-13) catches a signature change on every pre-merge run, which
is the point of running it against the real library rather than a stub.

Adding a mapping rule
---------------------

#. Add the case to the RDL corpus in ``tests/rdl/`` (or a new file, if it is a
   new theme).
#. Add the row to ``tests/unit/test_access.py`` if it is an access rule, or to
   the relevant ``test_*.py`` otherwise. Write the assertion first.
#. Implement it in ``build.py``.
#. If it changes emitted text, regenerate the goldens and read the diff.
#. If it is something fw-hdl cannot represent, add a code to
   ``diagnostics.Codes``, a row to :doc:`limitations`, and the expected count to
   ``tests/unit/test_diagnostics.py``.

Building the documentation
--------------------------

.. code-block:: bash

    pip install -r docs/requirements.txt
    make -C docs html

The Makefile passes ``-W``: a warning is a build failure.
