from custom_components.fermentation_timelapse.video import _capture_clock, _format_temperature


def test_capture_clock_uses_24_hour_local_capture_time_without_date():
    assert _capture_clock("2026-12-03T23:45:36.123456+01:00") == "23:45"
    assert _capture_clock("2026-12-03T00:05:00Z") == "00:05"


def test_capture_clock_handles_missing_or_invalid_timestamp():
    assert _capture_clock(None) == ""
    assert _capture_clock("not-a-timestamp") == ""


def test_video_temperature_text_uses_one_decimal():
    assert _format_temperature("26.666666666") == "26.7"
    assert _format_temperature("25") == "25.0"
