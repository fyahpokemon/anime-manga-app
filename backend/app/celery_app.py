from celery import Celery

from .config import settings

celery = Celery("manga2anime", broker=settings.redis_url, backend=settings.redis_url, include=["app.tasks"])
celery.conf.update(
    task_acks_late=True,               # si el worker muere, la tarea se reintenta
    worker_prefetch_multiplier=1,      # una tarea GPU a la vez por worker
    task_time_limit=3 * 3600,
    task_default_queue="gpu",
)
