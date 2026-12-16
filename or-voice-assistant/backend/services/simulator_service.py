"""Pretends to be the patient monitor: appends a slightly drifting reading every few seconds."""
import asyncio
import logging
import random

import config
import storage

logger = logging.getLogger(__name__)


def _bounded(value: float, low: float, high: float) -> float:
    return min(max(value, low), high)


def next_reading(code: str, last: dict, rng: random.Random) -> tuple[float, float | None]:
    if code == "bp":
        sys_ = _bounded(last["value"] + rng.uniform(-3, 3), 100, 145)
        return round(sys_, 1), round(_bounded(sys_ * 0.62 + rng.uniform(-2, 2), 58, 95), 1)
    if code == "hr":
        return round(_bounded(last["value"] + rng.uniform(-2, 2), 58, 95), 1), None
    if code == "spo2":
        return round(_bounded(last["value"] + rng.uniform(-0.5, 0.5), 96, 100), 1), None
    return round(_bounded(last["value"] + rng.uniform(-0.04, 0.05), 36.0, 37.4), 1), None


async def run() -> None:
    rng = random.Random()
    while True:
        await asyncio.sleep(config.SIMULATION_INTERVAL_S)
        try:
            for code in ("bp", "hr", "spo2", "temp"):
                rows = storage.list_observations(config.ACTIVE_PATIENT_ID, "vital", code, limit=1)
                if rows:
                    v1, v2 = next_reading(code, rows[0], rng)
                    storage.add_observation(config.ACTIVE_PATIENT_ID, "vital", code, v1, v2)
        except Exception:  # noqa: BLE001 - a demo helper must never crash the server
            logger.exception("vitals simulator tick failed")
