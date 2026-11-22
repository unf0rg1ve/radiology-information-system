"""Check the bundled CSV structure; this does not validate clinical or official tariffs."""
import csv
import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse


def test_bundled_tariff_csv():
    path = Path(__file__).resolve().parents[2] / "docs/refs/tariff-radiology.csv"
    with path.open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    assert rows
    assert len({row["code_gombp"] for row in rows}) == len(rows)
    for row in rows:
        assert None not in row and None not in row.values(), row["code_gombp"]
        assert row["name_ru"] and row["body_part"]
        assert row["modality"] in {"CT", "MR", "CR", "DX", "US", "MG", "RF"}
        assert row["contrast_agent"] in {"true", "false"}
        assert int(row["duration_min"]) > 0
        date.fromisoformat(row["valid_from"])
        for field in ("tariff_gombp", "tariff_osms", "tariff_paid"):
            assert Decimal(row[field]).is_finite() and Decimal(row[field]) >= 0


def test_official_tariff_candidate_is_unique_and_not_claimed_final():
    path = Path(__file__).resolve().parents[2] / "docs/refs/tariff-radiology-2026-candidate.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["status"] == "CANDIDATE_NOT_IMPORTED"
    assert data["requested_as_of"] == "2026-09-28"
    assert data["source_url"] == "https://old.adilet.zan.kz/rus/docs/G26RR000076"
    rows = data["services"]
    assert len(rows) == len({row["code"] for row in rows}) == 176
    for row in rows:
        assert re.fullmatch(r"C03\.\d{3}\.(004|005|006|007)", row["code"])
        assert row["name_ru"] and row["tariff_paid_kzt"] is None
        amount = Decimal(row["base_tariff_kzt"])
        assert amount.is_finite() and amount > 0
        assert amount == amount.quantize(Decimal("0.01"))
    assert next(row for row in rows if row["code"] == "C03.001.006")["base_tariff_kzt"] == "8200.90"


def test_clinic_price_research_keeps_sources_and_uncertainty():
    refs = Path(__file__).resolve().parents[2] / "docs/refs"
    data = json.loads((refs / "clinic-paid-prices-2026-09-28.json").read_text(encoding="utf-8"))
    official = json.loads((refs / "tariff-radiology-2026-candidate.json").read_text(encoding="utf-8"))
    assert data["status"] == "RESEARCH_NOT_IMPORTED"
    assert data["requested_as_of"] == data["retrieved_on"] == "2026-09-28"
    assert data["effective_from"] is None and data["effective_date_verified"] is False
    assert data["clinic_branch_verified"] is False
    rows = data["services"]
    assert len(rows) == len({row["code"] for row in rows}) == 176
    assert {row["code"] for row in rows} == {row["code"] for row in official["services"]}
    for row in rows:
        assert row["name_ru"] and row["note"]
        assert row["approved_tariff_paid_kzt"] is None
        assert row["match_status"] in data["match_status_meanings"]
        assert (row["match_status"] == "not_found") == (not row["offers"])
        for offer in row["offers"]:
            assert offer["source_label"]
            source = urlparse(offer["source_url"])
            assert source.scheme == "https"
            assert source.netloc == {"Divera": "divera.kz", "Dea": "dea.kz"}[offer["clinic"]]
            amount = Decimal(offer["amount_kzt"])
            assert amount.is_finite() and amount > 0
            assert amount == amount.quantize(Decimal("0.01"))
            published = re.sub(r"\s|от|₸", "", offer["price_text"]).replace(",", ".")
            assert amount == Decimal(published)
            if offer["clinic"] == "Dea":
                assert offer["price_kind"] == "from" and offer["price_text"].startswith("от ")
                detail = re.sub(r"\s|₸", "", offer["detail_price_text"])
                assert amount == Decimal(detail)
                assert re.fullmatch(r"[0-9a-f]{64}", offer["detail_html_sha256"])
            else:
                assert offer["price_kind"] == "listed"


def test_remaining_clinic_prices_cover_exactly_the_missing_services():
    refs = Path(__file__).resolve().parents[2] / "docs/refs"
    baseline = json.loads((refs / "clinic-paid-prices-2026-09-28.json").read_text(encoding="utf-8"))
    data = json.loads((refs / "clinic-paid-prices-remaining-2026-09-28.json").read_text(encoding="utf-8"))
    official = json.loads((refs / "tariff-radiology-2026-candidate.json").read_text(encoding="utf-8"))
    expected = {r["code"]: r for r in baseline["services"] if r["match_status"] == "not_found"}
    base_amounts = {r["code"]: r["base_tariff_kzt"] for r in official["services"]}
    assert data["status"] == "RESEARCH_NOT_IMPORTED"
    assert data["requested_as_of"] == data["retrieved_on"] == "2026-09-28"
    assert data["currency"] == "KZT"
    assert data["effective_from"] is None and data["effective_date_verified"] is False
    rows = data["services"]
    assert len(rows) == len({r["code"] for r in rows}) == len(expected) == 77
    assert {r["code"] for r in rows} == expected.keys()
    sources = {s["url"]: s for s in data["sources"]}
    allowed_hosts = {
        "umc.edu.kz", "almaty-cgkb.kz", "www.diagnostik.kz", "kbka.sko.kz",
        "kk.aqmed.kz", "ambulatory.kz", "cancercenter.kz", "crb-sarkand.kz",
    }
    for row in rows:
        assert row["name_ru"] == expected[row["code"]]["name_ru"]
        assert row["note"] and row["approved_tariff_paid_kzt"] is None
        assert row["match_status"] in data["match_status_meanings"]
        assert (row["match_status"] == "not_found") == (not row["offers"])
        assert row["base_tariff_reference_kzt"] == base_amounts[row["code"]]
        assert row["legacy_reference"]["current_price"] is False
        assert row["legacy_reference"]["row"] > 0
        for offer in row["offers"]:
            source = sources[offer["source_url"]]
            url = urlparse(offer["source_url"])
            assert url.scheme == "https" and url.netloc in allowed_hosts
            assert source["clinic"] == offer["clinic"] and source["date_evidence"]
            assert offer["source_sha256"] == source["html_sha256"]
            assert re.fullmatch(r"[0-9a-f]{64}", offer["source_sha256"])
            assert offer["observed_on"] == data["retrieved_on"]
            assert offer["effective_date_verified"] is False and offer["effective_from"] is None
            assert offer["source_label"] in offer["evidence_row"]
            assert offer["price_text"] in offer["evidence_row"]
            if offer["source_code"] is not None:
                assert offer["source_code"] in offer["evidence_row"]
            amount = Decimal(offer["amount_kzt"])
            published = re.sub(r"\s|KZT|₸|тг\.", "", offer["price_text"]).replace(",", ".")
            assert amount.is_finite() and amount > 0
            assert amount == amount.quantize(Decimal("0.01")) == Decimal(published)
            if row["match_status"] == "legacy_or_undated":
                assert url.netloc == "crb-sarkand.kz"
                old_base = offer["evidence_row"][3].replace(" ", "").replace(",", ".")
                assert Decimal(old_base) == Decimal(row["legacy_reference"]["amount_kzt"])
                assert offer["price_text"] == offer["evidence_row"][5]
