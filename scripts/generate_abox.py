"""Gabungkan skema Turtle dan fakta pesanan dari CSV ke ontology/abox.ttl."""

from __future__ import annotations

import argparse
import json
import math
import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FD = "http://rsbp.its.ac.id/ontology/food-delivery#"

# Isi jika deteksi otomatis memilih kolom yang salah, misal:
#   COLUMN_OVERRIDES = {"delivery_time": "courier_transit_min"}
COLUMN_OVERRIDES = {}

# Kolom yang namanya sudah pasti (dari proposal)
FIXED_COLUMNS = {
    "order_id": "order_id",
    "city": "metro_city",
    "cuisine": "cuisine_category",
    "channel": "order_channel",
    "weather": "weather_condition",
    "tier": "customer_satisfaction_tier",
    "confidence": "confidence_score",
    "rationale": "cot_market_dynamics_rationale",
}

# Kolom numerik dicari lewat kata kunci di header (semua kata harus ada).
# Urutan alternatif = prioritas.
NUMERIC_KEYWORDS = {
    "order_value": [["order", "value"], ["order", "amount"], ["basket", "value"], ["subtotal"], ["order", "total"]],
    "discount": [["discount", "usd"], ["discount"], ["promo", "amount"]],
    "delivery_fee": [["delivery", "fee", "usd"], ["delivery", "fee"], ["shipping", "fee"], ["delivery", "charge"]],
    "distance": [["distance"]],
    "fulfillment": [["fulfillment"], ["total", "time"]],
    "rating": [["rating"]],
    "margin": [["net", "margin"], ["margin"]],
    # opsional: waktu antar kurir saja (untuk kecepatan). Jika tidak ada, pakai fulfillment.
    "delivery_time": [["delivery", "time"], ["transit"], ["courier", "time"], ["delivery", "duration"]],
    # opsional: jika dataset sudah punya kolom rasio ongkir / kecepatan, kolom itu dipakai langsung
    "fee_ratio": [["fee", "ratio"]],
    "speed": [["speed"]],
}
OPTIONAL_NUMERIC = {"delivery_time", "fee_ratio", "speed"}
RATIO_WORDS = ("ratio", "pct", "percent", "share", "rate")

# Penyebut jika rasio ongkir belum ada di dataset.
FEE_RATIO_DENOMINATOR = "order_value"

# Nilai kategori -> IRI di tbox_schema.ttl
CHANNELS = {"Online Delivery App": "OnlineDeliveryApp", "Dine-In POS": "DineInPOS",
            "Takeaway / Pickup": "TakeawayPickup"}
WEATHERS = {"Clear": "Clear", "Cloudy / Fog": "CloudyFog", "Rainy": "Rainy",
            "Heavy Rain / Storm": "HeavyRainStorm"}
CITIES = ["New York", "Tokyo", "Jakarta", "London", "Singapore", "Paris", "Sydney",
          "Berlin", "Sao Paulo", "Seoul", "Mumbai", "Toronto"]
CUISINES = ["Burgers & Fast Food", "Japanese & Sushi", "Italian & Pizza",
            "Indonesian & Asian Street Food", "Healthy & Bowls", "Indian & Curries",
            "Mexican & Tacos"]
TIERS = ["Delighted-5Star", "Satisfied-4Star", "Neutral-Tolerant-3Star",
         "Dissatisfied-ChurRisk-1to2Star"]


def slug(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z]+", "_", str(text)).strip("_")


def norm(text: str) -> str:
    """Normalisasi untuk mencocokkan label: tanpa aksen, huruf kecil, tanpa spasi berlebih."""
    t = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().lower()


def build_category_maps() -> dict[str, dict[str, str]]:
    """Kolom kategori -> {label ternormalisasi: nama lokal IRI}."""
    return {
        "channel": {norm(k): v for k, v in CHANNELS.items()},
        "weather": {norm(k): v for k, v in WEATHERS.items()},
        "city": {norm(v): "city_" + slug(v) for v in CITIES},
        "cuisine": {norm(v): "cuisine_" + slug(v) for v in CUISINES},
        "tier": {norm(v): "tier_" + slug(v) for v in TIERS},
    }


def dec(x) -> str:
    """Angka -> string xsd:decimal tanpa notasi ilmiah, maksimal 4 desimal."""
    d = Decimal(str(float(x))).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP).normalize()
    s = format(d, "f")
    return s if "." in s else s + ".0"


def find_column(df: pd.DataFrame, key: str) -> str | None:
    if key in COLUMN_OVERRIDES:
        return COLUMN_OVERRIDES[key]
    cols = list(df.columns)
    taken = set(FIXED_COLUMNS.values())
    for words in NUMERIC_KEYWORDS[key]:
        for c in cols:
            lc = c.lower()
            if c in taken or not all(w in lc for w in words) or not pd.api.types.is_numeric_dtype(df[c]):
                continue
            if key != "fee_ratio" and any(r in lc for r in RATIO_WORDS) and key != "rating":
                continue  # jangan ambil kolom persen/rasio untuk nilai USD
            if key != "fulfillment" and "fulfillment" in lc:
                continue  # jangan tertukar dengan waktu fulfillment
            return c
    return None


def load_and_validate(csv_path: Path, maps: dict[str, dict[str, str]]) -> tuple[pd.DataFrame, dict[str, str]]:
    df = pd.read_csv(csv_path, dtype={"order_id": "string"})
    df.columns = df.columns.str.strip()
    missing = [name for name in FIXED_COLUMNS.values() if name not in df]
    if missing:
        raise ValueError(f"Kolom wajib tidak ditemukan: {', '.join(missing)}")
    if df.empty:
        raise ValueError("Dataset tidak berisi pesanan.")

    cols = dict(FIXED_COLUMNS)
    for key in NUMERIC_KEYWORDS:
        column = find_column(df, key)
        if column is not None:
            if column not in df or not pd.api.types.is_numeric_dtype(df[column]):
                raise ValueError(f"Kolom '{column}' untuk '{key}' harus ada dan berisi angka.")
            cols[key] = column
        elif key not in OPTIONAL_NUMERIC:
            raise ValueError(f"Kolom numerik '{key}' tidak ditemukan. Periksa header CSV atau COLUMN_OVERRIDES.")

    used = df[list(dict.fromkeys(cols.values()))]
    missing = used.columns[used.isna().any()]
    if len(missing):
        raise ValueError(f"Ada nilai kosong di kolom: {', '.join(missing)}")
    for column, values in used.select_dtypes(include="number").items():
        if not values.map(math.isfinite).all():
            raise ValueError(f"Kolom '{column}' memuat angka yang tidak berhingga.")

    ids = df[cols["order_id"]].astype("string").str.strip()
    if ids.eq("").any() or ids.duplicated().any():
        raise ValueError("order_id harus terisi dan unik.")
    local_names = ids.map(slug)
    if local_names.eq("").any() or local_names.duplicated().any():
        raise ValueError("Ada order_id yang kosong atau bertabrakan setelah diubah menjadi IRI.")
    df[cols["order_id"]] = ids

    for key, categories in maps.items():
        unknown = sorted({str(value) for value in df[cols[key]].unique() if norm(value) not in categories})
        if unknown:
            raise ValueError(f"Kategori '{cols[key]}' belum dipetakan ke skema: {', '.join(unknown)}")
    return df, cols


def add_derived(df: pd.DataFrame, cols: dict[str, str]) -> None:
    fee = df[cols["delivery_fee"]]
    distance = df[cols["distance"]]
    if "fee_ratio" in cols:
        df["_fee_ratio"] = df[cols["fee_ratio"]]
    else:
        denominator = df[cols[FEE_RATIO_DENOMINATOR]]
        df["_fee_ratio"] = (fee / denominator.where(denominator > 0)).fillna(0.0)

    if "speed" in cols:
        df["_speed_kmh"] = df[cols["speed"]].where(distance > 0)
    else:
        time = df[cols.get("delivery_time", cols["fulfillment"])]
        df["_speed_kmh"] = (distance / (time.where(time > 0) / 60)).where(distance > 0)


DATA_PROPS = [  # (kunci kolom, data property)
    ("order_value", "orderValueUsd"), ("discount", "discountUsd"),
    ("delivery_fee", "deliveryFeeUsd"), ("distance", "deliveryDistanceKm"),
    ("fulfillment", "totalFulfillmentMin"), ("rating", "customerRating"),
    ("margin", "restaurantNetMarginUsd"), ("confidence", "confidenceScore"),
]
OBJ_PROPS = [("city", "hasCity"), ("cuisine", "hasCuisine"), ("channel", "hasChannel"),
             ("weather", "hasWeather"), ("tier", "hasSatisfactionTier")]


def order_facts(row: pd.Series, cols: dict[str, str], maps: dict[str, dict[str, str]]) -> tuple[str, list[tuple[str, str, str]]]:
    oid = str(row[cols["order_id"]]).strip()
    subj = "order_" + slug(oid)
    facts = [("orderId", oid, "string")]
    for key, prop in OBJ_PROPS:
        facts.append((prop, maps[key][norm(row[cols[key]])], "iri"))
    for key, prop in DATA_PROPS:
        facts.append((prop, dec(row[cols[key]]), "decimal"))
    facts.append(("deliveryFeeRatio", dec(row["_fee_ratio"]), "decimal"))
    if pd.notna(row["_speed_kmh"]):  # hanya pesanan berjarak > 0
        facts.append(("deliverySpeedKmh", dec(row["_speed_kmh"]), "decimal"))
    facts.append(("marketRationale", str(row[cols["rationale"]]), "string"))
    return subj, facts


def write_abox(
    path: Path, schema: str, df: pd.DataFrame, cols: dict[str, str], maps: dict[str, dict[str, str]]
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    output = NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False)
    temp_path = Path(output.name)
    try:
        with output:
            output.write(schema.rstrip() + "\n\n")
            output.write("# Individu pesanan dari dataset CSV\n")
            output.write(f"@prefix fd: <{FD}> .\n")
            output.write("@prefix owl: <http://www.w3.org/2002/07/owl#> .\n")
            output.write("@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .\n\n")

            for _, row in df.iterrows():
                subject, facts = order_facts(row, cols, maps)
                predicates = ["a owl:NamedIndividual, fd:Order"]
                for predicate, value, kind in facts:
                    if kind == "iri":
                        value = f"fd:{value}"
                    elif kind == "decimal":
                        value = f'"{value}"^^xsd:decimal'
                    else:
                        value = json.dumps(value, ensure_ascii=False)
                    predicates.append(f"fd:{predicate} {value}")
                output.write(f"fd:{subject} " + " ;\n    ".join(predicates) + " .\n\n")

        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Gabungkan skema Turtle dan pesanan dari CSV.")
    parser.add_argument("--csv", type=Path, default=PROJECT_ROOT / "data" / "dataset.csv")
    parser.add_argument("--tbox", type=Path, default=PROJECT_ROOT / "ontology" / "tbox_schema.ttl")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "ontology" / "abox.ttl")
    args = parser.parse_args()

    try:
        for input_path in (args.csv, args.tbox):
            if args.out.resolve() == input_path.resolve():
                raise ValueError("Lokasi keluaran harus berbeda dari lokasi CSV dan skema.")
        schema = args.tbox.read_text(encoding="utf-8-sig")
        if not schema.strip():
            raise ValueError(f"Skema Turtle kosong: {args.tbox}")
        maps = build_category_maps()
        df, cols = load_and_validate(args.csv, maps)
        add_derived(df, cols)
        write_abox(args.out, schema, df, cols, maps)
    except (OSError, ValueError, ArithmeticError) as exc:
        parser.exit(1, f"Gagal membuat ABox: {exc}\n")

    print(f"Selesai: {len(df)} individu Order ditulis ke {args.out.resolve()}.")


if __name__ == "__main__":
    main()
