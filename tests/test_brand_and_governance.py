from datetime import datetime, timedelta, timezone

import pytest

from celsium_agent.db.models import ContentItem, Feedback
from celsium_agent.governance import approvals as appr
from celsium_agent.governance import protected
from celsium_agent.governance.brand_rules import check_copy

GOOD = ("A Jonas Mini on the pool terrace of a Michelin Key hotel in Styria. Black Yakisugi outside, black alder inside. "
        "Built in our Šiauliai workshop and installed by our own team.")


def codes(result):
    return {i.code for i in result.issues}


def test_on_brand_copy_passes():
    r = check_copy(GOOD, "instagram", ["celsiumwellness", "outdoorsauna"])
    assert r.passed and r.score == 100


@pytest.mark.parametrize("text,code", [
    ("Huge discount on all saunas", "cheap_promotional"),
    ("Buy now, limited time", "cheap_promotional"),
    ("Our sauna will detox your body", "unsupported_health_claim"),
    ("Red light that heals", "unsupported_health_claim"),
    ("We are ISO certified", "unsupported_certification_claim"),
    ("The new Celcium sauna", "brand_misspelling"),
    ("Wow! Amazing! Yes!", "exclamation_marks"),
])
def test_blocking_rules(text, code):
    r = check_copy(text, "instagram")
    assert code in codes(r) and not r.passed


def test_emoji_limit_is_per_platform():
    assert check_copy("Calm heat 🔥", "instagram").passed
    assert "emoji_count" in codes(check_copy("Calm heat 🔥", "linkedin"))


def test_warnings_do_not_block_but_lower_score():
    r = check_copy("The ultimate sauna. Unlock calm.", "instagram")
    assert r.passed
    assert {"unverifiable_superlative", "generic_ai_phrasing"} <= codes(r)
    assert r.score < 100


def test_numeric_claims_checked_against_registry():
    assert "unverified_claim" not in codes(check_copy("From 6 weeks, order to installation. 44 mm logs.", "linkedin"))
    assert "unverified_claim" in codes(check_copy("Heats up in 15 minutes.", "linkedin"))


def test_length_and_hashtag_limits():
    assert "platform_length" in codes(check_copy("x" * 501, "pinterest"))
    assert "hashtag_count" in codes(check_copy("Sauna", "linkedin", ["a", "b", "c", "d", "e"]))


def _item(session, caption=GOOD):
    item = ContentItem(platform="instagram", format="single_image", pillar="client_projects", topic="t", caption=caption)
    session.add(item)
    session.flush()
    return item


def test_publish_requires_matching_approval(session):
    item = _item(session)
    payload = appr.content_payload(item)
    with pytest.raises(appr.ApprovalRequired):
        appr.require_approval(session, "publish_post", "content_item", item.id, payload)
    a = appr.request_approval(session, "publish_post", "content_item", item.id, "t", payload, "publishing_manager")
    with pytest.raises(appr.ApprovalRequired):  # still pending
        appr.require_approval(session, "publish_post", "content_item", item.id, payload)
    appr.decide(session, a.id, True, "reviewer")
    assert appr.require_approval(session, "publish_post", "content_item", item.id, payload)
    item.caption += " Edited after approval."
    with pytest.raises(appr.ApprovalRequired):
        appr.require_approval(session, "publish_post", "content_item", item.id, appr.content_payload(item))


def test_paid_ads_are_never_automated(session):
    with pytest.raises(appr.ForbiddenAction):
        appr.require_approval(session, "paid_ad", "campaign", 1, {})


def test_decide_requires_name_and_rejects_double_decision(session):
    item = _item(session)
    a = appr.request_approval(session, "publish_post", "content_item", item.id, "t", appr.content_payload(item), "pm")
    with pytest.raises(ValueError):
        appr.decide(session, a.id, True, "")
    appr.decide(session, a.id, False, "reviewer", reason_codes=["weak_hook"])
    with pytest.raises(ValueError):
        appr.decide(session, a.id, True, "reviewer")
    fb = session.query(Feedback).one()
    assert fb.kind == "rejected" and fb.reason_codes == ["weak_hook"] and item.status == "rejected"


def test_approve_with_edit_records_learning_and_binds_new_text(session):
    item = _item(session)
    a = appr.request_approval(session, "publish_post", "content_item", item.id, "t", appr.content_payload(item), "pm")
    edited = GOOD.replace("Built in our", "Made in our")
    appr.decide(session, a.id, True, "reviewer", edited_caption=edited, reason_codes=["language_quality"])
    fb = session.query(Feedback).one()
    assert fb.kind == "edited" and fb.edited_text == edited
    assert appr.require_approval(session, "publish_post", "content_item", item.id, appr.content_payload(item))


def test_expired_approval_cannot_be_decided(session):
    item = _item(session)
    a = appr.request_approval(session, "publish_post", "content_item", item.id, "t", appr.content_payload(item), "pm")
    a.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    with pytest.raises(ValueError, match="expired"):
        appr.decide(session, a.id, True, "reviewer")


def test_unknown_approval_kind_rejected(session):
    with pytest.raises(ValueError):
        appr.request_approval(session, "delete_everything", "x", 1, "t", {}, "pm")


def test_protected_config_baseline(session):
    assert protected.check(session)  # no baseline yet -> warning
    protected.record_baseline(session, "owner")
    assert protected.check(session) == []
