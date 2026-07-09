"""Tests for RSS ingest scheduling logic."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.scheduler_service import run_scheduled_ingest_if_due


class TestSchedulerService(unittest.TestCase):
    @patch("services.scheduler_service.mark_ingest_schedule_ran")
    @patch("services.scheduler_service.get_ingest_schedule")
    @patch("services.scheduler_service.datetime")
    def test_runs_when_due(self, mock_datetime, mock_get_schedule, mock_mark_ran):
        mock_get_schedule.return_value = {
            "enabled": True,
            "time_utc": "08:00",
            "last_run_date": None,
        }

        now = mock_datetime.now.return_value
        now.strftime.side_effect = lambda fmt: {
            "%H:%M": "08:15",
            "%Y-%m-%d": "2026-07-08",
        }[fmt]

        sync_callable = unittest.mock.Mock()
        ran = run_scheduled_ingest_if_due(sync_callable)

        self.assertTrue(ran)
        sync_callable.assert_called_once_with(enrich=False)
        mock_mark_ran.assert_called_once_with("2026-07-08")

    @patch("services.scheduler_service.mark_ingest_schedule_ran")
    @patch("services.scheduler_service.get_ingest_schedule")
    @patch("services.scheduler_service.datetime")
    def test_skips_when_already_run(self, mock_datetime, mock_get_schedule, mock_mark_ran):
        mock_get_schedule.return_value = {
            "enabled": True,
            "time_utc": "08:00",
            "last_run_date": "2026-07-08",
        }

        now = mock_datetime.now.return_value
        now.strftime.side_effect = lambda fmt: {
            "%H:%M": "09:00",
            "%Y-%m-%d": "2026-07-08",
        }[fmt]

        sync_callable = unittest.mock.Mock()
        ran = run_scheduled_ingest_if_due(sync_callable)

        self.assertFalse(ran)
        sync_callable.assert_not_called()
        mock_mark_ran.assert_not_called()


if __name__ == "__main__":
    unittest.main()
