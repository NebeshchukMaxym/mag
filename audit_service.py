"""Concise event logging with no personal answers, grades, passwords or IPs."""
from .models import AuditEvent


def log_event(actor, owner, action, entity, entity_id):
    return AuditEvent.objects.create(actor=actor, owner=owner, action=action,
                                     entity=entity, entity_id=entity_id)
