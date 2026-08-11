Library API
===========

The exporter is usable directly, without the ``peakrdl`` command. The plug-in in
``peakrdl_fw_hdl.__peakrdl__`` is a thin wrapper over exactly this API.

The exporter
------------

.. autoclass:: peakrdl_fw_hdl.FwHdlExporter
   :members: build, export, render

The model
---------

:meth:`~peakrdl_fw_hdl.FwHdlExporter.build` returns an
:class:`~peakrdl_fw_hdl.model.FwPackage`: the
whole mapping decision, made explicit, with no reference to a ``systemrdl``
node. Rendering is a pure function of it, and so is anything else a script wants
to do with the map -- generating a header, a checking testbench, a report.

.. automodule:: peakrdl_fw_hdl.model
   :members: FwPackage, FwBlockDef, FwBlockInst, FwRegInst, FwRegDef, FwField
   :member-order: bysource

Front-end compatibility
-----------------------

.. automodule:: peakrdl_fw_hdl.fe_compat
   :members: check, FeCompatUnavailable, ROOT_STUB

Diagnostics
-----------

.. automodule:: peakrdl_fw_hdl.diagnostics
   :members: Diagnostics, Codes
   :member-order: bysource

Example: a report instead of a file
-----------------------------------

.. code-block:: python

    from systemrdl import RDLCompiler
    from peakrdl_fw_hdl import FwHdlExporter

    rdlc = RDLCompiler()
    rdlc.compile_file("my_ip.rdl")

    x = FwHdlExporter()
    pkg = x.build(rdlc.elaborate(), package_name="my_ip_reg_pkg")

    for offset, path, regdef in pkg.flat_registers():
        print("0x%04x %-24s sw=%08x hw=%08x rclr=%08x" % (
            offset, path, regdef.sw_wmask, regdef.hw_wmask, regdef.rclr_mask))

    print(pkg.to_text())          # the flat field table
    print(x.diagnostics.summary())
