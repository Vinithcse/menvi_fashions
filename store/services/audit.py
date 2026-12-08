from store.models import AuditLog


def log_action(user, action, object, before=None, after=None, ip=None):
    """Persist a seller audit event without storing model instance internals."""
    changes = {'before': before or {}, 'after': after or {}}
    return AuditLog.objects.create(
        actor=user if getattr(user, 'is_authenticated', False) else None,
        action=str(action)[:100],
        object_type=object.__class__.__name__ if object is not None else 'System',
        object_id=str(getattr(object, 'pk', '') or ''),
        changes=changes,
        ip_address=ip,
    )
