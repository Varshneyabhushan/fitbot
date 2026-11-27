"""Made-up WHOOP API v2 records, shaped like the real ones, and a fake WHOOP API."""

from __future__ import annotations

import copy
import datetime as dt
from typing import Any

from fitbot.integrations.whoop.api import NotFound

H = 3_600_000


def sleep(sid: str = "s-1", start: str = "2026-11-25T17:30:00.000Z",
          end: str = "2026-11-26T01:30:00.000Z", nap: bool = False, cycle_id: int = 101,
          updated: str = "2026-11-26T02:00:00.000Z", scored: bool = True) -> dict[str, Any]:
    record = {"id": sid, "cycle_id": cycle_id, "v1_id": None, "user_id": 7,
              "created_at": "2026-11-26T01:40:00.000Z", "updated_at": updated,
              "start": start, "end": end, "timezone_offset": "+05:30", "nap": nap,
              "score_state": "SCORED" if scored else "PENDING_SCORE", "score": None}
    if scored:
        record["score"] = {
            "stage_summary": {"total_in_bed_time_milli": 8 * H, "total_awake_time_milli": H // 2,
                              "total_no_data_time_milli": 0, "total_light_sleep_time_milli": 4 * H,
                              "total_slow_wave_sleep_time_milli": 2 * H,
                              "total_rem_sleep_time_milli": 3 * H // 2, "sleep_cycle_count": 4,
                              "disturbance_count": 9},
            "sleep_needed": {"baseline_milli": 8 * H, "need_from_sleep_debt_milli": 0,
                             "need_from_recent_strain_milli": 0, "need_from_recent_nap_milli": 0},
            "respiratory_rate": 15.2, "sleep_performance_percentage": 90.0,
            "sleep_consistency_percentage": 80.0, "sleep_efficiency_percentage": 93.75}
    return record


def recovery(sleep_id: str = "s-1", cycle_id: int = 101, hrv: float = 61.5,
             updated: str = "2026-11-26T02:00:00.000Z") -> dict[str, Any]:
    return {"cycle_id": cycle_id, "sleep_id": sleep_id, "user_id": 7,
            "created_at": "2026-11-26T01:45:00.000Z", "updated_at": updated,
            "score_state": "SCORED",
            "score": {"user_calibrating": False, "recovery_score": 70.0,
                      "resting_heart_rate": 52.0, "hrv_rmssd_milli": hrv,
                      "spo2_percentage": 96.5, "skin_temp_celsius": 33.1}}


def cycle(cid: int = 101, start: str = "2026-11-25T17:30:00.000Z",
          end: str | None = "2026-11-26T17:40:00.000Z", kj: float = 8869.0,
          steps: int = 9000) -> dict[str, Any]:
    return {"id": cid, "user_id": 7, "created_at": start, "updated_at": end or start,
            "start": start, "end": end, "timezone_offset": "+05:30", "score_state": "SCORED",
            "score": {"strain": 11.2, "kilojoule": kj, "average_heart_rate": 70,
                      "max_heart_rate": 160}, "step_count": steps}


def workout(wid: str = "w-1", start: str = "2026-11-26T12:30:00.000Z",
            end: str = "2026-11-26T13:30:00.000Z", sport: str = "weightlifting_msk",
            distance: float | None = None) -> dict[str, Any]:
    return {"id": wid, "v1_id": None, "user_id": 7, "created_at": end, "updated_at": end,
            "start": start, "end": end, "timezone_offset": "+05:30", "sport_name": sport,
            "score_state": "SCORED", "sport_id": 123,
            "score": {"strain": 8.5, "average_heart_rate": 110, "max_heart_rate": 150,
                      "kilojoule": 1500.0, "percent_recorded": 100.0, "distance_meter": distance,
                      "altitude_gain_meter": None, "altitude_change_meter": None,
                      "zone_durations": {f"zone_{z}_milli": 0 for z in
                                         ("zero", "one", "two", "three", "four", "five")}}}


class FakeApi:
    """WHOOP's API over a dict of records, counting requests."""

    def __init__(self) -> None:
        self.sleeps: dict[str, dict] = {}
        self.workouts: dict[str, dict] = {}
        self.cycles: dict[str, dict] = {}
        self.recoveries: dict[str, dict] = {}  # by cycle id
        self.body_record = {"height_meter": 1.78, "weight_kilogram": 77.5, "max_heart_rate": 190}
        self.requests: list[str] = []

    def add(self, *records: dict[str, Any]) -> None:
        for r in copy.deepcopy(list(records)):
            if "sleep_id" in r:
                self.recoveries[str(r["cycle_id"])] = r
            elif "sport_name" in r:
                self.workouts[r["id"]] = r
            elif "nap" in r:
                self.sleeps[r["id"]] = r
            else:
                self.cycles[str(r["id"])] = r

    def get(self, path: str, params: dict | None = None) -> dict[str, Any]:
        self.requests.append(path)
        parts = path.strip("/").split("/")
        table = {"/v2/activity/sleep": self.sleeps, "/v2/activity/workout": self.workouts,
                 "/v2/cycle": self.cycles}
        if path == "/v2/user/measurement/body":
            return dict(self.body_record)
        if len(parts) == 4 and parts[1] == "activity":
            found = table[f"/v2/activity/{parts[2]}"].get(parts[3])
        elif len(parts) == 3 and parts[1] == "cycle":
            found = self.cycles.get(parts[2])
        elif len(parts) == 4 and parts[3] == "recovery":
            found = self.recoveries.get(parts[2])
        else:
            raise AssertionError(path)
        if found is None:
            raise NotFound(path)
        return copy.deepcopy(found)

    def collection(self, path: str, start: dt.datetime | None) -> list[dict[str, Any]]:
        self.requests.append(path)
        if path == "/v2/recovery":
            items = [(self.sleeps.get(r["sleep_id"], {}).get("start", "9"), r)
                     for r in self.recoveries.values()]
        else:
            source = {"/v2/activity/sleep": self.sleeps, "/v2/activity/workout": self.workouts,
                      "/v2/cycle": self.cycles}[path]
            items = [(r["start"], r) for r in source.values()]
        out = [r for s, r in items if start is None
               or dt.datetime.fromisoformat(s.replace("Z", "+00:00")) >= start]
        return copy.deepcopy(out)
