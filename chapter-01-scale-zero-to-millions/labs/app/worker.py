"""Queue consumer: takes photo jobs from Redis and 'processes' them slowly."""
import os
import socket
import time

import redis

WORKER_NAME = os.getenv("WORKER_NAME", socket.gethostname())
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
PROCESSING_SECONDS = float(os.getenv("PROCESSING_SECONDS", "3"))
QUEUE_NAME = "photo_jobs"

r = redis.Redis(host=REDIS_HOST, port=6379, decode_responses=True)
print(f"[{WORKER_NAME}] waiting for jobs on '{QUEUE_NAME}'", flush=True)

while True:
    _, job_id = r.brpop(QUEUE_NAME)  # blocks until a job arrives
    r.hset(f"job:{job_id}", mapping={"status": "processing", "worker": WORKER_NAME})
    print(f"[{WORKER_NAME}] processing {job_id}", flush=True)
    time.sleep(PROCESSING_SECONDS)  # pretend to blur / crop the photo
    r.hset(f"job:{job_id}", "status", "done")
    print(f"[{WORKER_NAME}] done {job_id}", flush=True)
