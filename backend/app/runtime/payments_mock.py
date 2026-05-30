"""Deterministic payments-ops fixtures for the demo workflows."""

from __future__ import annotations

from collections import Counter
from typing import Any

MERCHANTS: list[dict[str, Any]] = [
    {
        "id": "mch_globo_bistro",
        "name": "Globo Bistro",
        "country": "BR",
        "segment": "food_delivery",
        "tier": "enterprise",
        "support_owner": "latam-payments",
        "enabled_methods": ["card", "pix", "wallet"],
    },
    {
        "id": "mch_andes_outfitters",
        "name": "Andes Outfitters",
        "country": "CO",
        "segment": "retail",
        "tier": "growth",
        "support_owner": "merchant-success",
        "enabled_methods": ["card", "bank_transfer"],
    },
    {
        "id": "mch_lima_luxe",
        "name": "Lima Luxe Travel",
        "country": "PE",
        "segment": "travel",
        "tier": "enterprise",
        "support_owner": "latam-payments",
        "enabled_methods": ["card", "bank_transfer", "wallet"],
    },
]


TRANSACTIONS: list[dict[str, Any]] = [
    {
        "id": "txn_br_1001",
        "merchant_id": "mch_globo_bistro",
        "country": "BR",
        "payment_method": "pix",
        "provider": "PixHub",
        "status": "failed",
        "amount": 183.70,
        "currency": "BRL",
        "created_at": "2026-05-24T13:02:11Z",
        "failure_code": "PROVIDER_TIMEOUT",
        "failure_reason": "Provider did not return confirmation before timeout.",
    },
    {
        "id": "txn_br_1002",
        "merchant_id": "mch_globo_bistro",
        "country": "BR",
        "payment_method": "pix",
        "provider": "PixHub",
        "status": "failed",
        "amount": 95.10,
        "currency": "BRL",
        "created_at": "2026-05-24T13:04:43Z",
        "failure_code": "PROVIDER_TIMEOUT",
        "failure_reason": "Provider did not return confirmation before timeout.",
    },
    {
        "id": "txn_br_1003",
        "merchant_id": "mch_globo_bistro",
        "country": "BR",
        "payment_method": "card",
        "provider": "PayGateOne",
        "status": "failed",
        "amount": 220.00,
        "currency": "BRL",
        "created_at": "2026-05-24T13:06:01Z",
        "failure_code": "ACQUIRER_91",
        "failure_reason": "Issuer or switch unavailable.",
    },
    {
        "id": "txn_br_1004",
        "merchant_id": "mch_globo_bistro",
        "country": "BR",
        "payment_method": "pix",
        "provider": "PixHub",
        "status": "succeeded",
        "amount": 44.50,
        "currency": "BRL",
        "created_at": "2026-05-24T13:08:19Z",
        "failure_code": None,
        "failure_reason": None,
    },
    {
        "id": "txn_br_1005",
        "merchant_id": "mch_globo_bistro",
        "country": "BR",
        "payment_method": "wallet",
        "provider": "WalletLink",
        "status": "succeeded",
        "amount": 61.30,
        "currency": "BRL",
        "created_at": "2026-05-24T13:10:09Z",
        "failure_code": None,
        "failure_reason": None,
    },
    {
        "id": "txn_co_2001",
        "merchant_id": "mch_andes_outfitters",
        "country": "CO",
        "payment_method": "card",
        "provider": "CardNet",
        "status": "succeeded",
        "amount": 149000,
        "currency": "COP",
        "created_at": "2026-05-24T14:12:33Z",
        "failure_code": None,
        "failure_reason": None,
    },
    {
        "id": "txn_co_2002",
        "merchant_id": "mch_andes_outfitters",
        "country": "CO",
        "payment_method": "card",
        "provider": "CardNet",
        "status": "failed",
        "amount": 99000,
        "currency": "COP",
        "created_at": "2026-05-24T14:15:02Z",
        "failure_code": "INSUFFICIENT_FUNDS",
        "failure_reason": "Issuer declined for insufficient funds.",
    },
    {
        "id": "txn_co_2003",
        "merchant_id": "mch_andes_outfitters",
        "country": "CO",
        "payment_method": "bank_transfer",
        "provider": "BankTransferLatam",
        "status": "succeeded",
        "amount": 420000,
        "currency": "COP",
        "created_at": "2026-05-24T14:20:18Z",
        "failure_code": None,
        "failure_reason": None,
    },
    {
        "id": "txn_pe_3001",
        "merchant_id": "mch_lima_luxe",
        "country": "PE",
        "payment_method": "bank_transfer",
        "provider": "BankTransferLatam",
        "status": "failed",
        "amount": 1180.00,
        "currency": "PEN",
        "created_at": "2026-05-24T15:03:21Z",
        "failure_code": "PROVIDER_MAINTENANCE",
        "failure_reason": "Provider maintenance window rejected new transactions.",
    },
    {
        "id": "txn_pe_3002",
        "merchant_id": "mch_lima_luxe",
        "country": "PE",
        "payment_method": "card",
        "provider": "PayGateOne",
        "status": "succeeded",
        "amount": 790.00,
        "currency": "PEN",
        "created_at": "2026-05-24T15:08:44Z",
        "failure_code": None,
        "failure_reason": None,
    },
]


PROVIDER_HEALTH: list[dict[str, Any]] = [
    {
        "provider": "PixHub",
        "country": "BR",
        "payment_method": "pix",
        "status": "degraded",
        "incidents": [
            {
                "id": "inc_pixhub_br_0524",
                "started_at": "2026-05-24T12:52:00Z",
                "summary": "Elevated timeout rate on BR Pix confirmation callbacks.",
                "impact": "Intermittent failed or delayed Pix confirmations.",
            }
        ],
        "recommendation": "Retry failed Pix payments after 10 minutes and route urgent volume to wallet where available.",
    },
    {
        "provider": "PayGateOne",
        "country": "BR",
        "payment_method": "card",
        "status": "degraded",
        "incidents": [
            {
                "id": "inc_paygateone_br_cards_0524",
                "started_at": "2026-05-24T13:00:00Z",
                "summary": "Issuer-switch availability errors above normal baseline.",
                "impact": "Card approvals are lower for a subset of Brazilian issuers.",
            }
        ],
        "recommendation": "Monitor issuer error code ACQUIRER_91 and prefer alternate card routing for enterprise merchants.",
    },
    {
        "provider": "CardNet",
        "country": "CO",
        "payment_method": "card",
        "status": "healthy",
        "incidents": [],
        "recommendation": "No provider action needed; investigate issuer/customer-level declines.",
    },
    {
        "provider": "BankTransferLatam",
        "country": "PE",
        "payment_method": "bank_transfer",
        "status": "maintenance",
        "incidents": [
            {
                "id": "inc_banktransferlatam_pe_maint_0524",
                "started_at": "2026-05-24T14:45:00Z",
                "summary": "Scheduled provider maintenance rejecting new PE bank-transfer attempts.",
                "impact": "Bank-transfer payments fail until the provider window closes.",
            }
        ],
        "recommendation": "Set expectations with affected merchants and suggest card fallback during the window.",
    },
    {
        "provider": "WalletLink",
        "country": "BR",
        "payment_method": "wallet",
        "status": "healthy",
        "incidents": [],
        "recommendation": "Wallet route is healthy and can absorb urgent fallback volume.",
    },
]


def normalize(value: str | None) -> str:
    return (value or "").strip().casefold()


def find_merchant(merchant_id_or_name: str) -> dict[str, Any] | None:
    needle = normalize(merchant_id_or_name)
    for merchant in MERCHANTS:
        if normalize(merchant["id"]) == needle or normalize(merchant["name"]) == needle:
            return merchant
    for merchant in MERCHANTS:
        if needle and needle in normalize(merchant["name"]):
            return merchant
    return None


def transactions_for_merchant(merchant_id: str) -> list[dict[str, Any]]:
    return [txn for txn in TRANSACTIONS if txn["merchant_id"] == merchant_id]


def summarize_transactions(transactions: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(transactions)
    by_status = Counter(str(txn["status"]) for txn in transactions)
    failure_codes = Counter(
        str(txn["failure_code"]) for txn in transactions if txn.get("failure_code")
    )
    succeeded = by_status.get("succeeded", 0)
    return {
        "total": total,
        "by_status": dict(sorted(by_status.items())),
        "failed_count": by_status.get("failed", 0),
        "success_rate": round(succeeded / total, 4) if total else 0,
        "failure_codes": dict(failure_codes.most_common()),
    }


# ---------------------------------------------------------------------------
# PSP-level health data for NOC Monitor tools
# PSP_B has a scripted anomaly: approval rate dropped from 92% → 61%
# ---------------------------------------------------------------------------

PSP_HEALTH: list[dict[str, Any]] = [
    {
        "psp": "PSP_A",
        "approval_rate": 91.4,
        "baseline_rate": 91.0,
        "status": "healthy",
        "volume_last_5m": 342,
        "degraded_since": None,
    },
    {
        "psp": "PSP_B",
        "approval_rate": 61.2,
        "baseline_rate": 92.0,
        "status": "degraded",
        "volume_last_5m": 287,
        "degraded_since": "2026-05-28T10:02:00Z",
    },
    {
        "psp": "PSP_C",
        "approval_rate": 88.7,
        "baseline_rate": 88.0,
        "status": "healthy",
        "volume_last_5m": 198,
        "degraded_since": None,
    },
]

# Simulated transaction windows keyed by (psp, minutes_bucket)
_PSP_WINDOWS: dict[str, dict[str, Any]] = {
    "PSP_A": {"count": 342, "approved": 313, "declined": 29, "approval_rate": 91.4},
    "PSP_B": {"count": 287, "approved": 176, "declined": 111, "approval_rate": 61.2},
    "PSP_C": {"count": 198, "approved": 176, "declined": 22, "approval_rate": 88.7},
}


def psp_health_list() -> list[dict[str, Any]]:
    """Return [{psp, approval_rate, baseline_rate, status, volume_last_5m, degraded_since}].

    The baseline_rate is what the NOC Monitor compares the current approval_rate
    against to decide whether a >20% drop (anomaly) has occurred.
    """
    return [
        {
            "psp": p["psp"],
            "approval_rate": p["approval_rate"],
            "baseline_rate": p["baseline_rate"],
            "status": p["status"],
            "volume_last_5m": p["volume_last_5m"],
            "degraded_since": p["degraded_since"],
        }
        for p in PSP_HEALTH
    ]


def transaction_window(psp: str | None, minutes: int = 5) -> dict[str, Any]:
    """Return transaction stats for a PSP over the last N minutes.

    If psp is None, returns aggregate across all PSPs.
    """
    if psp is None:
        total = sum(w["count"] for w in _PSP_WINDOWS.values())
        approved = sum(w["approved"] for w in _PSP_WINDOWS.values())
        declined = total - approved
        return {
            "psp": "all",
            "minutes": minutes,
            "count": total,
            "approved": approved,
            "declined": declined,
            "approval_rate": round(approved / total * 100, 1) if total else 0,
        }
    key = psp.upper()
    w = _PSP_WINDOWS.get(key, {"count": 0, "approved": 0, "declined": 0, "approval_rate": 0.0})
    return {
        "psp": key,
        "minutes": minutes,
        "count": w["count"],
        "approved": w["approved"],
        "declined": w["declined"],
        "approval_rate": w["approval_rate"],
    }
