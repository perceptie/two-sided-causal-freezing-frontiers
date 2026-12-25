"""Validate the public decision-time inputs shared by the next-dimension policies."""
import math

_PUBLIC = {
    "tasks", "role_groups", "nrobots", "station_coords", "robot_speed", "travel_enabled",
    "fault_announcements", "active_degradation", "decision_time", "wc_epoch",
    "prior_start_upper", "initial_robot_stations", "fault_free_until", "d_max_mult",
    "duration_mode",
}
_TASK = {"id", "preds", "team", "priority", "station", "required_roles", "d_min", "duration", "d_max"}
_SNAPSHOT = {"robot", "sampled_at", "complete_history", "history_complete", "active", "completed"}


def _fields(row, allowed):
    if set(row) - allowed:
        raise ValueError("unexpected field in public evidence")


def validate_evidence(public, observations, now):
    """Accept public_instance fields, declared certificates, and robot-local histories."""
    _fields(public, _PUBLIC)
    if not math.isfinite(now) or now < 0:
        raise ValueError("invalid evidence cutoff")
    tasks = public["tasks"]
    for task in tasks:
        _fields(task, _TASK)
    for notice in public.get("fault_announcements", ()):
        _fields(notice, {"trigger_task", "time", "factor", "robots"})
        if not 0 <= notice["time"] <= now:
            raise ValueError("future or invalid fault announcement")
    for task_id, stamp in public.get("prior_start_upper", {}).items():
        if not 0 <= int(task_id) < len(tasks) or not 0 <= stamp <= now:
            raise ValueError("invalid historical start certificate")
    if not 0 <= public.get("wc_epoch", 0) <= now:
        raise ValueError("invalid work-conserving epoch")
    for snapshot in observations:
        _fields(snapshot, _SNAPSHOT)
        tau = snapshot["sampled_at"]
        robot = snapshot["robot"]
        if not 0 <= tau <= now or not 0 <= robot < public["nrobots"]:
            raise ValueError("future observation or invalid observer")
        local = set()
        for kind in ("active", "completed"):
            for row in snapshot[kind]:
                _fields(row, {"task", "start", "elapsed" if kind == "active" else "end"})
                i = row["task"]
                if not 0 <= i < len(tasks) or robot not in tasks[i]["team"] or i in local:
                    raise ValueError("invalid task in local observation")
                local.add(i)
                end = row["end"] if kind == "completed" else tau
                start = row.get("start")
                if not 0 <= end <= tau or (start is not None and not 0 <= start <= end):
                    raise ValueError("invalid observation timestamp")
                if "elapsed" in row and (not 0 <= row["elapsed"] <= tau or
                        (start is not None and not math.isclose(tau-start, row["elapsed"], abs_tol=1e-9))):
                    raise ValueError("inconsistent observed elapsed time")

