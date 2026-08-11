{% macro helper(h) %}
static function {{h.type}} {{h.name}}();
{% if h.literal|length == 1 %}
    return {{h.literal[0]}};
{% else %}
    return {{h.literal[0]}}
{% for line in h.literal[1:-1] %}
              {{ line }}
{% endfor %}
              {{ h.literal[-1] }};
{% endif %}
endfunction
{% endmacro %}
