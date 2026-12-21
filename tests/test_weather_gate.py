import unittest
from datetime import datetime, timedelta, timezone
from weather_gate import should_collect, EXTRA


class WeatherGateTests(unittest.TestCase):
    def test_schedule(self):
        now = datetime.now(timezone.utc)
        for age in [0, 29, 30, 74, 75, 120]:
            data = {"generated_utc": (now - timedelta(minutes=age)).isoformat()}
            for event, cron, expected in [
                ("schedule", EXTRA, age >= 75),
                ("schedule", "23 * * * *", age >= 30),
                ("schedule", "50 2 * * *", True),
                ("schedule", "45 3 * * *", True),
                ("push", None, True),
                ("workflow_dispatch", None, True),
            ]:
                self.assertEqual(should_collect(event, cron, now, data), expected)

    def test_invalid_timestamp(self):
        for data in [{}, {"generated_utc": "invalid"}, {"generated_utc": None}]:
            self.assertTrue(should_collect("schedule", EXTRA, datetime.now(timezone.utc), data))
