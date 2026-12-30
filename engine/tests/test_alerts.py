import json
from unittest.mock import MagicMock

import boto3

from engine import alerter


def test_console(monkeypatch, capsys):
    monkeypatch.setenv("ALERT_BACKEND", "console")
    assert alerter.notify({"id": 10}) == "console"
    assert '"id":10' in capsys.readouterr().out


def test_webhook(monkeypatch):
    monkeypatch.setenv("ALERT_BACKEND", "webhook")
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://example.invalid/notify")
    send = MagicMock()
    send.return_value.__enter__.return_value.status = 204
    monkeypatch.setattr(alerter, "urlopen", send)
    assert alerter.notify({"id": 4}) == "webhook"
    assert json.loads(send.call_args.args[0].data) == {"id": 4}


def test_delivery_failure_redacts_url(monkeypatch, capsys):
    monkeypatch.setenv("ALERT_BACKEND", "webhook")
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://example.invalid/private-address")
    monkeypatch.setattr(
        alerter, "urlopen", MagicMock(side_effect=OSError("private-address"))
    )
    assert alerter.notify({"id": 4}) == "failed"
    assert "private-address" not in capsys.readouterr().out


def test_sns(monkeypatch):
    monkeypatch.setenv("ALERT_BACKEND", "sns")
    monkeypatch.setenv("SNS_TOPIC_ARN", "test-topic")
    fake = MagicMock()
    monkeypatch.setattr(boto3, "client", fake)
    assert alerter.notify({"event": "recovered"}) == "sns"
    fake.return_value.publish.assert_called_once_with(
        TopicArn="test-topic", Message='{"event":"recovered"}'
    )
