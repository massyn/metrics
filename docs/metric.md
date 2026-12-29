{%- macro icon(text) -%}
    {%- if text == 'control' -%}
        ![control](https://img.shields.io/badge/CONTROL-1E90FF)
    {%- elif text == 'risk' -%}
        ![risk](https://img.shields.io/badge/RISK-DC143C)
    {%- elif text == 'performance' -%}
        ![performance](https://img.shields.io/badge/PERFORMANCE-32CD32)
    {%- else -%}
        {{ text }}
    {%- endif -%}
{%- endmacro -%}

# {{ data['title'] }}

## Description

{{ data['description'] }}

## Details

| Attribute | Value |
|-----------|-------|
|**Metric id**|`{{ data['metric_id'] }}`|
|**Domain**|{{ data['domain'] }}|
|**Target**|{{ "{:g}".format(data['slo'] * 100) }}% (red below {{ "{:g}".format(data['slo_min'] * 100) }}%)|
|**Weight**|{{ data['weight'] }}|
|**Type**|{{ icon(data['type']) }}|

{% for v in data['variants'] %}
{% set tool = data['tools'][v.filename] %}
{% set level = '###' if tool else '##' %}
{% if tool %}
## {{ tool }}
{% endif %}

{% if v.how %}
{{ level }} How we measure it

{{ v.how }}
{% endif %}

{% if v.query %}
{{ level }} Code

```sql
{{ v.query }}
```
{% elif tool or not data['measured'] %}
There is no query for this metric yet.
{% endif %}
{% endfor %}
