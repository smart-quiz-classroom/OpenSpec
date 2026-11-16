from .settings import *  # noqa: F403

# Isolated test database and test-only accounts; production retains Django's hasher.
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
