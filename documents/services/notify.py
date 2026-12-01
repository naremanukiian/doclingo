"""Outbound notifications: HMAC-signed webhooks fired for every audit event.

Receivers verify ``X-DocLingo-Signature: t=<unix>,v1=<hex>`` where
``v1 = HMAC_SHA256(secret, f"{t}.{raw_body}")`` (same scheme as Stripe).
"""
import hashlib
import hmac
import json
import logging
import threading
import time

import requests
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger(__name__)


def sign_payload(secret, body: bytes, ts=None):
    ts = str(int(ts or time.time()))
    mac = hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def verify_signature(secret, body: bytes, header: str, tolerance=300):
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        ts = int(parts["t"])
    except (ValueError, KeyError):
        return False
    if abs(time.time() - ts) > tolerance:
        return False
    expected = sign_payload(secret, body, ts).split("v1=")[1]
    return hmac.compare_digest(expected, parts.get("v1", ""))


def event_logged(ev):
    from ..models import WebhookDelivery, WebhookEndpoint
    job = ev.job
    endpoints = WebhookEndpoint.objects.filter(active=True).filter(
        Q(owner__isnull=True) | Q(owner=job.submitted_by_id) | Q(owner__is_superuser=True))
    targets = [e for e in endpoints if not e.events or ev.action in e.events]
    if not targets:
        return
    payload = {
        "event": ev.action, "seq": ev.seq, "event_hash": ev.hash, "at": ev.created_at.isoformat(),
        "job": {"id": str(job.id), "status": job.status, "document_type": job.document_type,
                "certificate_number": job.certificate_number, "client_reference": job.client_reference},
    }
    deliveries = [WebhookDelivery.objects.create(endpoint=e, event=ev.action, payload=payload) for e in targets]
    ids = [d.pk for d in deliveries]
    if settings.DOCLINGO["EXECUTION_MODE"] == "sync":
        transaction.on_commit(lambda: [deliver(i) for i in ids])
    else:
        transaction.on_commit(lambda: threading.Thread(target=lambda: [deliver(i) for i in ids], daemon=True).start())


def deliver(delivery_id, retries=None):
    from ..models import WebhookDelivery
    d = WebhookDelivery.objects.select_related("endpoint").get(pk=delivery_id)
    retries = settings.DOCLINGO["WEBHOOK_RETRIES"] if retries is None else retries
    body = json.dumps(d.payload, ensure_ascii=False, separators=(",", ":")).encode()
    for attempt in range(1, retries + 1):
        d.attempts = attempt
        try:
            r = requests.post(d.endpoint.url, data=body, timeout=10, headers={
                "Content-Type": "application/json", "User-Agent": "DocLingo-Webhooks/2",
                "X-DocLingo-Event": d.event, "X-DocLingo-Signature": sign_payload(d.endpoint.secret, body)})
            d.status_code = r.status_code
            if 200 <= r.status_code < 300:
                d.delivered_at, d.error = timezone.now(), ""
                d.save()
                return True
            d.error = f"HTTP {r.status_code}"
        except requests.RequestException as exc:
            d.error = str(exc)[:500]
        d.save()
        if attempt < retries:
            time.sleep(min(2 ** attempt, 30) * settings.DOCLINGO["WEBHOOK_BACKOFF"])
    logger.warning("Webhook %s to %s failed: %s", d.event, d.endpoint.url, d.error)
    return False
