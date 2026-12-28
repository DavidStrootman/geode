"""A Python module that Geode code imports (D3.1)."""

import statistics


def summary(values: list[float]) -> dict[str, float]:
    return {"mean": statistics.mean(values), "max": max(values)}
