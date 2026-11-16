from django.conf import settings
from django.db import models


class OperationLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    activity = models.ForeignKey('activities.Activity', null=True, on_delete=models.SET_NULL)
    event = models.CharField(max_length=60)
    success = models.BooleanField(default=True)
    summary = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
