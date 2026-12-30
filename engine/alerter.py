"""Console audit trail plus optional webhook or SNS notifications."""

import json
import os
from urllib.request import Request, urlopen


def notify(event):
    payload = json.dumps(event, separators=(",", ":"))
    print("ALERT", payload, flush=True)
    backend = os.getenv("ALERT_BACKEND", "console")
    if backend == "console":
        return "console"
    try:
        if backend == "webhook":
            url = os.environ["ALERT_WEBHOOK_URL"]
            if not url.startswith("https://"):
                raise ValueError("HTTPS required")
            req = Request(url, payload.encode(), {"Content-Type": "application/json"})
            with urlopen(req, timeout=3) as response:
                return "webhook" if 200 <= response.status < 300 else "failed"
        if backend == "sns":
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "sns",
                region_name=os.getenv("AWS_REGION", "ap-south-1"),
                config=Config(
                    connect_timeout=2, read_timeout=3, retries={"max_attempts": 0}
                ),
            )
            client.publish(TopicArn=os.environ["SNS_TOPIC_ARN"], Message=payload)
            return "sns"
        raise ValueError("Unsupported alert backend")
    except Exception as exc:  # noqa: BLE001 - isolate optional notification backends
        # Never print a URL containing webhook credentials or the AWS error body.
        print("Remote alert failed:", type(exc).__name__, flush=True)
        return "failed"
