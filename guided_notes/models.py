import uuid
from django.conf import settings
from django.db import models


class GuidedNotesSource(models.Model):
    activity = models.OneToOneField('activities.Activity', related_name='source', on_delete=models.CASCADE)
    spreadsheet_id = models.CharField(max_length=200)
    sheet_id = models.BigIntegerField()
    sheet_title = models.CharField(max_length=200)
    snapshot = models.JSONField()
    fingerprint = models.CharField(max_length=64)
    mapping = models.JSONField()


class ExportAttempt(models.Model):
    class Status(models.TextChoices):
        PREVIEWED = 'PREVIEWED', '待確認'
        WRITING = 'WRITING', '寫入中'
        SUCCEEDED = 'SUCCEEDED', '已完成'
        FAILED = 'FAILED', '失敗'
        UNKNOWN = 'UNKNOWN', '待核對'
        STALE = 'STALE', '預覽已過期'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    activity = models.ForeignKey('activities.Activity', related_name='exports', on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PREVIEWED)
    fingerprint = models.CharField(max_length=64)
    items = models.JSONField()
    message = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
