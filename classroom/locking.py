from threading import RLock

# The local MVP runs in one process. All domain mutations share this lock.
WRITE_LOCK = RLock()
EXPORT_LOCK = RLock()
