{% import 'masks.sv' as masks_tpl with context %}
{% macro definition(b) %}
{% if comments %}
// {{b.friendly_name}} -- {{sizeof_comment(b)}}
{% endif %}
class {{b.type_name}} extends fw_reg_block #({{b.width}});
{% for r in b.regs %}
{% for line in decl_lines(b, r, comments) %}
    {{ line }}
{% endfor %}
{% endfor %}
{% for s in b.subblocks %}
{% for line in decl_lines(b, s, comments) %}
    {{ line }}
{% endfor %}
{% endfor %}

    function new(string name);
        super.new(name);
{% for r in b.regs %}
{% for line in construct(r) %}
        {{ line }}
{% endfor %}
{% endfor %}
{% for s in b.subblocks %}
{% for line in construct(s) %}
        {{ line }}
{% endfor %}
{% endfor %}
    endfunction
{% for h in mask_helpers(b) %}

    {{ masks_tpl.helper(h)|indent|trim }}
{% endfor %}
endclass
{% endmacro %}
