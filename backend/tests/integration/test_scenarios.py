"""Replay the versioned scenario file against the live API. Each step asserts the documented outcome."""

import json
import os
from pathlib import Path

import pytest

from tests.conftest import CONTRIBUTOR, READER, STEWARD

DEFAULT_SCENARIOS = Path(__file__).resolve().parents[3] / "fixtures" / "scenarios.json"
SCENARIO_FILE = Path(os.environ.get("SCENARIO_FILE") or DEFAULT_SCENARIOS)
SCENARIOS = json.loads(SCENARIO_FILE.read_text())
HEADERS = {"contributor": CONTRIBUTOR, "reader": READER, "steward": STEWARD}


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s["id"])
async def test_scenario_replays_with_documented_outcomes(make_client, scenario):
    async with make_client() as (client, _):
        for step in scenario["steps"]:
            if step["op"] == "write":
                response = await client.post("/api/v1/memories", json=step["body"], headers=HEADERS[step["as"]])
                assert response.status_code == step["expect_status"], response.text
                if "expect_outcome" in step:
                    assert response.json()["outcome"] == step["expect_outcome"]
                if "expect_resolution" in step:
                    assert response.json()["contradiction"]["resolution"] == step["expect_resolution"]
            else:
                response = await client.post("/api/v1/recall", json=step["body"], headers=HEADERS[step["as"]])
                assert response.status_code == 200
                texts = [hit["content"] for hit in response.json()["hits"]]
                assert len(texts) == step["expect_hits"], texts
                if texts and "expect_top_contains" in step:
                    assert step["expect_top_contains"] in texts[0]
