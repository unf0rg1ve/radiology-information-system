"""Import the reviewed 176-code catalogue without turning research into billing prices."""
import argparse
import asyncio
import copy
import json
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select, text
from app.core.database import AsyncSessionLocal
from app.models.audit_log import AuditLog
from app.models.service import Service

DOCS = Path(__file__).resolve().parents[2] / "docs"
CATALOG = "kz-radiology-2026-09-28"
OBSERVED = "2026-09-28"
STATUSES = {"name_match", "published_match", "proposed_match", "protocol_review", "legacy_or_undated", "not_found"}
CLINIC_HOSTS = {
    "divera.kz", "dea.kz", "umc.edu.kz", "almaty-cgkb.kz", "www.diagnostik.kz",
    "kbka.sko.kz", "kk.aqmed.kz", "ambulatory.kz", "cancercenter.kz", "crb-sarkand.kz",
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def indexed(rows):
    result = {row["code"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("Duplicate service codes in source")
    return result


def money(value):
    amount = Decimal(value)
    if not amount.is_finite() or amount <= 0 or amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Invalid research price")
    return format(amount, ".2f")


def load_catalog(docs=DOCS):
    official = read_json(docs / "refs/tariff-radiology-2026-candidate.json")
    baseline = read_json(docs / "refs/clinic-paid-prices-2026-09-28.json")
    supplement = read_json(docs / "refs/clinic-paid-prices-remaining-2026-09-28.json")
    settings = read_json(docs / "refs/service-catalog-settings.json")
    codes = indexed(official["services"])
    paid = indexed(baseline["services"])
    extra = indexed(supplement["services"])
    if (len(codes) != 176 or codes.keys() != paid.keys()
            or set(extra) != {code for code, row in paid.items() if row["match_status"] == "not_found"}
            or codes.keys() != settings["body_parts"].keys()):
        raise ValueError("Incomplete or mismatched catalogue; no changes applied")
    for source in (official, baseline, supplement):
        if source["requested_as_of"] != OBSERVED:
            raise ValueError("Unexpected source edition")
    if official["status"] != "CANDIDATE_NOT_IMPORTED" or official["source_url"] != "https://old.adilet.zan.kz/rus/docs/G26RR000076":
        raise ValueError("Unexpected base tariff source")
    paid.update(extra)
    result = []
    for code, row in sorted(codes.items()):
        if not re.fullmatch(r"C03\.\d{3}\.(004|005|006|007)", code):
            raise ValueError(f"Invalid code: {code}")
        research = paid[code]
        if research["name_ru"] != row["name_ru"] or research["match_status"] not in STATUSES:
            raise ValueError(f"Inconsistent service: {code}")
        offers = copy.deepcopy(research["offers"])
        if (research["match_status"] == "not_found") != (not offers):
            raise ValueError(f"Inconsistent price status: {code}")
        for offer in offers:
            url = urlparse(offer["source_url"])
            if url.scheme != "https" or url.netloc not in CLINIC_HOSTS or not offer["source_label"]:
                raise ValueError(f"Invalid clinic source: {code}")
            offer["amount_kzt"] = money(offer["amount_kzt"])
            published = re.sub(r"\s|от|₸|KZT|тг\.", "", offer["price_text"]).replace(",", ".")
            if Decimal(published) != Decimal(offer["amount_kzt"]) or offer["price_kind"] not in {"listed", "from"}:
                raise ValueError(f"Price differs from evidence: {code}")
            offer["effective_date_verified"] = False
        body = settings["body_parts"][code]
        if not row["name_ru"] or len(row["name_ru"]) > 300 or (body is not None and not 0 < len(body) <= 100):
            raise ValueError(f"Invalid service description: {code}")
        modality = settings["modality_overrides"].get(code, {"004": "US", "005": "CR", "006": "CT", "007": "MR"}[code[-3:]])
        result.append({
            "catalog_key": f"{CATALOG}:{code}", "code_gombp": code, "code_osms": code,
            "name_ru": row["name_ru"], "modality": modality, "body_part": body,
            "contrast_agent": code in settings["contrast_codes"],
            "duration_min": {"US": 20, "CR": 15, "CT": 20, "MR": 40, "MG": 20, "RF": 30}[modality],
            "valid_from": date.fromisoformat(OBSERVED), "version": 1, "is_active": True,
            # Reference amounts must never enter approved tariff fields or PDF billing.
            "tariff_gombp": None, "tariff_osms": None, "tariff_paid": None,
            "tariff_reference": {
                "catalog": CATALOG, "observed_on": OBSERVED, "effective_date_verified": False,
                "match_status": research["match_status"], "note": research["note"], "offers": offers,
                "duration_note": "Учебная длительность; не норматив из тарификатора, уточнить для аппарата и протокола.",
                "base": {
                    "amount_kzt": money(row["base_tariff_kzt"]), "source_url": official["source_url"],
                    "source_order": official["source_order"], "application_from": official["tariff_application_from"],
                    "note": official["verification_note"],
                    "scope": "Единая базовая стоимость ГОБМП и (или) ОСМС, не гарантия покрытия каждым пакетом.",
                },
            },
        })
    return result, settings


async def import_catalog(session, docs=DOCS):
    rows, settings = load_catalog(docs)
    # Serialize startup/manual imports; the unique key also prevents duplicates.
    await session.execute(text("SELECT pg_advisory_xact_lock(20260928, 176)"))
    services = (await session.execute(select(Service))).scalars().all()
    existing = {s.catalog_key: s for s in services if s.catalog_key}
    missing = [row for row in rows if row["catalog_key"] not in existing]
    if not missing:
        return {"created": 0, "archived": 0, "preserved": len(rows)}
    defaults = read_json(docs / "service-referral-demo.json")["services"]
    demo_names = {(row["code_gombp"], row["name_ru"]) for row in defaults}
    legacy = {}
    for service in services:
        if service.catalog_key is None and (service.code_gombp, service.name_ru) in demo_names:
            if service.code_gombp in legacy:
                raise ValueError("Ambiguous legacy services; review manually")
            legacy[service.code_gombp] = service
    for row in missing:
        if any(s.code_gombp == row["code_gombp"] for s in services):
            raise ValueError(f"Existing unrecognized code {row['code_gombp']}; refusing overwrite")
    for row in missing:
        previous = legacy.get(settings["legacy_matches"].get(row["code_gombp"]))
        if previous:
            row["legacy_service_id"] = previous.id
            row["diagnosis_codes"] = copy.deepcopy(previous.diagnosis_codes)
            row["body_part"] = previous.body_part or row["body_part"]
            row["duration_min"] = previous.duration_min
            row["tariff_reference"]["duration_note"] = "Сохранена длительность ранее настроенной услуги; не тарифный норматив."
        service = Service(**row)
        session.add(service)
        await session.flush()
        session.add(AuditLog(entity_type="Service", entity_id=service.id, action="CATALOG_IMPORT",
                             after_json={"catalog_key": row["catalog_key"], "code": row["code_gombp"], "approved_prices": False}))
    archived = 0
    for service in legacy.values():
        if service.is_active:
            service.is_active = False
            archived += 1
            session.add(AuditLog(entity_type="Service", entity_id=service.id, action="CATALOG_ARCHIVE",
                                 before_json={"is_active": True}, after_json={"is_active": False, "catalog": CATALOG}))
    await session.flush()
    return {"created": len(missing), "archived": archived, "preserved": len(rows) - len(missing)}


async def main(apply):
    rows, _ = load_catalog()
    if not apply:
        print(json.dumps({"mode": "validate_only", "services": len(rows), "approved_prices": 0}))
        return
    async with AsyncSessionLocal() as session:
        async with session.begin():
            result = await import_catalog(session)
        print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Apply in one transaction; otherwise only validate sources")
    asyncio.run(main(parser.parse_args().apply))
