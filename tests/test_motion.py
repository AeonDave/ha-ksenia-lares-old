"""Estimates cannot silently become feedback."""

from conftest import load_module

Travel = load_module("motion").Travel
output_kind = load_module("outputs").output_kind


def test_no_calibration_no_fake_completion():
    t = Travel(position=0)
    t.start(True, 0)
    assert t.tick(600) is None
    assert t.direction == 0


def test_midway_stop_reverse_and_full_travel():
    t = Travel(20, 10, 0)
    t.start(True, 100)
    assert t.tick(105) == 25
    t.stop(110)
    assert t.tick(115) == 50
    t.start(False, 115)
    assert t.tick(119.99) == 1
    assert t.tick(120) == 0 and not t.direction


def test_unknown_only_recovered_after_complete_timed_run():
    t = Travel(20, 15)
    t.start(False, 0)
    assert t.tick(14) is None
    t.stop(14)
    assert t.position is None
    t.start(True, 15)
    assert t.tick(35) == 100
    t.invalidate()
    assert t.tick(45) is None


def test_no_relay_in_lights_including_orphan():
    for name in (
        "Not Used",
        "Tapp SU CAMERA",
        "TAPP GIU SOLO",
        "RISC.SALA",
        "RONZATORE BAGNO",
    ):
        assert output_kind(name) != "light"
    assert output_kind("LUCE SCALA") == "light"


def test_display_never_reports_a_limit_in_advance():
    t = Travel(20, 20, 0)
    t.start(True, 0)
    assert t.percent(19.99) == 99
    t.stop(19.99)
    assert t.percent(21) == 99
    t.start(False, 30)
    assert t.percent(49.98) == 1
    assert t.percent(51) == 0
