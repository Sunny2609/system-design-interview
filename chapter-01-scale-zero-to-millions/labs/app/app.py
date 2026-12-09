"""Tiny web app for the Chapter 1 lab.

Demonstrates:
  * load balancing (each response says which server served it)
  * stateful vs stateless sessions (SESSION_MODE=memory | redis)
  * async work through a queue (photo jobs pushed to Redis, processed by worker.py)
"""
import json
import os
import socket
import uuid

import redis
from flask import Flask, jsonify, request, make_response

APP_NAME = os.getenv("APP_NAME", socket.gethostname())
SESSION_MODE = os.getenv("SESSION_MODE", "redis")  # "memory" = stateful, "redis" = stateless
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
SESSION_TTL_SECONDS = 3600
QUEUE_NAME = "photo_jobs"

app = Flask(__name__)
r = redis.Redis(host=REDIS_HOST, port=6379, decode_responses=True)
memory_sessions = {}  # only used in stateful mode: lost when this server dies


def save_session(session_id, data):
    if SESSION_MODE == "memory":
        memory_sessions[session_id] = data
    else:
        r.set(f"session:{session_id}", json.dumps(data), ex=SESSION_TTL_SECONDS)


def load_session(session_id):
    if not session_id:
        return None
    if SESSION_MODE == "memory":
        return memory_sessions.get(session_id)
    raw = r.get(f"session:{session_id}")
    return json.loads(raw) if raw else None


@app.get("/")
def index():
    return jsonify(served_by=APP_NAME, session_mode=SESSION_MODE)


@app.get("/healthz")
def healthz():
    return jsonify(status="ok", served_by=APP_NAME)


@app.post("/login")
def login():
    user = request.args.get("user", "ramesh")
    session_id = uuid.uuid4().hex
    save_session(session_id, {"user": user, "cart": ["phone"]})
    resp = make_response(jsonify(logged_in_as=user, served_by=APP_NAME, session_mode=SESSION_MODE))
    resp.set_cookie("session_id", session_id, httponly=True)
    return resp


@app.get("/me")
def me():
    data = load_session(request.cookies.get("session_id"))
    if data is None:
        return jsonify(error="not logged in (session not found on this server)", served_by=APP_NAME), 401
    return jsonify(user=data["user"], cart=data["cart"], served_by=APP_NAME)


@app.post("/photos")
def submit_photo():
    job_id = uuid.uuid4().hex[:8]
    name = request.args.get("name", "photo.jpg")
    r.hset(f"job:{job_id}", mapping={"status": "queued", "photo": name, "accepted_by": APP_NAME})
    r.lpush(QUEUE_NAME, job_id)
    # Reply immediately: the slow work happens in a worker, not in this request.
    return jsonify(job_id=job_id, status="queued", accepted_by=APP_NAME), 202


@app.get("/photos/<job_id>")
def photo_status(job_id):
    job = r.hgetall(f"job:{job_id}")
    if not job:
        return jsonify(error="unknown job"), 404
    return jsonify(job_id=job_id, **job)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
