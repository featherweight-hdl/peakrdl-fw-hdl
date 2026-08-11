{% import 'struct.sv' as struct_tpl with context %}
{% import 'reg_block.sv' as block_tpl with context %}
{% macro top() %}
{% if pkg.structs %}
// ---- field layouts --------------------------------------------------------
{% for s in pkg.structs %}
{{ struct_tpl.definition(s)|trim }}

{% endfor %}
{% endif %}
// ---- register blocks (leaf-first) -----------------------------------------
{% for b in pkg.blocks %}
{{ block_tpl.definition(b)|trim }}
{% if not loop.last %}

{% endif %}
{% endfor %}
{% endmacro %}
