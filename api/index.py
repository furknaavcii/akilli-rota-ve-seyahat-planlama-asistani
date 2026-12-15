"""Vercel Python Serverless giris noktasi."""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from typing import Optional

from src.models import TripPlan
from src.planner import TripPlanService
from src.web_ui import TravelWebRequestHandler


class _ServerAdapter:
    """Vercel ortami icin TravelWebHTTPServer arayuzunu saglayan hafif uyarlayici."""

    def __init__(self) -> None:
        self.service = TripPlanService()
        self.plan_cache: OrderedDict[str, TripPlan] = OrderedDict()
        self.cache_lock = threading.Lock()

    def store_plan(self, plan: TripPlan) -> str:
        plan_id = uuid.uuid4().hex[:12]
        with self.cache_lock:
            self.plan_cache[plan_id] = plan
            while len(self.plan_cache) > 30:
                self.plan_cache.popitem(last=False)
        return plan_id

    def get_plan(self, plan_id: str) -> Optional[TripPlan]:
        with self.cache_lock:
            return self.plan_cache.get(plan_id)


_SERVER_ADAPTER = _ServerAdapter()


class handler(TravelWebRequestHandler):
    """Vercel tarafindan beklenen BaseHTTPRequestHandler alt sinifi."""

    server = _SERVER_ADAPTER  # type: ignore[assignment]

    def setup(self) -> None:
        super().setup()
        if not hasattr(self.server, "service"):
            self.server = _SERVER_ADAPTER  # type: ignore[assignment]
