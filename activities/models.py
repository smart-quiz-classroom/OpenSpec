from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class Activity(models.Model):
    class State(models.TextChoices):
        PREPARING = 'PREPARING', '準備中'
        RUNNING = 'RUNNING', '進行中'
        FINISHED = 'FINISHED', '已結束'

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    name = models.CharField(max_length=160)
    state = models.CharField(max_length=12, choices=State.choices, default=State.PREPARING)
    state_version = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']


class ActivityParticipation(models.Model):
    activity = models.ForeignKey(Activity, related_name='participants', on_delete=models.CASCADE)
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    group_name = models.CharField(max_length=80)
    position = models.PositiveIntegerField()

    class Meta:
        ordering = ['position', 'id']
        constraints = [
            models.UniqueConstraint(fields=['activity', 'account'], name='one_representative_per_activity'),
            models.UniqueConstraint(Lower('group_name'), 'activity', name='unique_activity_group_name'),
        ]


class QuestionGroup(models.Model):
    activity = models.ForeignKey(Activity, related_name='question_groups', on_delete=models.CASCADE)
    number = models.CharField(max_length=40)
    position = models.PositiveIntegerField()
    state = models.CharField(max_length=10, choices=[
        ('PENDING', '尚未開放'), ('OPEN', '作答中'), ('REVEALED', '已公布'), ('NOT_RUN', '未進行')
    ], default='PENDING')
    opened_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['position']
        constraints = [
            models.UniqueConstraint(fields=['activity', 'number'], name='unique_activity_question_group_number'),
            models.UniqueConstraint(fields=['activity', 'position'], name='unique_activity_question_group_position'),
            models.UniqueConstraint(condition=models.Q(state='OPEN'), fields=['activity'], name='one_open_question_group'),
        ]


class Question(models.Model):
    class State(models.TextChoices):
        PENDING = 'PENDING', '尚未開放'
        OPEN = 'OPEN', '作答中'
        REVEALED = 'REVEALED', '已公布'
        NOT_RUN = 'NOT_RUN', '未進行'

    activity = models.ForeignKey(Activity, related_name='questions', on_delete=models.CASCADE)
    number = models.CharField(max_length=40)
    position = models.PositiveIntegerField()
    state = models.CharField(max_length=10, choices=State.choices, default=State.PENDING)
    opened_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    target = models.JSONField()
    group = models.ForeignKey(QuestionGroup, related_name='questions', null=True, blank=True,
                              on_delete=models.CASCADE)
    sub_position = models.PositiveIntegerField(default=1)
    text_snapshot = models.TextField(blank=True)

    class Meta:
        ordering = ['position']
        constraints = [
            models.UniqueConstraint(fields=['activity', 'position'], name='unique_activity_question_position'),
            models.UniqueConstraint(fields=['group', 'sub_position'], name='unique_question_group_sub_position'),
        ]
