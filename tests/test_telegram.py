from __future__ import annotations

import json

import httpx

from workana_monitor.config import TelegramConfig
from workana_monitor.models import Job
from workana_monitor.telegram import (
    TelegramNotifier,
    format_job_message,
    truncate_text,
)


def test_format_job_message_escapes_html_and_truncates_description() -> None:
    long_desc = "Construir <script>alert(1)</script> & integración C#/.NET > 100 req/s. " * 10
    job = Job(
        slug="api-c-sharp",
        url="https://www.workana.com/job/api-c-sharp?a=1&b=2",
        title="Backend C# & .NET <Microservicios>",
        budget="USD 1.000 - 3.000",
        bids_count=3,
        bids_raw="Propuestas: 3",
        has_verified_payment=True,
        is_hourly=False,
        skills=("C#", ".NET", "PostgreSQL", "Docker"),
        description=long_desc,
        posted_date="Hace 12 minutos",
        country="España",
        language="ES",
        client_rating=4.5,
        search_name="Skills Core",
    )

    msg = format_job_message(
        job,
        matched_keywords=("c#", ".net", "docker"),
        description_max_chars=280,
    )

    assert "<script>" not in msg
    assert "&lt;script&gt;" in msg
    assert "Backend C# &amp; .NET &lt;Microservicios&gt;" in msg
    assert 'href="https://www.workana.com/job/api-c-sharp?a=1&amp;b=2"' in msg
    assert "Match fuerte" in msg
    assert "USD 1.000 - 3.000" in msg
    assert "Propuestas:</b> 3" in msg
    assert "Pago verificado" in msg
    assert "4.50" in msg
    assert "Verificar antes de ofertar" in msg
    assert "ES" in msg
    assert "c#, .net, docker" in msg

    truncated = truncate_text(long_desc, max_chars=280)
    assert len(truncated) <= 280
    assert truncated.endswith("…")


def test_telegram_notifier_retries_on_429_and_500() -> None:
    attempts: list[int] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        payload = json.loads(request.content.decode("utf-8"))
        assert payload["parse_mode"] == "HTML"
        if len(attempts) == 1:
            return httpx.Response(
                429,
                json={"ok": False, "parameters": {"retry_after": 3}},
            )
        if len(attempts) == 2:
            return httpx.Response(502, text="Bad Gateway")
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})

    cfg = TelegramConfig(
        bot_token="fake-token",
        chat_id="999",
        max_retries=4,
        retry_base_seconds=1.0,
    )
    with TelegramNotifier(
        cfg,
        transport=httpx.MockTransport(handler),
        sleep_fn=sleeps.append,
    ) as notifier:
        ok = notifier.send_html("<b>Test</b>")

    assert ok is True
    assert len(attempts) == 3
    assert sleeps == [3.0, 2.0]


def test_telegram_notifier_does_not_crash_on_400() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"ok": False, "description": "Bad Request"})

    cfg = TelegramConfig(bot_token="fake", chat_id="999", max_retries=3)
    with TelegramNotifier(
        cfg,
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
    ) as notifier:
        assert notifier.send_html("<b>Broken</b>") is False
