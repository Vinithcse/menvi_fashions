from django import template

register = template.Library()


@register.filter
def get_item(mapping, key):
    return mapping.get(key, 0)


@register.simple_tag(takes_context=True)
def seller_report_access(context):
    user = context['request'].user
    roles = set(user.groups.values_list('name', flat=True))
    full = bool(roles & {'Owner', 'Manager', 'Accounts'})
    stock = full or bool(roles & {'Order Processor', 'Inventory Staff'})
    return {'full': full, 'stock': stock}
