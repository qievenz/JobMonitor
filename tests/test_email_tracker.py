from __future__ import annotations

from email.message import EmailMessage
from pathlib import Path
from unittest.mock import MagicMock, patch

from workana_monitor.config import EmailConfig
from workana_monitor.email_tracker import (
    EmailRecord,
    EmailTracker,
    can_transition,
    classify_email_intent,
    match_application,
)
from workana_monitor.storage import JobStorage


def test_classify_email_intent_rules() -> None:
    # Auto-receipts must NOT trigger contacted or interview
    assert (
        classify_email_intent(
            "Thank you for applying to Acme",
            "We received your application. If selected for an interview we will reach out.",
        )
        is None
    )
    assert (
        classify_email_intent(
            "Recibimos tu postulación",
            "Gracias por postularte a la vacante .NET Backend.",
        )
        is None
    )

    # Strong interview invites
    assert (
        classify_email_intent(
            "Next steps with FinCorp",
            "Please pick a slot here: https://calendly.com/fincorp/tech-screen",
        )
        == "interview"
    )
    assert (
        classify_email_intent(
            "Coordinar entrevista técnica",
            "Hola, nos gustaría agendar una entrevista esta semana.",
        )
        == "interview"
    )

    # Rejections (even if combined with "thank you for applying")
    assert (
        classify_email_intent(
            "Update on your application",
            "Thank you for applying. Unfortunately we are not moving forward with your candidacy.",
        )
        == "rejected"
    )
    assert (
        classify_email_intent(
            "Proceso .NET Backend",
            "Lamentamos informarte que en esta oportunidad no avanzaremos con tu perfil.",
        )
        == "rejected"
    )

    # Direct recruiter replies
    assert (
        classify_email_intent(
            "Re: Senior .NET Backend",
            "Hola Ignacio, nos gustaría conversar sobre tu experiencia.",
        )
        == "contacted"
    )


def test_match_application_and_ambiguity() -> None:
    apps = [
        {
            "id": 1,
            "title": "Senior .NET Kafka Engineer",
            "company": "FinCorp",
            "source": "getonboard",
            "status": "applied",
        },
        {
            "id": 2,
            "title": "Backend C# Payments",
            "company": "PayLatam",
            "source": "linkedin",
            "status": "applied",
        },
    ]

    rec_company = EmailRecord(
        message_id="<m1@fincorp.io>",
        sender="Recruiter <hr@fincorp.io>",
        sender_email="hr@fincorp.io",
        subject="Interview invitation",
        body="Hi, we would love to talk about the FinCorp role.",
    )
    assert match_application(rec_company, apps)["id"] == 1

    rec_ats_title = EmailRecord(
        message_id="<m2@greenhouse.io>",
        sender="Hiring <no-reply@us.greenhouse.io>",
        sender_email="no-reply@us.greenhouse.io",
        subject="Next steps for Payments role",
        body="Thanks for applying for Backend C# Payments.",
    )
    assert match_application(rec_ats_title, apps)["id"] == 2

    rec_unrelated = EmailRecord(
        message_id="<m3@newsletter.com>",
        sender="News <news@newsletter.com>",
        sender_email="news@newsletter.com",
        subject="Weekly Python digest",
        body="Check out this week's articles.",
    )
    assert match_application(rec_unrelated, apps) is None

    # Tie between two apps with same company must return None
    tie_apps = [
        {"id": 10, "title": "Role A", "company": "Acme", "source": "linkedin", "status": "applied"},
        {"id": 11, "title": "Role B", "company": "Acme", "source": "linkedin", "status": "applied"},
    ]
    rec_tie = EmailRecord(
        message_id="<m4@acme.com>",
        sender="HR <hr@acme.com>",
        sender_email="hr@acme.com",
        subject="Update from Acme",
        body="Unfortunately we cannot proceed.",
    )
    assert match_application(rec_tie, tie_apps) is None


def test_can_transition_prevents_downgrades() -> None:
    assert can_transition("applied", "contacted") is True
    assert can_transition("applied", "interview") is True
    assert can_transition("applied", "rejected") is True
    assert can_transition("contacted", "interview") is True
    assert can_transition("contacted", "rejected") is True
    assert can_transition("contacted", "contacted") is False
    assert can_transition("interview", "contacted") is False
    assert can_transition("interview", "rejected") is True


def test_email_tracker_check_once_updates_status_without_touching_notes() -> None:
    msg = EmailMessage()
    msg["Message-ID"] = "<abc-123@fincorp.com>"
    msg["From"] = "Talent Team <talent@fincorp.com>"
    msg["Subject"] = "Invitación a entrevista - FinCorp"
    msg.set_content("Hola! Te compartimos link para agendar: https://calendly.com/fincorp/30min")
    raw_bytes = msg.as_bytes()

    fake_imap = MagicMock()
    fake_imap.search.return_value = ("OK", [b"1"])
    fake_imap.fetch.return_value = ("OK", [(b"1 (RFC822)", raw_bytes)])

    notifier = MagicMock()
    notifier.send_html.return_value = True

    email_cfg = EmailConfig(
        enabled=True,
        host="imap.gmail.com",
        port=993,
        user="me@gmail.com",
        password="app-password",
        mailbox="INBOX",
        lookback_days=7,
        notify_telegram=True,
    )

    with JobStorage(Path(":memory:")) as storage:
        app = storage.upsert_application(
            title="Senior .NET Backend",
            company="FinCorp",
            source="getonboard",
            url="https://www.getonbrd.com/jobs/fincorp-net",
            status="applied",
            applied_at="2026-12-20",
            notes="Mis notas privadas",
        )

        tracker = EmailTracker(config=email_cfg, storage=storage, notifier=notifier)
        with patch("workana_monitor.email_tracker.imaplib.IMAP4_SSL", return_value=fake_imap):
            stats1 = tracker.check_once()
            stats2 = tracker.check_once()

        fake_imap.select.assert_called_with("INBOX", readonly=True)
        assert stats1.checked == 1
        assert stats1.matched == 1
        assert stats1.updated == 1
        assert stats2.checked == 0
        assert stats2.updated == 0

        updated = storage.get_application(app["id"])
        assert updated is not None
        assert updated["status"] == "interview"
        assert updated["interview_at"] != ""
        assert updated["notes"] == "Mis notas privadas"

        notifier.send_html.assert_called_once()
        sent_html = notifier.send_html.call_args[0][0]
        assert "Entrevista" in sent_html
        assert "FinCorp" in sent_html
