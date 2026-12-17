import datetime as dt, unittest
from reminders import DEFAULTS, fresh, due, apply_report

D = dt.date(2026, 12, 17)  # a Thursday
T = lambda h, m=0: dt.datetime.combine(D, dt.time(h, m))


class T1(unittest.TestCase):
    def test_morning_waits_for_activity_and_time(self):
        s = fresh(D)
        self.assertIsNone(due(s, DEFAULTS, T(6), True))
        self.assertIsNone(due(s, DEFAULTS, T(8), False))
        self.assertEqual(due(s, DEFAULTS, T(8), True), "morning")

    def test_checked_in_stops_morning(self):
        s = fresh(D); s["checked_in"] = True
        self.assertIsNone(due(s, DEFAULTS, T(9), True))

    def test_postponed_from_app(self):
        s = apply_report(fresh(D), {"day": D.isoformat(), "in": "0", "later": str(int(T(10).timestamp() * 1000))}, T(8))
        self.assertIsNone(due(s, DEFAULTS, T(9, 59), True))
        self.assertEqual(due(s, DEFAULTS, T(10), True), "morning")

    def test_skip(self):
        s = fresh(D); s["morning_until"] = "skip"
        self.assertIsNone(due(s, DEFAULTS, T(9), True))

    def test_evening(self):
        s = fresh(D)
        self.assertIsNone(due(s, DEFAULTS, T(17), True))   # never at the computer today
        s["arrived"] = T(8).timestamp()
        self.assertEqual(due(s, DEFAULTS, T(17), True), "evening")
        s["checked_out"] = True
        self.assertIsNone(due(s, DEFAULTS, T(17, 30), True))

    def test_weekend(self):
        s = fresh(D)
        self.assertIsNone(due(s, DEFAULTS, dt.datetime(2026, 12, 19, 9), True))

    def test_other_day_report_ignored(self):
        s = apply_report(fresh(D), {"day": "2026-12-16", "in": "1"}, T(8))
        self.assertFalse(s["checked_in"])


if __name__ == "__main__":
    unittest.main()
