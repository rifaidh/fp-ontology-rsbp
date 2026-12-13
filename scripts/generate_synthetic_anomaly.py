"""Generate synthetic DataAnomalyOrder dataset (CSV) and corresponding ABox (.ttl) files.

Targets SWRL Rule4a_DataAnomaly_Distance and Rule4b_DataAnomaly_Fee in ontology/tbox_schema.ttl:
  - Rule4a: Order(?o) ^ hasChannel(?o, ?c) ^ OnSiteChannel(?c) ^ deliveryDistanceKm(?o, ?d) ^ (?d > 0)
  - Rule4b: Order(?o) ^ hasChannel(?o, ?c) ^ OnSiteChannel(?c) ^ deliveryFeeUsd(?o, ?f) ^ (?f > 0)

Outputs (without overwriting original data/dataset.csv or ontology/abox.ttl):
  - data/dataset_anomaly_synthetic.csv   (30 DataAnomalyOrder + 10 normal negative controls)
  - data/dataset_with_anomaly.csv        (original 8,000 rows + 40 synthetic rows)
  - ontology/abox_anomaly_test.ttl       (TBox + 40 synthetic individuals for fast Protege testing)
  - ontology/abox_with_anomaly.ttl       (TBox + 8,040 individuals for full-scale testing)
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from tempfile import NamedTemporaryFile


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FD = "http://rsbp.its.ac.id/ontology/food-delivery#"

CSV_COLUMNS = [
    "order_id",
    "metro_city",
    "cuisine_category",
    "order_channel",
    "order_value_usd",
    "discount_applied_usd",
    "delivery_distance_km",
    "estimated_prep_time_min",
    "actual_delivery_time_min",
    "delivery_fee_usd",
    "customer_rating",
    "restaurant_price_tier",
    "is_peak_hour",
    "weather_condition",
    "net_effective_order_price",
    "discount_percentage",
    "delivery_speed_km_per_hr",
    "total_fulfillment_time_min",
    "delivery_fee_ratio",
    "customer_spending_tier",
    "logistics_friction_index",
    "estimated_restaurant_net_margin_usd",
    "customer_satisfaction_tier",
    "primary_satisfaction_driver",
    "cot_market_dynamics_rationale",
    "confidence_score",
]

CHANNELS = {
    "Online Delivery App": "OnlineDeliveryApp",
    "Dine-In POS": "DineInPOS",
    "Takeaway / Pickup": "TakeawayPickup",
}
WEATHERS = {
    "Clear": "Clear",
    "Cloudy / Fog": "CloudyFog",
    "Rainy": "Rainy",
    "Heavy Rain / Storm": "HeavyRainStorm",
}
CITIES = [
    "New York", "Tokyo", "Jakarta", "London", "Singapore", "Paris",
    "Sydney", "Berlin", "Sao Paulo", "Seoul", "Mumbai", "Toronto",
]
CUISINES = [
    "Burgers & Fast Food",
    "Japanese & Sushi",
    "Italian & Pizza",
    "Indonesian & Asian Street Food",
    "Healthy & Bowls",
    "Indian & Curries",
    "Mexican & Tacos",
]
TIERS = [
    "Delighted-5Star",
    "Satisfied-4Star",
    "Neutral-Tolerant-3Star",
    "Dissatisfied-ChurRisk-1to2Star",
]
PRICE_TIERS = ["$ Budget", "$$ Moderate", "$$$ Premium / Fine Dining"]

TIER_DESCRIPTIONS = {
    "Delighted-5Star": "pengantaran cepat dan hangat, kepuasan optimal dengan rating sempurna 5.0",
    "Satisfied-4Star": "latensi pemenuhan dalam batas wajar, kualitas makanan terjaga dengan rating 4.0-4.5",
    "Neutral-Tolerant-3Star": "terdapat toleransi waktu tunggu atau beban ongkos kirim moderat dengan rating 3.0-3.5",
    "Dissatisfied-ChurRisk-1to2Star": "keterlambatan pengantaran parah atau friksi tarif tinggi yang memicu risiko churn dengan rating 1.0-2.5",
}

DRIVER_DESCRIPTIONS = {
    "Rapid-Fulfillment": "kecepatan pengantaran kilat yang melampaui ekspektasi konsumen",
    "High-Value-Discounting": "potongan harga promosi agresif yang meningkatkan perceived value pesanan",
    "Overpriced-Delivery-Fee": "rasio ongkir tinggi terhadap nilai pesanan yang membebani total tagihan",
    "Quality-Food-Packaging": "kemasan makanan rapi, higienis, dan isolasi suhu optimal",
    "Weather-Induced-Delay": "hambatan cuaca ekstrem yang memperlambat mobilitas kurir di jalan",
}


def slug(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z]+", "_", str(text)).strip("_")


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().lower()


def dec(x: float | str) -> str:
    d = Decimal(str(float(x))).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP).normalize()
    s = format(d, "f")
    return s if "." in s else s + ".0"


def build_category_maps() -> dict[str, dict[str, str]]:
    return {
        "order_channel": {norm(k): v for k, v in CHANNELS.items()},
        "weather_condition": {norm(k): v for k, v in WEATHERS.items()},
        "metro_city": {norm(v): "city_" + slug(v) for v in CITIES},
        "cuisine_category": {norm(v): "cuisine_" + slug(v) for v in CUISINES},
        "customer_satisfaction_tier": {norm(v): "tier_" + slug(v) for v in TIERS},
    }


def satisfaction_tier_for_rating(rating: float) -> str:
    if rating >= 5.0:
        return "Delighted-5Star"
    if rating >= 4.0:
        return "Satisfied-4Star"
    if rating >= 3.0:
        return "Neutral-Tolerant-3Star"
    return "Dissatisfied-ChurRisk-1to2Star"


def spending_tier_for_order(order_value: float, discount_pct: float) -> str:
    if discount_pct >= 25.0:
        return "Occasional-Promo-Seeker"
    if order_value >= 60.0:
        return "High-Roller-Gourmet"
    if order_value >= 25.0:
        return "Mid-Tier-Regular"
    return "Budget-Saver"


def price_tier_for_value(order_value: float) -> str:
    if order_value >= 48.0:
        return "$$$ Premium / Fine Dining"
    if order_value >= 18.0:
        return "$$ Moderate"
    return "$ Budget"


def pick_driver(fee_ratio: float, discount_pct: float, channel: str, weather: str, fulfillment: float) -> str:
    if fee_ratio >= 0.25:
        return "Overpriced-Delivery-Fee"
    if discount_pct >= 20.0:
        return "High-Value-Discounting"
    if weather in ("Rainy", "Heavy Rain / Storm") and fulfillment >= 35.0:
        return "Weather-Induced-Delay"
    if channel == "Dine-In POS":
        return "Quality-Food-Packaging"
    return "Rapid-Fulfillment"


def build_rationale(row: dict[str, object]) -> str:
    peak_txt = "jam sibuk" if row["is_peak_hour"] else "jam normal"
    tier = str(row["customer_satisfaction_tier"])
    driver = str(row["primary_satisfaction_driver"])
    return (
        f"Pesanan '{row['order_id']}' di metropolis '{row['metro_city']}' "
        f"(kuliner: '{row['cuisine_category']}', kanal: '{row['order_channel']}', "
        f"cuaca: '{row['weather_condition']}', {peak_txt}) mencatat nilai bruto "
        f"${row['order_value_usd']:.2f} (diskon ${row['discount_applied_usd']:.2f} "
        f"[{row['discount_percentage']:.1f}%], ongkir ${row['delivery_fee_usd']:.2f}, "
        f"tagihan bersih ${row['net_effective_order_price']:.2f}). Total waktu pemenuhan "
        f"adalah {row['total_fulfillment_time_min']:.1f} menit (persiapan dapur "
        f"{float(row['estimated_prep_time_min']):.1f}m, perjalanan kurir "
        f"{row['actual_delivery_time_min']:.1f}m pada jarak {row['delivery_distance_km']:.1f}km "
        f"dengan kecepatan {row['delivery_speed_km_per_hr']:.1f} km/jam). Dengan indeks friksi "
        f"logistik {row['logistics_friction_index']:.2f}/10 dan estimasi margin bersih restoran "
        f"${row['estimated_restaurant_net_margin_usd']:.2f} ({row['customer_spending_tier']}), "
        f"evaluasi kepuasan pelanggan diklasifikasikan ke dalam '{tier}' "
        f"({TIER_DESCRIPTIONS[tier]}), didorong oleh faktor utama '{driver}' "
        f"({DRIVER_DESCRIPTIONS[driver]}), merefleksikan elastisitas harga dan kepuasan layanan "
        f"pesan-antar pangan modern."
    )


def make_row(
    rng: random.Random,
    *,
    order_id: str,
    city: str,
    cuisine: str,
    channel: str,
    weather: str,
    distance_km: float,
    delivery_time_min: float,
    delivery_fee_usd: float,
    prep_time_min: int,
    order_value_usd: float,
    discount_usd: float,
    rating: float,
    is_peak_hour: bool,
) -> dict[str, object]:
    order_value_usd = round(order_value_usd, 2)
    discount_usd = round(min(discount_usd, order_value_usd * 0.30), 2)
    delivery_fee_usd = round(delivery_fee_usd, 2)
    distance_km = round(distance_km, 1)
    delivery_time_min = round(delivery_time_min, 1)

    net_price = round(order_value_usd - discount_usd + delivery_fee_usd, 2)
    discount_pct = round((discount_usd / order_value_usd) * 100.0, 2) if order_value_usd > 0 else 0.0
    speed_kmh = round(distance_km / (delivery_time_min / 60.0), 2) if (distance_km > 0 and delivery_time_min > 0) else 0.0
    total_fulfillment = round(float(prep_time_min) + delivery_time_min, 1)
    fee_ratio = round(delivery_fee_usd / order_value_usd, 4) if order_value_usd > 0 else 0.0

    # Friction index consistent with dataset.csv range (0.20 - 8.92)
    weather_friction = {"Clear": 0.2, "Cloudy / Fog": 1.0, "Rainy": 2.4, "Heavy Rain / Storm": 3.8}[weather]
    friction = round(
        min(8.5, max(0.2, weather_friction + (1.2 if is_peak_hour else 0.0) + distance_km * 0.18 + fee_ratio * 1.4)),
        2,
    )

    # Positive restaurant net margin to avoid accidentally triggering Rule2_BleedingMargin
    margin_rate = rng.uniform(0.32, 0.46) if channel != "Online Delivery App" else rng.uniform(0.24, 0.36)
    net_margin = round(max(1.25, (order_value_usd - discount_usd * 0.5) * margin_rate), 2)

    spending_tier = spending_tier_for_order(order_value_usd, discount_pct)
    price_tier = price_tier_for_value(order_value_usd)
    sat_tier = satisfaction_tier_for_rating(rating)
    driver = pick_driver(fee_ratio, discount_pct, channel, weather, total_fulfillment)
    confidence = round(rng.uniform(0.965, 0.989), 3)

    row: dict[str, object] = {
        "order_id": order_id,
        "metro_city": city,
        "cuisine_category": cuisine,
        "order_channel": channel,
        "order_value_usd": order_value_usd,
        "discount_applied_usd": discount_usd,
        "delivery_distance_km": distance_km,
        "estimated_prep_time_min": prep_time_min,
        "actual_delivery_time_min": delivery_time_min,
        "delivery_fee_usd": delivery_fee_usd,
        "customer_rating": rating,
        "restaurant_price_tier": price_tier,
        "is_peak_hour": is_peak_hour,
        "weather_condition": weather,
        "net_effective_order_price": net_price,
        "discount_percentage": discount_pct,
        "delivery_speed_km_per_hr": speed_kmh,
        "total_fulfillment_time_min": total_fulfillment,
        "delivery_fee_ratio": fee_ratio,
        "customer_spending_tier": spending_tier,
        "logistics_friction_index": friction,
        "estimated_restaurant_net_margin_usd": net_margin,
        "customer_satisfaction_tier": sat_tier,
        "primary_satisfaction_driver": driver,
        "cot_market_dynamics_rationale": "",
        "confidence_score": confidence,
    }
    row["cot_market_dynamics_rationale"] = build_rationale(row)
    return row


def generate_synthetic_rows(seed: int = 42) -> list[dict[str, object]]:
    """Generate 40 deterministic synthetic rows:
      - 10 Rule4a only (OnSiteChannel with delivery_distance_km > 0, delivery_fee_usd == 0)
      - 10 Rule4b only (OnSiteChannel with delivery_distance_km == 0, delivery_fee_usd > 0)
      - 10 Rule4a + Rule4b (OnSiteChannel with delivery_distance_km > 0 AND delivery_fee_usd > 0)
      - 10 Normal negative controls (3 Dine-In POS, 3 Takeaway/Pickup, 4 Online Delivery App)
    """
    rng = random.Random(seed)
    rows: list[dict[str, object]] = []
    weathers_all = list(WEATHERS.keys())
    onsite_channels = ["Dine-In POS", "Takeaway / Pickup"]

    idx = 0

    # 1. Rule4a ONLY (10 rows: 5 Dine-In POS, 5 Takeaway / Pickup)
    #    - 5 rows simulate pure GPS/distance glitch (actual_delivery_time_min == 0.0, dist <= 4.8 km)
    #    - 5 rows simulate leaked courier telemetry (actual_delivery_time_min > 0, speed >= 13 km/h)
    r4a_specs = [
        # (dist_km, deliv_min, weather_override_or_None)
        (0.6, 0.0, "Clear"),
        (1.4, 0.0, "Cloudy / Fog"),
        (2.8, 0.0, "Rainy"),
        (3.9, 0.0, "Heavy Rain / Storm"),
        (4.7, 0.0, "Clear"),
        (2.1, 9.0, "Cloudy / Fog"),
        (4.5, 14.0, "Rainy"),
        (6.4, 18.0, "Heavy Rain / Storm"),  # speed = 21.33 km/h (>= 10, so Rule3 does NOT fire)
        (8.2, 22.0, "Rainy"),               # speed = 22.36 km/h (>= 10, so Rule3 does NOT fire)
        (10.5, 25.0, "Clear"),              # speed = 25.20 km/h
    ]
    for i, (dist_km, deliv_min, weather) in enumerate(r4a_specs, start=1):
        channel = onsite_channels[(i - 1) % 2]
        city = CITIES[idx % len(CITIES)]
        cuisine = CUISINES[idx % len(CUISINES)]
        ov = rng.uniform(11.0, 72.0)
        disc = rng.uniform(0.0, ov * 0.22) if i % 2 == 0 else 0.0
        prep = rng.randint(8, 18)  # keeps total_fulfillment <= 43
        rating = rng.choice([3.5, 4.0, 4.5, 5.0])
        rows.append(
            make_row(
                rng,
                order_id=f"syn_anom_dist_{i:03d}",
                city=city,
                cuisine=cuisine,
                channel=channel,
                weather=weather,
                distance_km=dist_km,
                delivery_time_min=deliv_min,
                delivery_fee_usd=0.0,
                prep_time_min=prep,
                order_value_usd=ov,
                discount_usd=disc,
                rating=rating,
                is_peak_hour=(i % 2 == 1),
            )
        )
        idx += 1

    # 2. Rule4b ONLY (10 rows: 5 Dine-In POS, 5 Takeaway / Pickup)
    #    delivery_distance_km == 0.0, delivery_fee_usd > 0.0 (erroneous POS/app delivery surcharge)
    r4b_fees = [0.75, 1.50, 2.25, 2.99, 3.50, 4.20, 5.10, 6.45, 7.80, 8.95]
    for i, fee in enumerate(r4b_fees, start=1):
        channel = onsite_channels[(i - 1) % 2]
        city = CITIES[idx % len(CITIES)]
        cuisine = CUISINES[idx % len(CUISINES)]
        weather = weathers_all[idx % len(weathers_all)]
        ov = rng.uniform(14.0, 85.0)
        disc = rng.uniform(0.0, ov * 0.25) if i % 3 == 0 else 0.0
        prep = rng.randint(8, 28)  # total_fulfillment <= 28 (never triggers Rule1 / Rule1Loose)
        rating = rng.choice([2.5, 3.0, 3.5, 4.0, 4.5])
        rows.append(
            make_row(
                rng,
                order_id=f"syn_anom_fee_{i:03d}",
                city=city,
                cuisine=cuisine,
                channel=channel,
                weather=weather,
                distance_km=0.0,
                delivery_time_min=0.0,
                delivery_fee_usd=fee,
                prep_time_min=prep,
                order_value_usd=ov,
                discount_usd=disc,
                rating=rating,
                is_peak_hour=(i % 2 == 0),
            )
        )
        idx += 1

    # 3. Rule4a + Rule4b BOTH (10 rows: 5 Dine-In POS, 5 Takeaway / Pickup)
    #    Simulates delivery orders misclassified as OnSiteChannel (both dist > 0 and fee > 0)
    r4both_specs = [
        # (dist_km, deliv_min, fee_usd)
        (0.9, 8.0, 2.15),
        (1.6, 9.5, 2.60),
        (2.4, 11.0, 3.25),
        (3.3, 13.0, 3.80),
        (4.2, 15.0, 4.45),
        (5.6, 17.0, 5.20),   # speed = 19.76 km/h (>= 10)
        (6.8, 19.5, 6.10),   # speed = 20.92 km/h (>= 10)
        (7.9, 21.0, 6.95),   # speed = 22.57 km/h (>= 10)
        (9.4, 23.0, 7.85),   # speed = 24.52 km/h (>= 10)
        (11.2, 25.0, 8.90),  # speed = 26.88 km/h (>= 10)
    ]
    for i, (dist_km, deliv_min, fee) in enumerate(r4both_specs, start=1):
        channel = onsite_channels[(i - 1) % 2]
        city = CITIES[idx % len(CITIES)]
        cuisine = CUISINES[idx % len(CUISINES)]
        weather = weathers_all[idx % len(weathers_all)]
        ov = rng.uniform(16.0, 92.0)
        disc = rng.uniform(1.0, ov * 0.24) if i % 2 == 1 else 0.0
        prep = rng.randint(8, 18)  # total_fulfillment <= 43 (never triggers Rule1 / Rule1Loose)
        rating = rng.choice([3.5, 4.0, 4.5, 5.0])
        rows.append(
            make_row(
                rng,
                order_id=f"syn_anom_both_{i:03d}",
                city=city,
                cuisine=cuisine,
                channel=channel,
                weather=weather,
                distance_km=dist_km,
                delivery_time_min=deliv_min,
                delivery_fee_usd=fee,
                prep_time_min=prep,
                order_value_usd=ov,
                discount_usd=disc,
                rating=rating,
                is_peak_hour=(i % 2 == 1),
            )
        )
        idx += 1

    # 4. Normal Negative Controls (10 rows: 3 Dine-In POS, 3 Takeaway/Pickup, 4 Online Delivery App)
    #    Guaranteed NOT to trigger ANY SWRL rule (Rule1, Rule1Loose, Rule2, Rule3, Rule4a, Rule4b).
    ctrl_specs = [
        ("Dine-In POS", 0.0, 0.0, 0.0),
        ("Dine-In POS", 0.0, 0.0, 0.0),
        ("Dine-In POS", 0.0, 0.0, 0.0),
        ("Takeaway / Pickup", 0.0, 0.0, 0.0),
        ("Takeaway / Pickup", 0.0, 0.0, 0.0),
        ("Takeaway / Pickup", 0.0, 0.0, 0.0),
        ("Online Delivery App", 1.8, 9.0, 2.50),
        ("Online Delivery App", 3.6, 13.0, 3.75),
        ("Online Delivery App", 6.2, 18.0, 5.10),   # speed = 20.67 km/h (>= 10)
        ("Online Delivery App", 8.5, 22.0, 6.40),   # speed = 23.18 km/h (>= 10)
    ]
    for i, (channel, dist_km, deliv_min, fee) in enumerate(ctrl_specs, start=1):
        city = CITIES[idx % len(CITIES)]
        cuisine = CUISINES[idx % len(CUISINES)]
        weather = weathers_all[idx % len(weathers_all)]
        ov = rng.uniform(18.0, 78.0)
        disc = rng.uniform(0.0, ov * 0.20) if i % 2 == 0 else 0.0
        prep = rng.randint(10, 18)  # total_fulfillment <= 40
        rating = rng.choice([4.0, 4.5, 5.0])
        rows.append(
            make_row(
                rng,
                order_id=f"syn_ctrl_norm_{i:03d}",
                city=city,
                cuisine=cuisine,
                channel=channel,
                weather=weather,
                distance_km=dist_km,
                delivery_time_min=deliv_min,
                delivery_fee_usd=fee,
                prep_time_min=prep,
                order_value_usd=ov,
                discount_usd=disc,
                rating=rating,
                is_peak_hour=(i % 2 == 0),
            )
        )
        idx += 1

    return rows


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def evaluate_rules(rows: list[dict[str, object]]) -> dict[str, int]:
    counts = {
        "total": len(rows),
        "Rule1_ChurnRisk": 0,
        "Rule1_ChurnRiskLoose": 0,
        "Rule2_BleedingMargin": 0,
        "Rule3_LogisticsBottleneck": 0,
        "Rule4a_DataAnomaly_Distance": 0,
        "Rule4b_DataAnomaly_Fee": 0,
        "Rule4_Both": 0,
        "DataAnomalyOrder_Total": 0,
    }
    for r in rows:
        ch = str(r["order_channel"])
        onsite = ch in ("Dine-In POS", "Takeaway / Pickup")
        dist = float(r["delivery_distance_km"])
        fee = float(r["delivery_fee_usd"])
        ful = float(r["total_fulfillment_time_min"])
        ratio = float(r["delivery_fee_ratio"])
        rat = float(r["customer_rating"])
        margin = float(r["estimated_restaurant_net_margin_usd"])
        w = str(r["weather_condition"])
        spd = float(r["delivery_speed_km_per_hr"])

        if ful > 45 and ratio > 0.5 and rat <= 2.5:
            counts["Rule1_ChurnRisk"] += 1
        if ful > 45 and ratio > 0.3 and rat <= 3.0:
            counts["Rule1_ChurnRiskLoose"] += 1
        if ch == "Online Delivery App" and margin <= 0:
            counts["Rule2_BleedingMargin"] += 1
        if w in ("Rainy", "Heavy Rain / Storm") and dist > 5 and spd < 10:
            counts["Rule3_LogisticsBottleneck"] += 1
        r4a = onsite and dist > 0
        r4b = onsite and fee > 0
        if r4a:
            counts["Rule4a_DataAnomaly_Distance"] += 1
        if r4b:
            counts["Rule4b_DataAnomaly_Fee"] += 1
        if r4a and r4b:
            counts["Rule4_Both"] += 1
        if r4a or r4b:
            counts["DataAnomalyOrder_Total"] += 1
    return counts


def write_abox_from_csv(csv_path: Path, tbox_path: Path, out_path: Path) -> int:
    """Serialize CSV rows + TBox to Turtle ABox identically to scripts/generate_abox.py."""
    schema = tbox_path.read_text(encoding="utf-8-sig")
    maps = build_category_maps()

    with csv_path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    # Validate uniqueness & finite numbers
    seen_ids: set[str] = set()
    seen_slugs: set[str] = set()
    for r in rows:
        oid = r["order_id"].strip()
        s = slug(oid)
        if not oid or oid in seen_ids or not s or s in seen_slugs:
            raise ValueError(f"Duplicate or invalid order_id: {oid!r}")
        seen_ids.add(oid)
        seen_slugs.add(s)
        for col in (
            "order_value_usd", "discount_applied_usd", "delivery_fee_usd",
            "delivery_distance_km", "total_fulfillment_time_min", "customer_rating",
            "estimated_restaurant_net_margin_usd", "confidence_score",
            "delivery_fee_ratio", "delivery_speed_km_per_hr",
        ):
            val = float(r[col])
            if not math.isfinite(val):
                raise ValueError(f"Non-finite numeric value in {col} for {oid}")

    obj_props = [
        ("metro_city", "hasCity"),
        ("cuisine_category", "hasCuisine"),
        ("order_channel", "hasChannel"),
        ("weather_condition", "hasWeather"),
        ("customer_satisfaction_tier", "hasSatisfactionTier"),
    ]
    data_props = [
        ("order_value_usd", "orderValueUsd"),
        ("discount_applied_usd", "discountUsd"),
        ("delivery_fee_usd", "deliveryFeeUsd"),
        ("delivery_distance_km", "deliveryDistanceKm"),
        ("total_fulfillment_time_min", "totalFulfillmentMin"),
        ("customer_rating", "customerRating"),
        ("estimated_restaurant_net_margin_usd", "restaurantNetMarginUsd"),
        ("confidence_score", "confidenceScore"),
    ]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=out_path.parent, delete=False)
    tmp_path = Path(tmp.name)
    try:
        with tmp:
            tmp.write(schema.rstrip() + "\n\n")
            tmp.write("# Individu pesanan dari dataset CSV\n")
            tmp.write(f"@prefix fd: <{FD}> .\n")
            tmp.write("@prefix owl: <http://www.w3.org/2002/07/owl#> .\n")
            tmp.write("@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .\n\n")

            for r in rows:
                oid = r["order_id"].strip()
                subj = "order_" + slug(oid)
                predicates = [
                    "a owl:NamedIndividual, fd:Order",
                    f"fd:orderId {json.dumps(oid, ensure_ascii=False)}",
                ]
                for col, prop in obj_props:
                    iri = maps[col][norm(r[col])]
                    predicates.append(f"fd:{prop} fd:{iri}")
                for col, prop in data_props:
                    predicates.append(f'fd:{prop} "{dec(r[col])}"^^xsd:decimal')
                predicates.append(f'fd:deliveryFeeRatio "{dec(r["delivery_fee_ratio"])}"^^xsd:decimal')
                if float(r["delivery_distance_km"]) > 0:
                    predicates.append(f'fd:deliverySpeedKmh "{dec(r["delivery_speed_km_per_hr"])}"^^xsd:decimal')
                predicates.append(
                    f"fd:marketRationale {json.dumps(str(r['cot_market_dynamics_rationale']), ensure_ascii=False)}"
                )
                tmp.write(f"fd:{subj} " + " ;\n    ".join(predicates) + " .\n\n")
        tmp_path.replace(out_path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic DataAnomalyOrder CSV & ABox files.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--orig-csv", type=Path, default=PROJECT_ROOT / "data" / "dataset.csv")
    parser.add_argument("--tbox", type=Path, default=PROJECT_ROOT / "ontology" / "tbox_schema.ttl")
    parser.add_argument("--synth-csv", type=Path, default=PROJECT_ROOT / "data" / "dataset_anomaly_synthetic.csv")
    parser.add_argument("--merged-csv", type=Path, default=PROJECT_ROOT / "data" / "dataset_with_anomaly.csv")
    parser.add_argument("--synth-abox", type=Path, default=PROJECT_ROOT / "ontology" / "abox_anomaly_test.ttl")
    parser.add_argument("--merged-abox", type=Path, default=PROJECT_ROOT / "ontology" / "abox_with_anomaly.ttl")
    args = parser.parse_args()

    synth_rows = generate_synthetic_rows(seed=args.seed)
    write_csv(args.synth_csv, synth_rows)

    with args.orig_csv.open("r", encoding="utf-8", newline="") as f:
        orig_rows = list(csv.DictReader(f))
    merged_rows = orig_rows + synth_rows
    write_csv(args.merged_csv, merged_rows)

    n_synth = write_abox_from_csv(args.synth_csv, args.tbox, args.synth_abox)
    n_merged = write_abox_from_csv(args.merged_csv, args.tbox, args.merged_abox)

    print("=== Synthetic Dataset Summary ===")
    for k, v in evaluate_rules(synth_rows).items():
        print(f"  {k}: {v}")
    print(f"Written CSV : {args.synth_csv} ({len(synth_rows)} rows)")
    print(f"Written ABox: {args.synth_abox} ({n_synth} individuals)")

    print("\n=== Merged Dataset Summary ===")
    for k, v in evaluate_rules(merged_rows).items():
        print(f"  {k}: {v}")
    print(f"Written CSV : {args.merged_csv} ({len(merged_rows)} rows)")
    print(f"Written ABox: {args.merged_abox} ({n_merged} individuals)")


if __name__ == "__main__":
    main()
