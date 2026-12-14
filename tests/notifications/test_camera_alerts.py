"""Tests for the camera condition alert rules evaluation."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from camera_alerts import (
    CamState,
    battery_offending,
    camera_alert_texts,
    headline,
    sd_offending,
    silent_offending,
    rejections_offending,
    split_incidents,
    next_notified_state,
    rule_label,
    value_label,
)


NOW = datetime(2026, 8, 7, 12, 0, 0)  # the math is tz-agnostic, the job passes aware UTC


class TestBatteryOffending:
    def test_below_threshold_fires(self):
        assert battery_offending(19, 20) is True

    def test_at_threshold_does_not_fire(self):
        # Strict comparison, "below 20" means 19 and lower
        assert battery_offending(20, 20) is False

    def test_none_never_fires(self):
        # Cameras without health reports have no battery value
        assert battery_offending(None, 20) is False


class TestSdOffending:
    def test_above_threshold_fires(self):
        assert sd_offending(90.5, 90) is True

    def test_at_threshold_does_not_fire(self):
        assert sd_offending(90.0, 90) is False

    def test_none_never_fires(self):
        assert sd_offending(None, 90) is False


class TestSilentOffending:
    def test_exactly_threshold_days_does_not_fire(self):
        last_seen = NOW - timedelta(days=10)
        assert silent_offending(last_seen, 10, NOW) is False

    def test_over_threshold_fires(self):
        last_seen = NOW - timedelta(days=10, minutes=1)
        assert silent_offending(last_seen, 10, NOW) is True

    def test_never_seen_camera_never_fires(self):
        # A freshly registered camera with no report and no image must not
        # alarm on day one
        assert silent_offending(None, 10, NOW) is False


UTC_NOW = NOW.replace(tzinfo=timezone.utc)  # is_rejecting refuses naive datetimes


def _rejected(count: int, last_rejected_hours_ago, last_live_image_hours_ago) -> CamState:
    def ago(hours):
        return None if hours is None else UTC_NOW - timedelta(hours=hours)
    return CamState(
        device_id="a", battery_percent=None, sd_utilization_percent=None, last_seen=None,
        rejections_last_day=count,
        last_rejected_at=ago(last_rejected_hours_ago),
        last_live_image_at=ago(last_live_image_hours_ago),
    )


class TestRejectionsOffending:
    def test_at_threshold_and_still_rejecting_fires(self):
        # "At least", a threshold of 1 must catch a single rejected file
        assert rejections_offending(_rejected(1, 2, None), 1) is True

    def test_live_image_older_than_the_rejection_still_fires(self):
        assert rejections_offending(_rejected(3, 1, 5), 1) is True

    def test_recovered_before_the_run_does_not_fire(self):
        # The morning after a battery round: one photo before the GPS fix,
        # good photos since. This used to email about the whole project.
        assert rejections_offending(_rejected(1, 20, 19), 1) is False

    def test_below_threshold_does_not_fire(self):
        assert rejections_offending(_rejected(2, 1, None), 3) is False

    def test_zero_never_fires(self):
        assert rejections_offending(_rejected(0, None, 5), 1) is False


class TestSplitIncidents:
    def test_fresh_incident(self):
        new, ongoing, recovered = split_incidents([1, 2], [])
        assert (new, ongoing, recovered) == ([1, 2], [], [])

    def test_ongoing_is_suppressed(self):
        new, ongoing, recovered = split_incidents([1, 2], [1, 2])
        assert (new, ongoing, recovered) == ([], [1, 2], [])

    def test_recovery_clears(self):
        new, ongoing, recovered = split_incidents([1], [1, 2])
        assert (new, ongoing, recovered) == ([], [1], [2])

    def test_reoffend_after_recovery_fires_again(self):
        # Camera 2 recovered earlier (removed from state), now offends again
        new, ongoing, recovered = split_incidents([1, 2], [1])
        assert (new, ongoing, recovered) == ([2], [1], [])

    def test_empty_inputs(self):
        assert split_incidents([], []) == ([], [], [])
        assert split_incidents([], [3]) == ([], [], [3])

    def test_none_previously_notified_is_tolerated(self):
        new, ongoing, recovered = split_incidents([1], None)
        assert (new, ongoing, recovered) == ([1], [], [])


class TestLabels:
    def test_rule_labels(self):
        # English, for the integrations. Reads as "<camera> <label>"
        assert rule_label("battery_low", 20) == "with battery below 20%"
        assert rule_label("sd_full", 90) == "with the SD card above 90% full"
        assert rule_label("camera_silent", 10) == "silent for more than 10 days"
        assert rule_label("camera_silent", 1) == "silent for more than 1 day"
        assert rule_label("rejections", 1) == "still rejecting, with 1 or more rejected file in the last day"
        assert rule_label("rejections", 5) == "still rejecting, with 5 or more rejected files in the last day"

    def test_value_labels(self):
        battery = CamState(device_id="a", battery_percent=14,
                           sd_utilization_percent=None, last_seen=None)
        assert value_label("en", "battery_low", battery) == "14%"
        sd = CamState(device_id="a", battery_percent=None,
                      sd_utilization_percent=95.6, last_seen=None)
        assert value_label("en", "sd_full", sd) == "96% full"
        silent = CamState(device_id="a", battery_percent=None,
                          sd_utilization_percent=None,
                          last_seen=datetime(2026, 5, 3, 8, 0))
        assert value_label("en", "camera_silent", silent) == "last seen Sun, May 3, 2026"
        rejected = CamState(device_id="a", battery_percent=None,
                            sd_utilization_percent=None, last_seen=None,
                            rejections_last_day=3)
        assert value_label("en", "rejections", rejected) == "3 rejected files"

    def test_headlines(self):
        assert headline("en", "battery_low", 20, 1) == "1 camera with battery below 20%"
        assert headline("en", "sd_full", 90, 3) == "3 cameras with the SD card above 90% full"
        assert headline("en", "camera_silent", 1, 3) == "3 cameras silent for more than 1 day"
        assert headline("en", "camera_silent", 10, 1) == "1 camera silent for more than 10 days"
        assert headline("en", "rejections", 5, 2) == (
            "2 cameras still rejecting files, 5 or more in the last day"
        )

    def test_unknown_rule_type_raises(self):
        with pytest.raises(ValueError):
            headline("en", "nonsense", 1, 1)


SEEN = datetime(2026, 5, 3, 8, 0)


class TestTexts:
    """The subject, the camera lines and the Telegram message of one alert."""

    def _texts(self, language, rule_type="battery_low", count=2):
        state = CamState(
            device_id="861_943", battery_percent=14, sd_utilization_percent=95.6,
            last_seen=SEEN, rejections_last_day=3,
        )
        nameless = CamState(
            device_id=None, battery_percent=9, sd_utilization_percent=91, last_seen=SEEN,
            rejections_last_day=1,
        )
        cameras = [(1, "North*gate", state), (2, None, nameless)][:count]
        rule = SimpleNamespace(rule_type=rule_type, threshold=20)
        return camera_alert_texts(language, "Namibia", rule, cameras)

    def test_english(self):
        texts = self._texts("en")
        assert texts.subject == "Namibia: 2 cameras with battery below 20%"
        assert texts.telegram_message == (
            "*Namibia*\n2 cameras with battery below 20%\n\n"
            "- North∗gate - 861ˍ943: 14%\n"
            "- No site - Camera 2: 9%"
        )
        assert texts.button == "View cameras"

    @pytest.mark.parametrize("count", [1, 2])
    @pytest.mark.parametrize("rule_type", ["battery_low", "sd_full", "camera_silent", "rejections"])
    def test_every_text_is_translated(self, rule_type, count, fake_language, words_outside):
        texts = self._texts(fake_language, rule_type, count)
        names = ("Namibia", "North*gate", "North∗gate", "861_943", "861ˍ943")
        assert words_outside(texts.subject, *names) == []
        assert words_outside(texts.telegram_message, *names) == []
        for camera in texts.cameras:
            assert words_outside(" ".join(camera.values()), *names) == []
        assert words_outside(texts.button) == []


class TestLastSeenSemantics:
    def test_newer_of_report_and_image_wins(self):
        """The state loader takes the newer of the last report arrival and
        the last live image ingestion, both server receive times. A camera
        whose last live image arrived recently counts as seen then, even if
        its reports stopped long ago."""
        report_arrival = NOW - timedelta(days=20)
        image_ingested = NOW - timedelta(days=2)
        last_seen = max(report_arrival, image_ingested)
        assert silent_offending(last_seen, 10, NOW) is False
        assert silent_offending(report_arrival, 10, NOW) is True


class TestNextNotifiedState:
    def test_delivered_marks_new_and_keeps_ongoing(self):
        assert next_notified_state([3], [1, 2], True) == [1, 2, 3]

    def test_not_delivered_leaves_new_unmarked(self):
        # A telegram-only rule without a linked chat queues nothing, the
        # new offenders must stay unmarked so the next run retries
        assert next_notified_state([3], [1, 2], False) == [1, 2]

    def test_recovered_cameras_are_gone_either_way(self):
        # Recovered ids are in neither input, so they drop out
        assert next_notified_state([], [1], True) == [1]
        assert next_notified_state([], [], False) == []
