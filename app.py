"""
TracePilot Demo Project (project_1)
Simulates realistic API/service logs (success, warnings, bugs/errors)
and sends them to Axiom for testing TracePilot.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import axiom_py
from dotenv import load_dotenv

# Load root .env (tracepilot_v2/.env)
ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(ROOT_ENV)

AXIOM_API_KEY = os.getenv("AXIOM_API_KEY")
AXIOM_DATASET = os.getenv("AXIOM_DATASET", "tracepilot-development-logs")

if not AXIOM_API_KEY:
    print(f"ERROR: AXIOM_API_KEY not found (checked {ROOT_ENV})", file=sys.stderr)
    sys.exit(1)

client = axiom_py.Client(token=AXIOM_API_KEY)

SERVICES = ["auth-service", "order-service", "payment-service", "inventory-service", "notification-service"]
USERS = ["usr_101", "usr_102", "usr_103", "usr_204", "usr_309", "usr_412"]
REGIONS = ["us-east-1", "eu-west-1", "ap-south-1"]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _base_event(service: str, level: str, message: str, trace_id: str | None = None, **extra: Any) -> dict[str, Any]:
    event: dict[str, Any] = {
        "_time": _now_iso(),
        "level": level,
        "service": service,
        "env": "development",
        "region": random.choice(REGIONS),
        "trace_id": trace_id or uuid.uuid4().hex,
        "span_id": uuid.uuid4().hex[:16],
        "user_id": random.choice(USERS),
        "message": message,
    }
    event.update(extra)
    return event


def _scenario_normal_login() -> dict[str, Any]:
    latency = random.randint(25, 140)
    return _base_event(
        "auth-service",
        "INFO",
        "User logged in successfully",
        endpoint="/api/v1/auth/login",
        method="POST",
        status_code=200,
        latency_ms=latency,
        auth_provider=random.choice(["password", "google", "github"]),
    )


def _scenario_normal_order() -> dict[str, Any]:
    order_id = f"ord_{random.randint(10000, 99999)}"
    amount = round(random.uniform(15.0, 499.99), 2)
    return _base_event(
        "order-service",
        "INFO",
        f"Order {order_id} created successfully",
        endpoint="/api/v1/orders",
        method="POST",
        status_code=201,
        latency_ms=random.randint(60, 220),
        order_id=order_id,
        amount_usd=amount,
        item_count=random.randint(1, 5),
    )


def _scenario_cache_miss_warning() -> dict[str, Any]:
    return _base_event(
        "inventory-service",
        "WARN",
        "Redis cache miss; falling back to primary database",
        endpoint="/api/v1/inventory/check",
        method="GET",
        status_code=200,
        latency_ms=random.randint(350, 900),
        cache_key=f"sku:{random.randint(100, 999)}",
    )


def _scenario_slow_query_warning() -> dict[str, Any]:
    return _base_event(
        "order-service",
        "WARN",
        "Slow database query detected on orders table",
        endpoint="/api/v1/orders/history",
        method="GET",
        status_code=200,
        latency_ms=random.randint(1200, 3200),
        db_query="SELECT * FROM orders WHERE user_id = $1 ORDER BY created_at DESC",
        rows_scanned=random.randint(50000, 250000),
    )


def _scenario_bug_zero_division() -> dict[str, Any]:
    """Intentional bug: discount calculation divides by zero when item_count is 0."""
    try:
        total = 199.99
        item_count = 0
        # pyrefly: ignore[division-by-zero]
        _ = total / item_count  # BUG
    except ZeroDivisionError as exc:
        return _base_event(
            "order-service",
            "ERROR",
            f"Unhandled exception calculating per-item discount: {exc}",
            endpoint="/api/v1/orders/discount",
            method="POST",
            status_code=500,
            latency_ms=random.randint(40, 120),
            error_type=type(exc).__name__,
            error_message=str(exc),
            stack_trace=traceback.format_exc(),
        )
    raise AssertionError("Unreachable")


def _scenario_bug_key_error() -> dict[str, Any]:
    """Intentional bug: missing expected field in webhook payload."""
    try:
        payload: dict[str, Any] = {"event": "payment.succeeded", "amount": 49.00}
        _ = payload["transaction_id"]  # BUG: missing key
    except KeyError as exc:
        return _base_event(
            "payment-service",
            "ERROR",
            f"Payment webhook failed: missing field {exc}",
            endpoint="/api/v1/webhooks/stripe",
            method="POST",
            status_code=500,
            latency_ms=random.randint(15, 80),
            error_type=type(exc).__name__,
            error_message=str(exc),
            stack_trace=traceback.format_exc(),
        )
    raise AssertionError("Unreachable")


def _scenario_payment_timeout() -> dict[str, Any]:
    return _base_event(
        "payment-service",
        "ERROR",
        "Upstream payment gateway timed out after 5000ms",
        endpoint="/api/v1/payments/charge",
        method="POST",
        status_code=504,
        latency_ms=5000 + random.randint(10, 250),
        error_type="GatewayTimeoutError",
        gateway="stripe",
        retry_attempt=random.randint(1, 3),
    )


def _scenario_auth_failure() -> dict[str, Any]:
    return _base_event(
        "auth-service",
        "ERROR",
        "JWT signature verification failed: token expired",
        endpoint="/api/v1/auth/verify",
        method="GET",
        status_code=401,
        latency_ms=random.randint(5, 25),
        error_type="TokenExpiredError",
    )


def _scenario_notification_failure() -> dict[str, Any]:
    return _base_event(
        "notification-service",
        "ERROR",
        "Failed to deliver email via SMTP: connection refused",
        endpoint="/internal/notify/email",
        method="POST",
        status_code=503,
        latency_ms=random.randint(200, 600),
        error_type="ConnectionRefusedError",
        channel="email",
    )


def _scenario_bug_currency_conversion() -> dict[str, Any]:
    """Intentional bug: multiplies subtotal by None when exchange rate is missing."""
    try:
        subtotal = 149.50
        exchange_rates: dict[str, float] = {"USD": 1.0, "EUR": 0.92}
        rate = exchange_rates.get("INR")  # BUG: returns None, not guarded
        _ = subtotal * rate  # type: ignore[operator]
    except TypeError as exc:
        return _base_event(
            "billing-service",
            "ERROR",
            f"Currency conversion failed for INR: {exc}",
            endpoint="/api/v1/billing/convert",
            method="POST",
            status_code=500,
            latency_ms=random.randint(15, 60),
            error_type=type(exc).__name__,
            error_message=str(exc),
            currency="INR",
            stack_trace=traceback.format_exc(),
        )
    raise AssertionError("Unreachable")


SCENARIOS = [
    (_scenario_normal_login, 22),
    (_scenario_normal_order, 22),
    (_scenario_cache_miss_warning, 10),
    (_scenario_slow_query_warning, 8),
    (_scenario_bug_currency_conversion, 18),
    (_scenario_bug_zero_division, 5),
    (_scenario_bug_key_error, 5),
    (_scenario_payment_timeout, 4),
    (_scenario_auth_failure, 3),
    (_scenario_notification_failure, 3),
]


def generate_events(count: int) -> list[dict[str, Any]]:
    funcs = [s[0] for s in SCENARIOS]
    weights = [s[1] for s in SCENARIOS]
    chosen = random.choices(funcs, weights=weights, k=count)
    return [fn() for fn in chosen]


def send_batch(events: list[dict[str, Any]]) -> None:
    res = client.ingest_events(dataset=AXIOM_DATASET, events=events)
    counts = {"INFO": 0, "WARN": 0, "ERROR": 0}
    for e in events:
        counts[e["level"]] = counts.get(e["level"], 0) + 1
    print(
        f"[{_now_iso()}] Sent {res.ingested} events to '{AXIOM_DATASET}' "
        f"(failed={res.failed}) | INFO={counts['INFO']} WARN={counts['WARN']} ERROR={counts['ERROR']}"
    )
    for e in events:
        if e["level"] == "ERROR":
            print(f"   -> [ERROR] {e['service']} | {e['endpoint']} ({e['status_code']}) | {e['message']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Send demo logs (success, warnings, bugs) to Axiom.")
    parser.add_argument("-n", "--count", type=int, default=15, help="Events per batch (default: 15)")
    parser.add_argument("--loop", action="store_true", help="Continuously send batches until Ctrl+C")
    parser.add_argument("--interval", type=float, default=5.0, help="Seconds between batches in --loop mode")
    args = parser.parse_args()

    print(f"TracePilot Demo Project -> dataset='{AXIOM_DATASET}'")
    if args.loop:
        print(f"Running continuously (batch={args.count}, interval={args.interval}s). Press Ctrl+C to stop.")
        try:
            while True:
                send_batch(generate_events(args.count))
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("\nStopped.")
    else:
        send_batch(generate_events(args.count))


if __name__ == "__main__":
    main()
