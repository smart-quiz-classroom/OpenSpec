from django.contrib.auth.models import AbstractUser
from django.db import models


class Account(AbstractUser):
    class Role(models.TextChoices):
        TEACHER = 'TEACHER', '教師'
        GROUP = 'GROUP', '組別代表'

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.GROUP)
    created_by = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL)

    def __str__(self):
        return self.get_full_name() or self.username
