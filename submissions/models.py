from django.db import models


class GroupSubmission(models.Model):
    question_group = models.ForeignKey('activities.QuestionGroup', related_name='group_submissions', on_delete=models.PROTECT)
    participation = models.ForeignKey('activities.ActivityParticipation', related_name='group_submissions', on_delete=models.PROTECT)
    request_id = models.UUIDField(unique=True)
    accepted_at_us = models.BigIntegerField(db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['question_group', 'participation'], name='one_group_submission')]


class Submission(models.Model):
    question = models.ForeignKey('activities.Question', related_name='submissions', on_delete=models.PROTECT)
    participation = models.ForeignKey('activities.ActivityParticipation', on_delete=models.PROTECT)
    request_id = models.UUIDField(unique=True)
    answer = models.TextField()
    accepted_at_us = models.BigIntegerField(db_index=True)
    is_correct = models.BooleanField()
    answer_key_version = models.UUIDField()
    group_submission = models.ForeignKey(GroupSubmission, related_name='answers', null=True, blank=True,
                                         on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['question', 'participation'], name='one_answer_per_group_question')]
