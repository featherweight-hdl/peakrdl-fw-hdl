Customizing the output
======================

Rendering is Jinja, and every template can be overridden. The mechanism is the
one PeakRDL-uvm uses, so if you already override templates there, this will look
familiar.

.. code-block:: toml

    # peakrdl.toml
    [fw-hdl]
    user_template_dir = "my_templates"
    user_template_context = { company = "Acme Inc" }

or, as a library:

.. code-block:: python

    x = FwHdlExporter(user_template_dir="my_templates",
                      user_template_context={"company": "Acme Inc"})

A file in ``user_template_dir`` with the same name as a shipped template
replaces it. To *extend* rather than replace, import the shipped one through the
``base:`` prefix:

.. code-block:: jinja

    {% import 'base:masks.sv' as base_masks with context %}
    {% macro helper(h) %}
    // (c) {{ company }}
    {{ base_masks.helper(h)|trim }}
    {% endmacro %}

``user:`` reaches the override directory explicitly, for the same reason.

The templates
-------------

.. list-table::
   :header-rows: 1
   :widths: 24 76

   * - Template
     - Renders
   * - ``top_pkg.sv``
     - the package wrapper (``--file-type package``)
   * - ``top_include.svh``
     - the include-guarded wrapper (``--file-type header``)
   * - ``main.sv``
     - the body: the struct section, then the block section
   * - ``struct.sv``
     - ``definition(regdef)`` -- one packed-struct typedef
   * - ``reg_block.sv``
     - ``definition(blockdef)`` -- one block class
   * - ``masks.sv``
     - ``helper(h)`` -- one static mask/reset helper

The template context
--------------------

Templates get the model plus a set of pure rendering functions. They should not
compute layout themselves; everything below is a function of
:class:`~peakrdl_fw_hdl.model.FwPackage` alone.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Name
     - What it is
   * - ``pkg``
     - the :class:`~peakrdl_fw_hdl.model.FwPackage`: ``.structs``, ``.blocks``
       (leaf-first), ``.top``
   * - ``version``
     - the exporter version, for the banner
   * - ``comments``
     - False under ``--no-comments``
   * - ``package_name`` / ``include_guard``
     - the wrapper's identifiers
   * - ``struct_members(regdef, comments)``
     - formatted, column-aligned struct member lines
   * - ``decl_lines(block, inst, comments)``
     - one member declaration, plus any annotation lines above it
   * - ``construct(inst)``
     - the constructor statements that create and place one instance
   * - ``mask_helpers(block)``
     - ``[{name, type, literal, reg, arg}]`` -- the helpers the block needs
   * - ``decl_comment(inst)`` / ``sizeof_comment(block)`` / ``hex_literal(v, W)``
     - small formatting helpers

Anything in ``user_template_context`` is merged in on top, so a name there wins.

A worked override
-----------------

Add a company banner to every struct:

.. code-block:: jinja

    {# my_templates/struct.sv #}
    {% macro definition(s) %}
    // {{ company }} -- {{ s.friendly_name }}
    typedef struct packed {
    {% for line in struct_members(s, comments) %}
        {{ line }}
    {% endfor %}
    } {{ s.struct_name }};
    {% endmacro %}

.. note::

   The Jinja environment runs with ``trim_blocks``, ``lstrip_blocks`` and
   ``StrictUndefined``. A block tag owns its line (so templates can be indented
   for readability), and a typo in a context name is an error rather than an
   empty string.
