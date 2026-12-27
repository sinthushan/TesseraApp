"""Milestone 4: who gets which ticket emails. Company defaults that each person can override,
unless the company locks an email on or off for everyone."""

from app.notifications.preferences import company_policy, effective
from app.tenant.models import User, UserStatus
from app.tenant.settings import put_setting

ON = {"enabled": True, "locked": False}


def _policies(org, **defaults):
    current = org.c.get("/api/admin/policies").json()
    body = {
        "status_policy_enforced": current["status_policy_enforced"],
        "statuses": [s["name"] for s in current["statuses"]],
        "require_comment_on_status_change": current["require_comment_on_status_change"],
        "notification_defaults": {**current["notification_defaults"], **defaults},
    }
    resp = org.c.put("/api/admin/policies", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_new_companies_have_every_email_on_and_unlocked(org):
    mine = org.as_("rita").get("/api/me/notifications").json()
    assert {e: (v["enabled"], v["locked"], v["source"]) for e, v in mine.items()} == {
        "status_changed": (True, False, "company"),
        "assignee_changed": (True, False, "company"),
        "comment_added": (True, False, "company"),
        "sla_warnings": (True, False, "company"),
    }
    assert org.c.get("/api/admin/policies").json()["notification_defaults"] == {
        "status_changed": ON, "assignee_changed": ON, "comment_added": ON, "sla_warnings": ON,
    }


def test_settings_saved_before_milestone_4_are_still_read(org):
    with org.c.db() as db:
        put_setting(db, "notification_defaults",
                    {"status_changed": True, "assignee_changed": False, "comment_added": True})
    with org.c.db() as db:
        policy = company_policy(db)
    assert policy["assignee_changed"] == {"enabled": False, "locked": False}
    assert policy["status_changed"] == ON
    mine = org.as_("rita").get("/api/me/notifications").json()
    assert mine["assignee_changed"]["enabled"] is False


def test_a_personal_choice_wins_and_can_be_reset(org):
    rita = org.as_("rita")
    resp = rita.put("/api/me/notifications", json={"comment_added": False})
    assert resp.status_code == 200, resp.text
    assert resp.json()["comment_added"] == {
        "label": "New comments", "enabled": False, "locked": False,
        "company_default": True, "source": "you",
    }
    # Fay hasn't chosen, so she still follows the company.
    assert org.as_("fay").get("/api/me/notifications").json()["comment_added"]["enabled"] is True

    reset = rita.put("/api/me/notifications", json={"comment_added": None}).json()
    assert reset["comment_added"]["source"] == "company"
    assert reset["comment_added"]["enabled"] is True


def test_changing_a_default_moves_everyone_who_has_not_chosen(org):
    org.as_("rita").put("/api/me/notifications", json={"status_changed": True})
    _policies(org, status_changed={"enabled": False, "locked": False})
    assert org.as_("fay").get("/api/me/notifications").json()["status_changed"]["enabled"] is False
    rita = org.as_("rita").get("/api/me/notifications").json()["status_changed"]
    assert (rita["enabled"], rita["source"]) == (True, "you")


def test_a_locked_email_overrides_personal_choices_and_refuses_changes(org):
    rita = org.as_("rita")
    rita.put("/api/me/notifications", json={"status_changed": False})
    _policies(org, status_changed={"enabled": True, "locked": True})

    mine = rita.get("/api/me/notifications").json()["status_changed"]
    assert (mine["enabled"], mine["locked"], mine["source"]) == (True, True, "company")
    resp = rita.put("/api/me/notifications", json={"status_changed": False})
    assert resp.status_code == 400
    assert resp.json()["detail"] == "Your company has set status changes emails on."
    # Other emails can still be changed in the same company.
    assert rita.put("/api/me/notifications", json={"comment_added": False}).status_code == 200

    # Unlocking brings Rita's own earlier choice back.
    _policies(org, status_changed={"enabled": True, "locked": False})
    with org.c.db() as db:
        assert effective(db, org.ids["rita"])["status_changed"]["enabled"] is False


def test_deactivated_users_cannot_use_the_settings(org):
    nina = org.as_("nina")
    assert nina.get("/api/me/notifications").status_code == 200
    with org.c.db() as db:
        db.get(User, org.ids["nina"]).status = UserStatus.DEACTIVATED
    assert nina.get("/api/me/notifications").status_code in (401, 403)
