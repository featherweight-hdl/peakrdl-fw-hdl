{% macro definition(s) %}
{% if comments %}
// {{s.friendly_name}}
{% endif %}
typedef struct packed {
{% for line in struct_members(s, comments) %}
    {{ line }}
{% endfor %}
} {{s.struct_name}};
{% endmacro %}
