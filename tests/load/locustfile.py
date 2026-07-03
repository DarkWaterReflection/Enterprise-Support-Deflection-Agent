"""Load test for the /chat endpoint.

Run against a deployed instance:

    locust -f tests/load/locustfile.py --host https://your-api.onrender.com

Open http://localhost:8089 to drive the swarm. Watch p95 latency and error rate; the
agent's per-conversation cost is visible at GET /metrics.
"""
from __future__ import annotations

import random

from locust import HttpUser, between, task

QUESTIONS = [
    "How long do I have to return an item?",
    "What are the shipping options and costs?",
    "How do I reset my password?",
    "Can I get a refund for order ORD-1002?",
    "What subscription plans do you offer?",
    "I want to speak to a human.",
]


class SupportUser(HttpUser):
    wait_time = between(1, 4)

    @task(5)
    def ask(self):
        self.client.post("/chat", json={"message": random.choice(QUESTIONS)}, name="/chat")

    @task(1)
    def health(self):
        self.client.get("/health", name="/health")
