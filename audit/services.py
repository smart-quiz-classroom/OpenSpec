from .models import OperationLog


def log(actor, activity, event, success=True, summary=''):
    # Callers pass controlled messages, never arbitrary request bodies or exceptions.
    return OperationLog.objects.create(actor=actor, activity=activity, event=event,
                                       success=success, summary=summary[:200])
