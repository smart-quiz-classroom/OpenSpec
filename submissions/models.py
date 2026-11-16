from django.db import models


class Submission(models.Model):
    question = models.ForeignKey('activities.Question', related_name='submissions', on_delete=models.PROTECT)
    participation = models.ForeignKey('activities.ActivityParticipation', on_delete=models.PROTECT)
    request_id = models.UUIDField(unique=True)
    answer = models.TextField()
    accepted_at_us = models.BigIntegerField(db_index=True)
    is_correct = models.BooleanField()
    answer_key_version = models.UUIDField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['question', 'participation'], name='one_answer_per_group_question')]
