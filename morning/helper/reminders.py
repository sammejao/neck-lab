"""When to remind: pure logic, no windows, so it can be tested.

State for one day:
  checked_in / checked_out  reported by the app (or set from the tray menu)
  morning_until / evening_until  snooze times (unix seconds); "skip" means not today
  arrived  first keyboard or mouse activity after morning_from
"""
import datetime as dt

DEFAULTS = {
    "app_url": "https://sammejao.github.io/neck-lab/morning/",
    "morning_from": "06:30",      # earliest morning reminder; it waits until you're at the computer
    "checkout_at": "17:00",       # evening reminder
    "weekdays_only": True,
    "auto_update": True,
    "port": 47322,
}


def hm(s):
    h, m = s.split(":")
    return int(h), int(m)


def at(day, s):
    h, m = hm(s)
    return dt.datetime.combine(day, dt.time(h, m)).timestamp()


def fresh(day):
    return {"day": day.isoformat(), "checked_in": False, "checked_out": False,
            "morning_until": None, "evening_until": None, "arrived": None}


def due(state, cfg, now, active):
    """Which reminder to show now: "morning", "evening" or None.

    now is a datetime; active is True when someone used the keyboard or mouse in the last minute.
    """
    day = now.date()
    if cfg.get("weekdays_only", True) and now.weekday() >= 5:
        return None
    ts = now.timestamp()
    if not active:
        return None                     # only remind someone who is at the computer
    evening = at(day, cfg["checkout_at"])
    if not state["checked_out"] and ts >= evening and state["evening_until"] != "skip":
        if state["evening_until"] is None or ts >= state["evening_until"]:
            # Only if he worked today: checked in, or the computer was used during the day.
            if state["checked_in"] or state["arrived"]:
                return "evening"
    if not state["checked_in"] and ts >= at(day, cfg["morning_from"]) and ts < evening \
            and state["morning_until"] != "skip":
        if state["morning_until"] is None or ts >= state["morning_until"]:
            return "morning"
    return None


def apply_report(state, q, now):
    """Fold in what the app sent: in=1/0, out=1/0, later=<unix ms> or empty."""
    if q.get("day") and q["day"] != state["day"]:
        return state
    if "in" in q:
        state["checked_in"] = q["in"] == "1"
    if "out" in q:
        state["checked_out"] = q["out"] == "1"
    later = q.get("later")
    if later:
        try:
            t = int(later) / 1000.0
            if t > now.timestamp():
                state["morning_until"] = t      # the app moved the check-in: remind then
        except ValueError:
            pass
    return state
