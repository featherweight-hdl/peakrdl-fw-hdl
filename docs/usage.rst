Usage
=====

Command line
------------

.. code-block:: bash

    peakrdl fw-hdl my_ip.rdl -o my_ip_reg_pkg.sv [options]

``-o`` is required. The package name is derived from the output file name unless
``--package-name`` says otherwise.

Options
-------

.. list-table::
   :header-rows: 1
   :widths: 26 14 60

   * - Flag
     - Default
     - Effect
   * - ``--file-type {package,header}``
     - ``package``
     - ``package`` emits a self-contained SystemVerilog package. ``header``
       emits an include-guarded ``.svh`` body to drop inside an existing
       package.
   * - ``--type-style {lexical,hier}``
     - ``lexical``
     - ``lexical`` names classes and structs after the RDL lexical type and
       emits one definition per type, so a component instanced twice yields one
       class. ``hier`` names them after the instance's hierarchical path and
       reuses nothing.
   * - ``--package-name NAME``
     - from ``-o``
     - Override the package name.
   * - ``--block-width N``
     - widest register
     - Force the ``fw_reg_block`` data width. Narrower than the widest register
       in the map is an error, not a truncation.
   * - ``--unroll-below N``
     - ``4``
     - Arrays with fewer than N elements are emitted unrolled rather than as a
       ``for`` loop.
   * - ``--strict``
     - off
     - Every construct fw-hdl cannot represent becomes an error, and no output
       file is written. See :doc:`limitations`.
   * - ``--no-comments``
     - off
     - Omit the per-field annotation comments, including the
       ``// UNSUPPORTED:`` notes.
   * - ``--fe-compat``
     - off
     - After writing the file, run fw-hdl's synthesis front end over it and
       check that it recovers the same register map. See below.

Checking that the output still lowers
-------------------------------------

An exported map is meant to be *lowerable* to RTL by fw-hdl's synthesis front
end, not only simulatable. That is a property of two moving parts -- the emitted
idiom and the recognizer that reads it -- and the only honest way to know it
still holds after an fw-hdl upgrade is to run the recognizer on the output:

.. code-block:: bash

    peakrdl fw-hdl my_ip.rdl -o my_ip_reg_pkg.sv --fe-compat

Every field is compared by absolute offset: bit position, width, the three
masks, and the reset value. A mismatch is an error and fails the run; if fw-hdl's
Python package or pyslang is not importable, the check is skipped with a warning
rather than failing.

The same check is available as a library call,
:func:`peakrdl_fw_hdl.fe_compat.check`.

Configuration
-------------

Site-wide options come from ``peakrdl.toml``:

.. code-block:: toml

    [fw-hdl]
    user_template_dir = "my_templates"
    user_template_context = { company = "Acme Inc" }

Both are described in :doc:`templates`.

A worked example
----------------

.. code-block:: text

    reg dma_ch_csr {
        field { sw = rw; hw = r; }                ch_en[0:0];
        field { sw = r;  hw = w; }                busy[10:10];
        field { sw = r;  hw = w; onread = rclr; } int_done[21:21];
    };

    regfile dma_channel_regs {
        dma_ch_csr csr @ 0x00;
    };

    addrmap dma_regs {
        dma_channel_regs ch[31] @ 0x20 += 0x20;
    };

.. code-block:: systemverilog

    package dma_reg_pkg;
        import fw_hdl_pkg::*;

        // ---- field layouts ----------------------------------------------
        typedef struct packed {
            bit [9:0] reserved_31_22; // 31:22 RESERVED
            bit       int_done;       // 21 ROC
            bit [9:0] reserved_20_11; // 20:11 RESERVED
            bit       busy;           // 10 RO
            bit [8:0] reserved_9_1;   // 9:1 RESERVED
            bit       ch_en;          // 0 RW
        } dma_ch_csr_t;

        // ---- register blocks (leaf-first) --------------------------------
        class dma_channel_regs extends fw_reg_block #(32);
            fw_reg #(dma_ch_csr_t) csr; // 0x0000

            function new(string name);
                super.new(name);
                csr = new("csr", this, 'h0,
                          .sw_wmask(dma_ch_csr__sw_wmask()),
                          .hw_wmask(dma_ch_csr__hw_wmask()),
                          .rclr_mask(dma_ch_csr__rclr_mask()));
            endfunction

            static function dma_ch_csr_t dma_ch_csr__sw_wmask();
                return '{ ch_en:1, default:'0 };
            endfunction
            // ... hw_wmask, rclr_mask
        endclass

        class dma_regs extends fw_reg_block #(32);
            dma_channel_regs ch[31]; // 0x0020 stride 0x20 [31]

            function new(string name);
                super.new(name);
                for (int i = 0; i < 31; i++) begin
                    ch[i] = new($sformatf("ch%0d", i));
                    add_block(ch[i], 'h20 + i*'h20);
                end
            endfunction
        endclass
    endpackage: dma_reg_pkg

Consuming the output
--------------------

The generated package imports ``fw_hdl_pkg``, so the fw-hdl library must be on
the compile path. With `dv-flow <https://dv-flow.github.io>`_:

.. code-block:: yaml

    - name: my-ip-regs
      uses: std.FileSet
      with:
        type: systemVerilogSource
        include:
        - my_ip_reg_pkg.sv

    - name: my-ip-img
      uses: hdlsim.vlt.SimImage
      needs: [fw-hdl.hdl.sv-src, my-ip-regs]
      with:
        top: [my_ip_tb]

Instantiate the top block and drive it by byte offset:

.. code-block:: systemverilog

    import my_ip_reg_pkg::*;

    dma_regs regs = new("regs");

    regs.write_val('h20, 32'h0000_0001);   // ch0.csr.ch_en = 1
    got = regs.read_val('h20);             // software read (applies rclr)

Hardware reaches a register through its member handle and the typed projection:

.. code-block:: systemverilog

    regs.ch[0].csr.update('{busy:1, default:'0},   // value
                          '{busy:1, default:'0});  // mask

To lower the map to RTL, hand the block class to fw-hdl's synthesis front end;
see the fw-hdl documentation for ``fw.hdl.fe.reg_mapper``.

Using it as a library
---------------------

.. code-block:: python

    from systemrdl import RDLCompiler
    from peakrdl_fw_hdl import FwHdlExporter

    rdlc = RDLCompiler()
    rdlc.compile_file("my_ip.rdl")
    root = rdlc.elaborate()

    x = FwHdlExporter()
    x.export(root, "my_ip_reg_pkg.sv")

    print(x.diagnostics.summary())

:meth:`~peakrdl_fw_hdl.FwHdlExporter.build` stops before rendering and hands back
the model, which is often what a script actually wants -- see :doc:`api`.
