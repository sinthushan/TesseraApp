"""Milestone 5: the business-hours calendar and the SLA clock (pure functions, no database).

Dates are in 2027 in America/Toronto. Mon 4 January is the scenario's Monday; clocks spring
forward on Sun 14 March and fall back on Sun 7 November."""

from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.sla.calendar import BusinessCalendar
from app.sla.clock import measure, pauses

TZ = ZoneInfo("America/Toronto")
H = 3600
WEEKDAYS_9_TO_5 = {d: [["09:00", "17:00"]] for d in ("mon", "tue", "wed", "thu", "fri")}
CAL = BusinessCalendar("America/Toronto", WEEKDAYS_9_TO_5)


def at(month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, month, day, hour, minute, tzinfo=TZ)


# Monday 4 January to Friday 8 January 2027.
MON, TUE, WED, THU, FRI = 4, 5, 6, 7, 8


# ---------- calendar ----------


@pytest.mark.parametrize(("start", "end", "hours"), [
    (at(1, MON, 10), at(1, MON, 12, 30), 2.5),  # within a day
    (at(1, MON, 16), at(1, TUE, 10), 2),  # overnight
    (at(1, FRI, 16), at(1, 11, 10), 2),  # over the weekend (Mon 11 Jan)
    (at(1, MON, 7), at(1, MON, 8), 0),  # before hours
    (at(1, MON, 7), at(1, MON, 18), 8),  # starts and ends outside hours
    (at(1, 9, 10), at(1, 10, 15), 0),  # Saturday to Sunday
    (at(1, MON, 12), at(1, MON, 11), 0),  # end before start
    (at(1, MON, 9), at(1, FRI, 17), 40),  # a whole week
])
def test_business_time_between_two_moments(start, end, hours):
    assert CAL.business_seconds(start, end) == hours * H


def test_holidays_are_whole_days_off():
    holiday = [{"date": "2027-01-04", "name": "X"}]
    cal = BusinessCalendar("America/Toronto", WEEKDAYS_9_TO_5, holiday)
    assert cal.business_seconds(at(1, 1, 16), at(1, TUE, 10)) == 2 * H  # Fri 1 Jan to Tue
    assert cal.add_business_seconds(at(1, 1, 16, 30), H) == at(1, TUE, 9, 30)


def test_split_hours_skip_the_lunch_break():
    cal = BusinessCalendar("America/Toronto", {"mon": [["09:00", "12:00"], ["13:00", "17:00"]]})
    assert cal.business_seconds(at(1, MON, 11), at(1, MON, 14)) == 2 * H
    assert cal.add_business_seconds(at(1, MON, 11, 30), H) == at(1, MON, 13, 30)


def test_daylight_saving_changes_count_real_time():
    night = {"sun": [["01:00", "04:00"]]}
    cal = BusinessCalendar("America/Toronto", night)
    # Spring forward: 02:00-03:00 doesn't exist, so the window is 2 real hours.
    assert cal.business_seconds(at(3, 14, 0), at(3, 14, 5)) == 2 * H
    # Fall back: 01:00-02:00 happens twice, so the window is 4 real hours.
    assert cal.business_seconds(at(11, 7, 0), at(11, 7, 5)) == 4 * H
    # Ordinary hours on either side of a change aren't affected.
    assert CAL.business_seconds(at(3, 12, 16), at(3, 15, 10)) == 2 * H
    assert CAL.business_seconds(at(11, 5, 16), at(11, 8, 10)) == 2 * H


@pytest.mark.parametrize(("start", "hours", "expected"), [
    (at(1, MON, 16), 2, at(1, TUE, 10)),
    (at(1, FRI, 16, 30), 1, at(1, 11, 9, 30)),
    (at(1, 9, 12), 1, at(1, 11, 10)),  # from a Saturday
    (at(1, MON, 7), 8, at(1, MON, 17)),  # before hours
    (at(1, MON, 10), 0, at(1, MON, 10)),
])
def test_when_working_time_runs_out(start, hours, expected):
    assert CAL.add_business_seconds(start, hours * H) == expected


@pytest.mark.parametrize("start", [at(1, MON, 8), at(1, WED, 16, 45), at(1, 9, 3), at(3, 12, 15),
                                   at(11, 5, 16, 59)])
@pytest.mark.parametrize("seconds", [1, 1800, 8 * H, 16 * H, 61 * H])
def test_adding_then_measuring_round_trips(start, seconds):
    due = CAL.add_business_seconds(start, seconds)
    assert CAL.business_seconds(start, due) == seconds


def test_a_calendar_with_no_working_hours_never_accrues_time():
    cal = BusinessCalendar("America/Toronto", {})
    assert cal.business_seconds(at(1, MON, 9), at(1, FRI, 17)) == 0
    assert cal.add_business_seconds(at(1, MON, 9), H) is None


def test_settings_shape_is_accepted():
    cal = BusinessCalendar.from_setting({"timezone": "America/Toronto", "weekly": WEEKDAYS_9_TO_5,
                                         "holidays": [{"date": "2027-01-04", "name": "X"}]})
    assert date(2027, 1, 4) in cal.holidays


# ---------- clock ----------


def ticket(**kw):
    fields = {"sla_business_hours": 16, "sla_clock_start": "first_assigned",
              "created_at": at(1, MON, 9), "first_assigned_at": at(1, MON, 10),
              "completed_at": None, "sla_met": None, "sla_elapsed_seconds": None}
    return SimpleNamespace(**{**fields, **kw})


def assigned(when: datetime, to_requester: bool = False):
    return SimpleNamespace(created_at=when, data={"to_requester": to_requester})


# Max takes it Mon 10:00, asks Rita for more information Mon 14:00, she sends it back Tue 11:00.
HISTORY = [assigned(at(1, MON, 10)), assigned(at(1, MON, 14), True), assigned(at(1, TUE, 11))]


def test_pauses_are_the_time_with_the_requester():
    assert pauses(HISTORY) == [(at(1, MON, 14), at(1, TUE, 11))]
    assert pauses(HISTORY[:2]) == [(at(1, MON, 14), None)]
    assert pauses([]) == []


def test_on_track_with_time_left_and_a_due_time():
    sla = measure(ticket(), HISTORY, CAL, at(1, TUE, 15))
    # Mon 10-14 (4 h) + Tue 11-15 (4 h); the pause in between doesn't count.
    assert (sla.state, sla.elapsed_seconds, sla.remaining_seconds) == ("on_track", 8 * H, 8 * H)
    assert sla.due_at == at(1, WED, 15)
    assert sla.started_at == at(1, MON, 10)


def test_paused_while_with_the_requester():
    sla = measure(ticket(), HISTORY[:2], CAL, at(1, TUE, 10))
    assert (sla.state, sla.paused, sla.elapsed_seconds, sla.due_at) == ("paused", True, 4 * H, None)


def test_at_risk_in_the_last_quarter():
    just_before = measure(ticket(), HISTORY, CAL, at(1, WED, 10, 59))
    assert just_before.state == "on_track"
    sla = measure(ticket(), HISTORY, CAL, at(1, WED, 11))  # 12 h used, 4 h (25%) left
    assert (sla.state, sla.remaining_seconds) == ("at_risk", 4 * H)
    assert sla.due_at == at(1, WED, 15)


def test_breached_and_still_breached_while_paused():
    sla = measure(ticket(), HISTORY, CAL, at(1, THU, 10))
    assert (sla.state, sla.remaining_seconds, sla.due_at) == ("breached", -3 * H, None)
    asked_again = [*HISTORY, assigned(at(1, THU, 10), True)]
    sla = measure(ticket(), asked_again, CAL, at(1, THU, 12))
    assert (sla.state, sla.paused, sla.remaining_seconds) == ("breached", True, -3 * H)


def test_the_clock_waits_for_the_first_owning_team_assignment():
    sla = measure(ticket(first_assigned_at=None), [], CAL, at(1, FRI, 9))
    assert (sla.state, sla.elapsed_seconds, sla.remaining_seconds) == ("not_started", 0, 16 * H)


def test_the_clock_can_start_when_requested():
    sla = measure(ticket(sla_business_hours=8, sla_clock_start="requested", first_assigned_at=None),
                  [], CAL, at(1, MON, 13))
    assert (sla.state, sla.elapsed_seconds, sla.due_at) == ("on_track", 4 * H, at(1, MON, 17))


def test_no_sla():
    assert measure(ticket(sla_business_hours=None), HISTORY, CAL, at(1, FRI, 9)).state == "none"


def test_completed_tickets_are_met_or_missed_and_frozen_results_never_change():
    done = ticket(completed_at=at(1, WED, 10))
    sla = measure(done, HISTORY, CAL, at(1, 20, 9))
    assert (sla.state, sla.elapsed_seconds) == ("met", 11 * H)
    late = ticket(completed_at=at(1, THU, 12))
    assert measure(late, HISTORY, CAL, at(1, 20, 9)).state == "missed"

    frozen = ticket(completed_at=at(1, WED, 10), sla_met=True, sla_elapsed_seconds=11 * H)
    every_day_off = BusinessCalendar("America/Toronto", {})
    sla = measure(frozen, HISTORY, every_day_off, at(1, 20, 9) + timedelta(days=400))
    assert (sla.state, sla.elapsed_seconds, sla.remaining_seconds) == ("met", 11 * H, 5 * H)


def test_working_days_between_count_working_dates_only():
    assert CAL.working_days_between(at(1, MON, 15), at(1, WED, 9)) == 2
    assert CAL.working_days_between(at(1, MON, 9), at(1, MON, 16)) == 0
    assert CAL.working_days_between(at(1, FRI, 9), at(1, 11, 9)) == 1  # the weekend doesn't count
    holiday = BusinessCalendar("America/Toronto", WEEKDAYS_9_TO_5, ["2027-01-05"])
    assert holiday.working_days_between(at(1, MON, 9), at(1, WED, 9)) == 1
