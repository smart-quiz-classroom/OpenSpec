import uuid
from django.db import models


class AnswerKey(models.Model):
    question = models.OneToOneField('activities.Question', related_name='answer_key', on_delete=models.CASCADE)
    answers = models.JSONField()
    normalizer_version = models.PositiveIntegerField(default=1)
    version = models.UUIDField(default=uuid.uuid4)
