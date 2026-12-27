import os
import random
import time

from ai_sales_agent.adapters.gemini import Gemini, GeminiUnavailable
from ai_sales_agent.models import Context
from ai_sales_agent.ports import Completion


def requests_per_minute() -> int | None:
    value = os.getenv("EVAL_REQUESTS_PER_MINUTE")
    if value is None:
        return None
    if not value.isdecimal() or int(value) < 1:
        raise ValueError("EVAL_REQUESTS_PER_MINUTE must be a positive integer")
    return int(value)


class EvaluationRequests:
    """One sequential schedule across all cases, outside each request's timeout."""

    def __init__(
        self,
        client: Gemini,
        rpm: int | None,
        clock=time.monotonic,
        sleep=time.sleep,
        jitter=random.random,
    ):
        if client.attempts != 1:
            raise ValueError("Evaluation requires a single-attempt client")
        self.client = client
        self.interval = 60 / rpm if rpm else 0
        self.clock = clock
        self.sleep = sleep
        self.jitter = jitter
        self.starts: list[float] = []
        self.failures: list[str] = []

    def extract(self, context: Context) -> Completion:
        delays = iter((1, 2, 4, 8))
        while True:
            if self.starts:
                wait = self.starts[-1] + self.interval - self.clock()
                if wait > 0:
                    self.sleep(wait)
            self.starts.append(self.clock())
            try:
                return self.client.extract(context)
            except GeminiUnavailable as error:
                self.failures.append(error.reason)
                delay = next(delays, None)
                if (
                    error.reason == "daily_quota"
                    or not error.retryable
                    or delay is None
                ):
                    raise
                self.sleep(delay + self.jitter())
