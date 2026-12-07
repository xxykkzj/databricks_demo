# Databricks notebook source
# DBTITLE 1,Torrens Gulf Water mock data generator
# MAGIC %md
# MAGIC # Torrens Gulf Water — mock data generator
# MAGIC
# MAGIC Regenerates the 22 synthetic water-utility tables in `workspace.water_utilities` plus the 56 demo PDFs in the raw volume, with the demo's planted signals: the DMA-ADS-007 leak (alert from 2025-07-04), 76 low-chlorine cases, 43 major breaks (incl. WM028204-20260501), 53 storm overflow events (incl. WWTP-GLE:2025-09-27), and a length-unbiased break-risk distribution. Data window 2025-01-01 → 2026-11-12 (681 days). All randomness is hash-seeded, so re-runs are deterministic.

# COMMAND ----------



# COMMAND ----------

# DBTITLE 1,Config and helpers
# Configuration and deterministic helpers
CATALOG = "workspace"
SRC = f"{CATALOG}.water_utilities"
START, END = "2025-01-01", "2026-11-12"  # 681 days
N_DAYS = 681
LEAK_DMA, LEAK_ONSET, LEAK_ALERT = "DMA-ADS-007", "2025-06-23", "2025-07-04"


def h(expr: str, salt: str, n: int) -> str:
    """Deterministic SQL int in [0, n): hash of (key, salt)."""
    return f"pmod(abs(hash(concat_ws('|', CAST({expr} AS STRING), '{salt}'))), {n})"


def hf(expr: str, salt: str) -> str:
    """Deterministic SQL float in [0, 1)."""
    return f"({h(expr, salt, 10_000_000)}/10000000.0)"


def pick(expr: str, salt: str, items) -> str:
    """Deterministic SQL element from a Python list."""
    arr = "array(" + ", ".join(f"'{i}'" for i in items) + ")"
    return f"element_at({arr}, {h(expr, salt, len(items))} + 1)"


def save(df, table: str):
    df.write.mode("overwrite").saveAsTable(f"{SRC}.{table}")
    n = spark.table(f"{SRC}.{table}").count()
    print(f"{table:24s} {n:>10,} rows")
    return n


import hashlib


def prng(*keys, n=None):
    """Deterministic Python float in [0,1) or int in [0,n) from sha256."""
    v = int.from_bytes(hashlib.sha256("|".join(map(str, keys)).encode()).digest()[:8], "big")
    return (v % n) if n is not None else v / 2**64


print("config ok")

# COMMAND ----------

# DBTITLE 1,Reference tables and DMAs
# Reference tables: regions, plants, storages, pump stations, DMAs (240)
from pyspark.sql import types as T

regions = [
    ("ADN", "Adelaide North", "metropolitan"),
    ("ADS", "Adelaide South", "metropolitan"),
    ("BMN", "Barossa and Mid North", "regional"),
    ("EYY", "Eyre and Yorke", "regional"),
    ("HIL", "Adelaide Hills", "regional"),
    ("MRR", "Murray River Region", "regional"),
]
save(spark.createDataFrame(regions, "region_id STRING, region_name STRING, region_type STRING"), "service_regions")

plants = [
    ("WTP-HPV", "Hope Valley Water Treatment Plant", "water treatment", "ADN"),
    ("WTP-HAP", "Happy Valley Water Treatment Plant", "water treatment", "ADS"),
    ("WTP-NUR", "Nuriootpa Water Treatment Plant", "water treatment", "BMN"),
    ("WTP-MGD", "Morgan Water Treatment Plant", "water treatment", "MRR"),
    ("ADP-PSV", "Port Stanvac Desalination Plant", "seawater desalination", "ADS"),
    ("WWTP-GLE", "Glenelg Wastewater Treatment Plant", "wastewater treatment", "ADS"),
    ("WWTP-BOL", "Bolivar Wastewater Treatment Plant", "wastewater treatment", "ADN"),
    ("WWTP-CPT", "Christies Beach Wastewater Treatment Plant", "wastewater treatment", "ADS"),
    ("WWTP-BRN", "Bridgewater Wastewater Treatment Plant", "wastewater treatment", "HIL"),
]
save(spark.createDataFrame(plants, "plant_id STRING, plant_name STRING, plant_kind STRING, region_id STRING"), "treatment_plants")

storages = [
    ("STO-001", "Happy Valley Reservoir", "urban reservoir", "ADS", 46000.0),
    ("STO-002", "Hope Valley Reservoir", "urban reservoir", "ADN", 38000.0),
    ("STO-003", "Myponga Reservoir", "urban reservoir", "ADS", 25600.0),
    ("STO-004", "Kangaroo Creek Reservoir", "urban reservoir", "ADN", 21000.0),
    ("STO-005", "Mount Bold Reservoir", "bulk storage", "ADS", 46200.0),
    ("STO-006", "South Para Reservoir", "bulk storage", "BMN", 35600.0),
    ("STO-007", "Millbrook Reservoir", "bulk storage", "ADN", 16500.0),
    ("STO-008", "Barossa Reservoir", "bulk storage", "BMN", 8300.0),
    ("STO-009", "Little Para Reservoir", "bulk storage", "ADN", 6700.0),
    ("STO-010", "Warren Reservoir", "bulk storage", "MRR", 5400.0),
]
save(spark.createDataFrame(storages, "storage_id STRING, storage_name STRING, storage_kind STRING, region_id STRING, capacity_ml DOUBLE"), "storages")

pump_stations = [
    ("PST-001", "Mannum Pumping Station No.1", "MA-1", "Mannum to Adelaide Pipeline", "ADN"),
    ("PST-002", "Mannum Pumping Station No.2", "MA-2", "Mannum to Adelaide Pipeline", "ADN"),
    ("PST-003", "Murray Bridge Pumping Station", "MB-1", "Murray Bridge to Onkaparinga Pipeline", "ADS"),
    ("PST-004", "Swan Reach Pumping Station", "SR-1", "Swan Reach to Stockwell Pipeline", "BMN"),
    ("PST-005", "Tailem Bend Pumping Station", "TB-1", "Tailem Bend Pipeline", "MRR"),
    ("PST-006", "Blanchetown Pumping Station", "BW-1", "Blanchetown Pipeline", "MRR"),
    ("PST-007", "Wellington Pumping Station", "WE-1", "Wellington Pipeline", "MRR"),
    ("PST-008", "Nildottie Pumping Station", "ND-1", "Nildottie Pipeline", "MRR"),
]
save(spark.createDataFrame(pump_stations, "pump_station_id STRING, station_name STRING, pipeline_code STRING, pipeline_name STRING, region_id STRING"), "pump_stations")

# --- District metered areas (240) ---
n_dma = {"ADN": 40, "ADS": 80, "BMN": 30, "EYY": 35, "HIL": 25, "MRR": 30}
suburbs = {
    "ADN": ["Salisbury", "Mawson Lakes", "Para Hills", "Modbury", "Golden Grove", "Elizabeth", "Globe Derby Park", "Prospect", "Enfield", "Blair Athol", "Kilburn", "Brahma Lodge", "Evanston Park", "Craigmore"],
    "ADS": ["Goodwood", "Unley", "Black Forest", "Clarence Gardens", "Hyde Park", "Fullarton", "Pasadena", "Panorama", "St Marys", "Edwardstown", "Melrose Park", "Clovelly Park", "South Plympton", "Kurralta Park", "Mitcham", "Millswood", "Forestville", "Glenalta", "Sheidow Park", "Hove"],
    "BMN": ["Nuriootpa", "Tanunda", "Angaston", "Lyndoch", "Williamstown", "Roseworthy", "Kapunda", "Gawler", "Freeling", "Daveyston"],
    "EYY": ["Port Pirie", "Wallaroo", "Kadina", "Moonta", "Bute", "Port Broughton", "Snowtown", "Brinkworth", "Ardrossan", "Maitland"],
    "HIL": ["Mount Barker", "Stirling", "Bridgewater", "Hahndorf", "Lobethal", "Woodside", "Balhannah", "Nairne", "Birdwood", "Callington"],
    "MRR": ["Murray Bridge", "Mannum", "Tailem Bend", "Swan Reach", "Blanchetown", "Nildottie", "Wellington", "Palmer"],
}
lga = {"ADN": "City of Playford", "ADS": "City of Mitcham", "BMN": "The Barossa Council", "EYY": "District Council of the Copper Coast", "HIL": "District Council of Mount Barker", "MRR": "Rural City of Murray Bridge"}
postcode0 = {"ADN": 5100, "ADS": 5000, "BMN": 5350, "EYY": 5500, "HIL": 5150, "MRR": 5200}
soils = ["reactive clay", "sandy loam", "alluvial", "rock"]
base_plant = {"ADN": "WTP-HPV", "ADS": "WTP-HAP", "BMN": "WTP-NUR", "EYY": "WTP-HPV", "HIL": "WTP-HAP", "MRR": "WTP-MGD"}
lat0 = {"ADN": -34.72, "ADS": -34.95, "BMN": -34.50, "EYY": -33.90, "HIL": -35.05, "MRR": -35.10}


def is_far(reg, i):
    return {"ADN": i >= 31, "ADS": 41 <= i <= 79, "BMN": i >= 11, "EYY": i <= 25, "HIL": i >= 13, "MRR": i >= 16}[reg]


dmas, far_list = [], []
g = 0
for reg, _n in n_dma.items():
    metro = reg in ("ADN", "ADS")
    for i in range(1, _n + 1):
        g += 1
        did = f"DMA-{reg}-{i:03d}"
        sub = suburbs[reg][(i - 1) % len(suburbs[reg])]
        far = is_far(reg, i)
        conn = 2400 if did == LEAK_DMA else (700 + int(prng(did, "conn") * 1900)) if metro else (150 + int(prng(did, "conn") * 750))
        dist = round((25.7 + prng(did, "dist") * (105 if reg == "EYY" else 45)) if far else 2 + prng(did, "dist") * 14, 1)
        soil = soils[prng(did, "soil", n=4)]
        dmas.append((did, f"{sub} DMA {i}", reg, sub, f"{postcode0[reg] + (i % 40):04d}", lga[reg],
                     f"PZ-{reg}-{1 + i % 4}", conn, soil, dist,
                     "WTP-HAP" if far else base_plant[reg], 0.0,
                     round(lat0[reg] + prng(did, "lat") * 0.08 - (0.8 if far else 0), 4),
                     round(138.6 + prng(did, "lon") * 0.15 - (0.6 if far else 0), 4)))
        if far:
            far_list.append((did, g))

save(spark.createDataFrame(dmas, "dma_id STRING, dma_name STRING, region_id STRING, suburb STRING, postcode STRING, lga STRING, pressure_zone STRING, connections INT, dominant_soil STRING, distance_from_plant_km DOUBLE, treatment_plant_id STRING, mains_km DOUBLE, latitude DOUBLE, longitude DOUBLE"), "district_metered_areas")

# Case DMAs for the chlorine story: 37 (summer 2024-25) + 39 (summer 2025-26, all >25 km from plant)
far_ids = [d for d, _ in far_list]
CASE_2024, CASE_2025 = far_ids[:37], far_ids[37:76]
assert "DMA-EYY-003" in CASE_2025, "EYY-003 must be a 2025-26 case DMA"
# Weekly sampling weekday per DMA (1..7 days after 2025-01-01); 71 DMAs get 98 samples, the rest 97
offsets = {}
for k, row in enumerate(dmas):
    offsets[row[0]] = 1 if k == 2 else 1 + (k % 7)
NOTICE = ["DMA-EYY-003"] + [d for d in CASE_2025 if d != "DMA-EYY-003"][:11]
# make sure the 12 notice DMAs include a Wednesday-offset and a Tuesday-offset DMA (closure 03-25..03-31)
for want, pos in ((1, -2), (7, -1)):
    if not any(offsets[d] == want for d in NOTICE):
        NOTICE[pos] = next(d for d in CASE_2025 if d not in NOTICE and offsets[d] == want)
print(f"far DMAs: {len(far_list)}; 2024-25 cases: {len(CASE_2024)}; 2025-26 cases: {len(CASE_2025)}; notices: {len(NOTICE)}")
print(f"notice weekdays: {[offsets[d] for d in NOTICE]}")

# COMMAND ----------

# DBTITLE 1,Water mains (40,000)
# Water mains: 40,000 segments allocated across DMAs (by connections); WM028204 planted in Mitcham DMA 80
# Cumulative index ranges so each DMA gets mains roughly proportional to its connections
total_conn = sum(r[7] for r in dmas)
bounds, lo, allocated = [], 1, 0
for r in dmas:
    n = max(1, round(40000 * r[7] / total_conn))
    bounds.append((r[0], r[2], lo, lo + n - 1))
    lo += n
    allocated += n
_d = bounds[-1]
bounds[-1] = (_d[0], _d[1], _d[2], _d[3] + (40000 - allocated))  # absorb rounding drift
bm = spark.createDataFrame(bounds, "dma_id STRING, region_id STRING, lo INT, hi INT")
bm.createOrReplaceTempView("g_bounds")

mains_sql = f"""
WITH m AS (
  SELECT concat('WM', lpad(CAST(id AS STRING), 6, '0')) AS main_id, b.dma_id, b.region_id,
         CASE WHEN {hf('id', 'era')} < 0.18 THEN 'pre-1960'
              WHEN {hf('id', 'era')} < 0.45 THEN '1960-1979'
              WHEN {hf('id', 'era')} < 0.77 THEN '1980-1999'
              ELSE '2000+' END AS era,
         id, d.latitude AS dlat, d.longitude AS dlon, d.dominant_soil
  FROM range(1, 40001) id JOIN g_bounds b ON id BETWEEN b.lo AND b.hi
  JOIN {SRC}.district_metered_areas d ON d.dma_id = b.dma_id
), e AS (
  SELECT m.*,
    CASE WHEN era = 'pre-1960' AND {hf('id', 'mat')} < 0.70 THEN 'CI'
         WHEN era = 'pre-1960' THEN 'MSCL'
         WHEN era = '1960-1979' AND {hf('id', 'mat')} < 0.60 THEN 'DICL'
         WHEN era = '1960-1979' AND {hf('id', 'mat')} < 0.80 THEN 'MSCL'
         WHEN era = '1960-1979' THEN 'PVC'
         WHEN era = '1980-1999' AND {hf('id', 'mat')} < 0.80 THEN 'PVC'
         WHEN era = '1980-1999' THEN 'DICL'
         WHEN {hf('id', 'mat')} < 0.60 THEN 'PE'
         ELSE 'PVC' END AS material,
    CASE WHEN era = 'pre-1960' THEN 1890 + {h('id', 'iyr', 70)}
         WHEN era = '1960-1979' THEN 1960 + {h('id', 'iyr', 20)}
         WHEN era = '1980-1999' THEN 1980 + {h('id', 'iyr', 20)}
         ELSE 2000 + {h('id', 'iyr', 25)} END AS install_year,
    {hf('id', 'trunk')} < 0.08 AS is_trunk
  FROM m
)
SELECT main_id, dma_id, region_id, material, install_year, diameter_mm, length_m, soil_type, depth_m,
       is_trunk, latitude, longitude
FROM (
  SELECT e.*,
    CASE WHEN is_trunk THEN 300 + {h('id', 'dia', 18)} * 25 ELSE 50 + {h('id', 'dia', 9)} * 25 END AS diameter_mm,
    round(25 + power({hf('id', 'len')}, 2) * 480 + CASE WHEN is_trunk THEN 400 ELSE 0 END, 0) AS length_m,
    CASE WHEN {hf('id', 'soil')} < 0.80 THEN dominant_soil
         ELSE {pick('id', 'soil2', ['reactive clay', 'sandy loam', 'alluvial', 'rock'])} END AS soil_type,
    round(0.6 + {hf('id', 'depth')} * 1.9, 1) AS depth_m,
    round(dlat + {hf('id', 'mlat')} * 0.02 - 0.01, 4) AS latitude,
    round(dlon + {hf('id', 'mlon')} * 0.02 - 0.01, 4) AS longitude
  FROM e)
"""
save(spark.sql(mains_sql), "water_mains")

# Plant the C6 spot-check main: WM028204, DICL, in Mitcham DMA 80 (metro ADS), trunk
spark.sql(f"""UPDATE {SRC}.water_mains SET dma_id = 'DMA-ADS-080', region_id = 'ADS', material = 'DICL',
  install_year = 1972, soil_type = 'reactive clay', diameter_mm = 300, is_trunk = true, length_m = 418,
  depth_m = 1.4 WHERE main_id = 'WM028204'""")
# mains_km per DMA = actual total main length
spark.sql(f"""UPDATE {SRC}.district_metered_areas d SET mains_km =
  (SELECT round(sum(length_m) / 1000.0, 2) FROM {SRC}.water_mains w WHERE w.dma_id = d.dma_id)""")
print("mains_km updated; WM028204:", spark.sql(f"SELECT * FROM {SRC}.water_mains WHERE main_id='WM028204'").collect())

# COMMAND ----------

# DBTITLE 1,Customers: properties, accounts, meters
# Customers: 200,000 properties / accounts / meters (1:1:1), plus the property 360 view
# Cumulative ranges again, this time for 200,000 properties
pbounds, lo, allocated = [], 1, 0
for r in dmas:
    n = max(1, round(200000 * r[7] / total_conn))
    pbounds.append((r[0], lo, lo + n - 1))
    lo += n
    allocated += n
_d = pbounds[-1]
pbounds[-1] = (_d[0], _d[1], _d[2] + (200000 - allocated))
spark.createDataFrame(pbounds, "dma_id STRING, lo INT, hi INT").createOrReplaceTempView("g_pbounds")

props_sql = f"""
WITH p AS (
  SELECT id, b.dma_id, d.suburb, d.postcode, d.region_id, d.dma_name
  FROM range(1, 200001) id JOIN g_pbounds b ON id BETWEEN b.lo AND b.hi
  JOIN {SRC}.district_metered_areas d ON d.dma_id = b.dma_id
), t AS (
  SELECT p.*,
    CASE WHEN {hf('id', 'ptype')} < 0.62 THEN 'house'
         WHEN {hf('id', 'ptype')} < 0.80 THEN 'unit'
         WHEN {hf('id', 'ptype')} < 0.88 THEN 'townhouse'
         WHEN {hf('id', 'ptype')} < 0.96 THEN 'commercial'
         ELSE 'industrial' END AS property_type,
    CASE WHEN {hf('id', 'hold')} < 0.85 THEN 'residential' ELSE 'business' END AS holder_type,
    CASE WHEN {hf('id', 'hold')} < 0.85 AND {hf('id', 'tar')} < 0.65 THEN 'RES-STD'
         WHEN {hf('id', 'hold')} < 0.85 THEN 'RES-TIER'
         WHEN {hf('id', 'tar')} < 0.80 THEN 'BUS-STD'
         ELSE 'BUS-LRG' END AS tariff_code,
    0.18 + {hf('id', 'use')} * 1.30 + CASE WHEN {hf('id', 'hold')} >= 0.85 THEN 1.4 ELSE 0 END AS avg_daily_kl
  FROM p
)
SELECT concat('PRP-', lpad(CAST(id AS STRING), 6, '0')) AS property_id, dma_id, suburb, postcode,
       property_type, region_id, dma_name, holder_type, tariff_code, round(avg_daily_kl, 2) AS avg_daily_kl
FROM t
"""
save(spark.sql(props_sql), "properties")

acc_sql = f"""
SELECT concat('ACC-', lpad(CAST(id AS STRING), 6, '0')) AS account_id,
       concat('PRP-', lpad(CAST(id AS STRING), 6, '0')) AS property_id, holder_type, tariff_code,
       holder_type = 'residential' AND {hf('id', 'conc')} < 0.28 AS concession_card,
       {hf('id', 'hard')} < 0.06 AS hardship_flag,
       date_add(date '1990-01-01', {h('id', 'open', 12700)}) AS opened_on,
       concat('Q', CAST(1 + {h('id', 'cyc', 4)} AS STRING)) AS billing_cycle
FROM (SELECT CAST(regexp_replace(property_id, 'PRP-', '') AS INT) AS id, holder_type, tariff_code
      FROM {SRC}.properties)
"""
save(spark.sql(acc_sql), "accounts")

mtr_sql = f"""
SELECT concat('MTR-', lpad(CAST(id AS STRING), 6, '0')) AS meter_id,
       concat('PRP-', lpad(CAST(id AS STRING), 6, '0')) AS property_id,
       CASE WHEN {hf('id', 'mtype')} < 0.35 THEN 'smart' ELSE 'basic' END AS meter_type,
       {pick('id', 'mmake', ['Elster', 'Landis and Gyr', 'Itron', 'Sensus'])} AS meter_make,
       concat('B', CAST(2000 + {h('id', 'mbatch', 25)} AS STRING)) AS meter_batch,
       1998 + {h('id', 'minst', 27)} AS install_year,
       round(greatest(-1.5, 0.9 + ({hf('id', 'berr')} - 0.5) * 2.6), 1) AS bench_error_pct
FROM range(1, 200001) id
"""
save(spark.sql(mtr_sql), "meters")

save(spark.sql(f"""
SELECT p.property_id, p.property_type, p.suburb, p.postcode, p.dma_id, p.dma_name, p.region_id,
       a.account_id, a.holder_type, a.tariff_code, a.concession_card, a.hardship_flag,
       m.meter_id, m.meter_type, m.meter_make, m.install_year AS meter_install_year, m.bench_error_pct,
       p.avg_daily_kl
FROM {SRC}.properties p
JOIN {SRC}.accounts a ON a.property_id = p.property_id
JOIN {SRC}.meters m ON m.property_id = p.property_id
"""), "property360")
print("customers done")

# COMMAND ----------

# DBTITLE 1,Meter reads (6.79M)
# Meter reads: 6,792,000 = 192,000 meters x 34 reads + 8,000 meters x 33 reads (every 20 days)
# First 8,000 meters start on day 22 (33 reads), the rest on days 2..21 (34 reads)
save(spark.sql(f"""
WITH s AS (
  SELECT meter_id, CASE WHEN id <= 8000 THEN 22 ELSE 2 + ((id - 1) % 20) END AS start_day,
         0.25 + {hf('id', 'mread')} * 1.75 AS daily_kl, id
  FROM (SELECT meter_id, CAST(regexp_replace(meter_id, 'MTR-', '') AS INT) AS id FROM {SRC}.meters)
), r AS (
  SELECT s.meter_id, s.start_day + 20 * k.idx AS day, s.daily_kl, s.id, k.idx
  FROM s CROSS JOIN range(0, 35) AS k(idx)
  WHERE s.start_day + 20 * k.idx <= {N_DAYS}
)
SELECT meter_id,
       date_add(date '{START}', CAST(day - 1 AS INT)) AS read_date,
       round(500 + {h('id', 'mread', 500)} + daily_kl * day, 1) AS reading_kl,
       CASE WHEN {hf('concat(meter_id, day)', 'meth')} < 0.05 THEN 'estimated' ELSE 'actual' END AS read_method
FROM r
"""), "meter_reads")

# COMMAND ----------

# DBTITLE 1,Weather and storm calendar
# Weather (6 regions x 681 days) and the 53-storm calendar for the sewer overflow story
import datetime as dt

D0 = dt.date(2025, 1, 1)


def day_of(d): return (d - D0).days + 1


# Storm plan: (plant, date, n major overflows). WWTP-GLE:2025-09-27 is the C6 big storm (28 overflows).
WWTP_REGION = {"WWTP-GLE": "ADS", "WWTP-BOL": "ADN", "WWTP-CPT": "ADS", "WWTP-BRN": "HIL"}
PLAN = [("WWTP-GLE", dt.date(2025, 9, 27), 28)]
_cycle = ["WWTP-GLE", "WWTP-BOL", "WWTP-CPT", "WWTP-BRN"]
for k in range(27):  # winter/spring 2025
    PLAN.append((_cycle[k % 4], D0 + dt.timedelta(days=124 + 6 * k + prng("s25", k, n=6) - 1), 3 + prng("s25n", k, n=12)))
for k in range(25):  # autumn/winter 2026
    PLAN.append((_cycle[(k + 1) % 4], D0 + dt.timedelta(days=455 + 7 * k + prng("s26", k, n=7) - 1), 3 + prng("s26n", k, n=12)))
# top up so major overflows total exactly 439 across 53 storms, force one Christies Beach
# storm to exactly 7 majors (ARCHITECTURE: 2 of 7 reported), and keep (plant, date) unique
_i = 0
while sum(n for _, _, n in PLAN) != 439:
    need = 439 - sum(n for _, _, n in PLAN)
    p, dte, n = PLAN[1 + (_i % 52)]
    PLAN[1 + (_i % 52)] = (p, dte, min(16, max(3, n + (1 if need > 0 else -1))))
    _i += 1
_ci = next(i for i, s in enumerate(PLAN) if i > 0 and s[0] == "WWTP-CPT")
_delta = 7 - PLAN[_ci][2]
PLAN[_ci] = (PLAN[_ci][0], PLAN[_ci][1], 7)
_j = next(i for i, s in enumerate(PLAN) if i > 0 and i != _ci and 3 <= s[2] - _delta <= 16)
PLAN[_j] = (PLAN[_j][0], PLAN[_j][1], PLAN[_j][2] - _delta)
_seen = {(PLAN[0][0], PLAN[0][1])}
for _i in range(1, len(PLAN)):
    while (PLAN[_i][0], PLAN[_i][1]) in _seen:
        PLAN[_i] = (PLAN[_i][0], PLAN[_i][1] + dt.timedelta(days=1), PLAN[_i][2])
    _seen.add((PLAN[_i][0], PLAN[_i][1]))
assert len(PLAN) == 53 and sum(n for _, _, n in PLAN) == 439 and len({(p, d) for p, d, _ in PLAN}) == 53
# two further storms (besides the big one) carry 1 overflow report each (documents cell)
REPORT_STORMS = [s for s in PLAN if s[0] != "WWTP-GLE" or s[1] != dt.date(2025, 9, 27)][:2]
assert all(s[2] >= 2 for s in REPORT_STORMS)
storm_rain = {}
for p, d, _ in PLAN:
    _k = (WWTP_REGION[p], d)
    storm_rain[_k] = max(storm_rain.get(_k, 0.0), round(18 + prng("rain", p, d.isoformat()) * 55, 1))
storm_rows = [(r, d, v) for (r, d), v in storm_rain.items()]
spark.createDataFrame(storm_rows, "region_id STRING, obs_date DATE, storm_rain DOUBLE").createOrReplaceTempView("g_storm")

save(spark.sql(f"""
WITH grid AS (
  SELECT r.region_id, date_add(date '{START}', CAST(g.idx AS INT)) AS obs_date, g.idx AS gi
  FROM (SELECT region_id FROM {SRC}.service_regions) r CROSS JOIN range(0, {N_DAYS}) AS g(idx)
), base AS (
  SELECT grid.*, {hf("concat(region_id, gi)", 'temp')} AS tf,
    CASE month(obs_date) WHEN 1 THEN 30 WHEN 2 THEN 30 WHEN 3 THEN 27 WHEN 4 THEN 23 WHEN 5 THEN 19
      WHEN 6 THEN 16 WHEN 7 THEN 15 WHEN 8 THEN 17 WHEN 9 THEN 20 WHEN 10 THEN 23 WHEN 11 THEN 26 ELSE 29 END
    + CASE region_id WHEN 'ADN' THEN 0.6 WHEN 'BMN' THEN -0.4 WHEN 'EYY' THEN 0.8 WHEN 'HIL' THEN -1.2
        WHEN 'MRR' THEN 0.2 ELSE 0 END AS tbase,
    CASE WHEN month(obs_date) BETWEEN 5 AND 9 THEN 0.42 ELSE 0.14 END AS rainy_p
  FROM grid
), vals AS (
  SELECT base.region_id, base.obs_date,
    round(tbase + (tf - 0.5) * 8, 1) AS max_temp_c,
    CASE WHEN s.storm_rain IS NOT NULL THEN s.storm_rain
         WHEN {hf("concat(base.region_id, base.obs_date)", 'rain')} < rainy_p
         THEN round(1 + {hf("concat(base.region_id, base.obs_date)", 'rain2')} * 12, 1) ELSE 0.0 END AS rainfall_mm
  FROM base LEFT JOIN g_storm s ON s.region_id = base.region_id AND s.obs_date = base.obs_date
), flagged AS (
  SELECT *, rainfall_mm >= 1 AS rainy,
    row_number() OVER (PARTITION BY region_id ORDER BY obs_date) AS rn
  FROM vals
)
SELECT region_id, obs_date, rainfall_mm, max_temp_c,
  CASE WHEN rainy THEN 0
       ELSE rn - coalesce(max(CASE WHEN rainy THEN rn END) OVER (
            PARTITION BY region_id ORDER BY obs_date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 0) END AS dry_spell_days,
  max_temp_c >= 35 AND rainfall_mm < 1 AS hot_dry_day
FROM flagged
"""), "weather_daily")
print("storm calendar:", len(PLAN), "storms; example big storm rain:", [r for r in storm_rows if r[1] == dt.date(2025, 9, 27)])

# COMMAND ----------

# DBTITLE 1,DMA flow daily + ADS-007 leak calibration
# DMA flow daily (240 DMAs x 681 days) with the DMA-ADS-007 leak planted so that the gold rule
# (14-day avg MNF-vs-peer ratio >= 1.06 AND 14-day avg NRW excess >= 0.75 pp) first fires on
# 2025-07-04, stays on for 497 days, and sums to 20.2 ML of excess water. The leak DMA
# gets the same deterministic daily NRW/inflow noise as healthy DMAs, so its lines scatter like theirs.
def dma_flow_sql(emax: float) -> str:
    f_case = """CASE WHEN k < 0 THEN 1.0
                     WHEN k <= 10 THEN 1.0 + 0.010 * k
                     WHEN k = 11 THEN 1.40
                     WHEN k = 12 THEN 1.43
                     ELSE 1.45 END"""
    e_case = f"""CASE WHEN k < 0 THEN 0.0
                     WHEN k <= 11 THEN 0.26 * k
                     ELSE {emax} END"""
    return f"""
WITH grid AS (
  SELECT d.dma_id, d.connections, date_add(date '{START}', CAST(g.idx AS INT)) AS obs_date, g.idx + 1 AS day_no
  FROM {SRC}.district_metered_areas d CROSS JOIN range(0, {N_DAYS}) AS g(idx)
), keyed AS (
  SELECT g.*, datediff(obs_date, date '{LEAK_ONSET}') AS k,
    CASE WHEN dma_id = '{LEAK_DMA}' THEN 10.5
         ELSE 9.5 + {h("dma_id", 'nrwgrp', 2)} * 1.0 END AS nrw0,
    0.75 * (1 + ({h("dma_id", 'mnfb', 10000)}/10000.0 - 0.5) * 0.016) AS mnf_per_1000
  FROM grid g
)
SELECT dma_id, obs_date,
  round(inflow_ml, 3) AS inflow_ml, round(billed_ml, 3) AS billed_ml,
  round(nrw_pct, 2) AS nrw_pct, round(min_night_flow_kl_per_hour, 3) AS min_night_flow_kl_per_hour
FROM (
  SELECT dma_id, obs_date, day_no, k, connections, nrw0, mnf_per_1000,
    CASE WHEN dma_id = '{LEAK_DMA}' THEN 1.18140 * (1 + ({hf("concat(dma_id, day_no)", 'infl')} - 0.5) * 0.08) / (1 - nrw_pct_raw / 100)
         ELSE connections * 0.55 / 1000 * (1 + ({hf("concat(dma_id, day_no)", 'infl')} - 0.5) * 0.08) END AS inflow_ml,
    inflow_ml * (1 - nrw_pct_raw / 100) AS billed_ml,
    nrw_pct_raw AS nrw_pct,
    CASE WHEN dma_id = '{LEAK_DMA}' THEN 1.8 * {f_case} * (1 + ({hf("concat(dma_id, day_no)", 'mnfd')} - 0.5) * 0.004)
         ELSE mnf_per_1000 * connections / 1000 * (1 + ({hf("concat(dma_id, day_no)", 'mnfd')} - 0.5) * 0.02) END AS min_night_flow_kl_per_hour
  FROM (
    SELECT *,
      CASE WHEN dma_id = '{LEAK_DMA}' THEN 10.5 + {e_case} + ({hf("concat(dma_id, day_no)", 'nrwd')} - 0.5) * 0.7
           ELSE nrw0 + ({hf("concat(dma_id, day_no)", 'nrwd')} - 0.5) * 0.7 END AS nrw_pct_raw
    FROM keyed) t) u
"""


def leak_precheck():
    """Replicates the gold leak rule on the source table; returns (first_alert, false_days, raw_impact, n_alert_days, last_alert)."""
    x = spark.sql(f"""
    WITH peer AS (
      SELECT f.obs_date, median(f.min_night_flow_kl_per_hour * 1000.0 / d.connections) AS pm, median(f.nrw_pct) AS pn
      FROM {SRC}.dma_flow_daily f JOIN {SRC}.district_metered_areas d ON d.dma_id = f.dma_id GROUP BY f.obs_date
    ), j AS (
      SELECT f.dma_id, f.obs_date, f.inflow_ml,
        (f.min_night_flow_kl_per_hour * 1000.0 / d.connections) / p.pm AS r,
        f.nrw_pct - p.pn AS e
      FROM {SRC}.dma_flow_daily f JOIN {SRC}.district_metered_areas d ON d.dma_id = f.dma_id
      JOIN peer p ON p.obs_date = f.obs_date
    ), s AS (
      SELECT *, avg(r) OVER w14 AS ar, avg(e) OVER w14 AS ae, count(*) OVER w14 AS n14
      FROM j WINDOW w14 AS (PARTITION BY dma_id ORDER BY obs_date ROWS BETWEEN 13 PRECEDING AND CURRENT ROW)
    ) SELECT dma_id, obs_date, inflow_ml, e, n14 = 14 AND ar >= 1.06 AND ae >= 0.75 AS alert FROM s
    """)
    a = x.filter("alert").cache()
    leak = a.filter(f"dma_id = '{LEAK_DMA}'")
    first, last = leak.agg(F.min("obs_date"), F.max("obs_date")).collect()[0]
    n_days_alert = leak.count()
    false_days = a.filter(f"dma_id != '{LEAK_DMA}'").count()
    raw_impact = leak.agg(F.sum(F.col("inflow_ml") * F.greatest(F.col("e"), F.lit(0.0)) / 100)).collect()[0][0]
    return first, false_days, raw_impact or 0.0, n_days_alert, last


from pyspark.sql import functions as F
EMAX = 2.2365  # converged with the leak DMA's NRW noise; the loop below re-verifies on rerun
for attempt in range(6):
    save(spark.sql(dma_flow_sql(EMAX)), "dma_flow_daily")
    first, false_days, raw_impact, n_alert, last = leak_precheck()
    print(f"attempt {attempt}: EMAX={EMAX:.4f} first={first} false={false_days} impact={raw_impact:.3f} days={n_alert} last={last}")
    if first == dt.date(2025, 7, 4) and false_days == 0 and round(raw_impact, 1) == 20.2 and n_alert == 497 and last == dt.date(2026, 11, 12):
        break
    EMAX *= 20.2 / max(raw_impact, 0.01)
else:
    raise AssertionError("leak calibration did not converge")
print("LEAK CALIBRATED: first alert", first, "| alert days", n_alert, "| impact", round(raw_impact, 1), "ML | false alerts", false_days)

# COMMAND ----------

# DBTITLE 1,Water quality samples
# Water quality samples: weekly per DMA (97-98 each), 76 planted low-chlorine cases
# Case DMAs get a chlorine sag in their case summer: last-but-one sample 0.10, last 0.12 mg/L.
spark.createDataFrame([(d,) for d in CASE_2024], "dma_id STRING").createOrReplaceTempView("g_c25")
spark.createDataFrame([(d,) for d in CASE_2025], "dma_id STRING").createOrReplaceTempView("g_c26")
spark.createDataFrame([(d,) for d in NOTICE], "dma_id STRING").createOrReplaceTempView("g_notice")
spark.createDataFrame([(d, offsets[d]) for d, *_ in [(r[0],) for r in dmas]], "dma_id STRING, start_off INT").createOrReplaceTempView("g_off")

save(spark.sql(f"""
WITH w AS (
  SELECT o.dma_id, dd.distance_from_plant_km, date_add(date '{START}', CAST(o.start_off + 7 * k.idx - 1 AS INT)) AS sampled_on, k.idx
  FROM g_off o JOIN {SRC}.district_metered_areas dd ON dd.dma_id = o.dma_id CROSS JOIN range(0, 99) k(idx)
  WHERE o.start_off + 7 * k.idx <= {N_DAYS}
), d AS (
  SELECT w.*,
    CASE WHEN sampled_on <= date '2025-02-28' THEN 1
         WHEN sampled_on BETWEEN date '2025-12-01' AND date '2026-02-28' THEN 2
         WHEN sampled_on BETWEEN date '2026-03-01' AND date '2026-03-31'
              AND nt.dma_id IS NOT NULL THEN 3
         ELSE 0 END AS sf
  FROM w LEFT JOIN g_notice nt ON nt.dma_id = w.dma_id
), j AS (
  SELECT d.*,
    ((d.sf = 1 AND c25.dma_id IS NOT NULL) OR (d.sf = 2 AND c26.dma_id IS NOT NULL) OR d.sf = 3) AS in_case
  FROM d
  LEFT JOIN g_c25 c25 ON c25.dma_id = d.dma_id AND d.sf = 1
  LEFT JOIN g_c26 c26 ON c26.dma_id = d.dma_id AND d.sf = 2
), n AS (
  SELECT j.*,
    CASE WHEN j.sf > 0 THEN row_number() OVER (PARTITION BY dma_id, sf ORDER BY sampled_on) END AS rn,
    CASE WHEN j.sf > 0 THEN count(*) OVER (PARTITION BY dma_id, sf) END AS cnt
  FROM j
)
), v AS (
  SELECT n.*,
    CASE WHEN in_case AND sf = 3 AND rn = cnt THEN 0.20
         WHEN in_case AND sf = 3 THEN round(0.14 + {hf('concat(dma_id, sampled_on)', 'fclm')} * 0.08, 2)
         WHEN in_case AND rn = cnt - 1 THEN 0.10
         WHEN in_case AND rn = cnt THEN 0.12
         WHEN in_case THEN round(0.15 + {hf('concat(dma_id, sampled_on)', 'fclb')} * 0.10, 2)
         ELSE round(0.95 + {hf('concat(dma_id, sampled_on)', 'fclc')} * 1.85, 2) END AS free_chlorine_mg_l
  FROM n
)
SELECT concat(dma_id, ':', CAST(sampled_on AS STRING)) AS sample_id, dma_id, sampled_on,
       distance_from_plant_km, free_chlorine_mg_l,
       free_chlorine_mg_l < 0.5 AS below_chlorine_target,
       CASE WHEN {h('concat(dma_id, sampled_on)', 'ec', 250)} < 3 THEN 0
            ELSE {h('concat(dma_id, sampled_on)', 'ec2', 25)} END AS e_coli_cfu_100ml,
       round(0.1 + {hf('concat(dma_id, sampled_on)', 'turb')} * 0.7, 2) AS turbidity_ntu,
       round(12 + free_chlorine_mg_l * 55 + {hf('concat(dma_id, sampled_on)', 'thm')} * 30, 1) AS thm_ug_l,
       round(7.2 + {hf('concat(dma_id, sampled_on)', 'ph')} * 0.7, 2) AS ph
FROM v
"""), "water_quality_samples")

chk = spark.sql(f"""SELECT count(DISTINCT CASE WHEN free_chlorine_mg_l < 0.3 AND sampled_on <= '2025-02-28' THEN dma_id END) AS c25,
   count(DISTINCT CASE WHEN free_chlorine_mg_l < 0.3 AND sampled_on BETWEEN '2025-12-01' AND '2026-02-28' THEN dma_id END) AS c26
   FROM {SRC}.water_quality_samples""").collect()[0]
assert (chk.c25, chk.c26) == (37, 39), f"chlorine cases wrong: {chk}"
_m = spark.sql(f"""SELECT count(*) AS low_mar, count(DISTINCT dma_id) AS dmas
  FROM {SRC}.water_quality_samples WHERE free_chlorine_mg_l < 0.3
  AND sampled_on BETWEEN '2026-03-25' AND '2026-03-31'""").collect()[0]
assert _m.dmas == 12, f"notice-week low samples wrong: {_m}"
print("chlorine cases OK:", chk, "| notice week:", _m)

# COMMAND ----------

# DBTITLE 1,Sewer mains and overflows
# Sewer mains (6,000) and sewer overflows (809: 439 major across 53 storms + 370 minor)
sew_plant = {}
for r in dmas:
    reg, i = r[2], int(r[0][-3:])
    sew_plant[r[0]] = {"ADN": "WWTP-BOL", "HIL": "WWTP-BRN", "BMN": "WWTP-BOL", "EYY": "WWTP-CPT",
                       "MRR": "WWTP-BOL", "ADS": "WWTP-GLE" if i % 2 else "WWTP-CPT"}[reg]
plant_dmas = {}
for d in sew_plant:
    plant_dmas.setdefault(sew_plant[d], []).append(d)

sm_count = {r[0]: max(1, round(6000 * r[7] / total_conn)) for r in dmas}
_d, _k = 6000 - sum(sm_count.values()), 0
while _d != 0:
    _did = dmas[_k % len(dmas)][0]
    if _d > 0:
        sm_count[_did] += 1
        _d -= 1
    elif sm_count[_did] > 1:
        sm_count[_did] -= 1
        _d += 1
    _k += 1

sm_rows, sm_by_dma, sid = [], {r[0]: [] for r in dmas}, 1
for r in dmas:
    for _ in range(sm_count[r[0]]):
        smid = f"SM-{sid:05d}"
        sm_rows.append((smid, r[0], sew_plant[r[0]], ["VC", "DICL", "PE"][prng(smid, "smat", n=3)],
                        1965 + prng(smid, "syr", n=55), 150 + prng(smid, "sdia", n=11) * 25,
                        round(60 + prng(smid, "slen") * 240, 0), round(1.2 + prng(smid, "sdep") * 2.5, 1)))
        sm_by_dma[r[0]].append(smid)
        sid += 1
from pyspark.sql.functions import expr
save(spark.createDataFrame(sm_rows, "sewer_main_id STRING, dma_id STRING, plant_id STRING, material STRING, install_year INT, diameter_mm INT, length_m DOUBLE, depth_m DOUBLE").withColumn("has_ii_defect", expr("pmod(abs(hash(concat_ws('|', sewer_main_id, 'ii'))), 100) < 12")), "sewer_mains")

BIG_STORM = ("WWTP-GLE", dt.date(2025, 9, 27))
# overflow reports on file: 10 of 28 on the big storm, 2 of 7 at Christies Beach, 3 singles elsewhere = 15
REPS = {BIG_STORM: 10}
_ci = next(i for i, s in enumerate(PLAN) if i > 0 and s[0] == "WWTP-CPT" and s[2] == 7)
REPS[(PLAN[_ci][0], PLAN[_ci][1])] = 2
assert sum(REPS.values()) == 12

# minor overflows per storm: 15 for the big storm, the rest spread to total exactly 370
MINORS = {BIG_STORM: 15}
_others = [s for s in PLAN if (s[0], s[1]) != BIG_STORM]
_base = [max(1, round(s[2] * 0.5)) for s in _others]
_d, _i = 355 - sum(_base), 0
while _d != 0:
    _k = _i % len(_others)
    if _d > 0:
        _base[_k] += 1
        _d -= 1
    elif _base[_k] > 1:
        _base[_k] -= 1
        _d += 1
    _i += 1
MINORS.update({(p, dte): n for (p, dte, _), n in zip(_others, _base)})
assert sum(MINORS.values()) == 370

# big-storm major volumes sum to exactly 355,753.6 kL (C6 impact value)
big_vols = [round(5500 + prng(BIG_STORM, "vol", j) * 19000, 1) for j in range(27)]
rest = round(355753.6 - sum(big_vols), 1)
while not (5000.0 <= rest <= 30000.0):
    f = (355753.6 - 15000.0) / sum(big_vols)
    big_vols = [round(v * f, 1) for v in big_vols]
    rest = round(355753.6 - sum(big_vols), 1)
big_vols.append(rest)
assert round(sum(big_vols), 1) == 355753.6

RECEIVING = {"WWTP-GLE": ["Gulf St Vincent", "Sturt River", "Patawalonga Creek"],
             "WWTP-BOL": ["Gulf St Vincent"], "WWTP-CPT": ["Gulf St Vincent"], "WWTP-BRN": ["Sturt River"]}
ovf_rows, OVF_REPORTS = [], []
for plant, dte, nmaj in PLAN:
    key = (plant, dte)
    n_min = MINORS[key]
    dm = plant_dmas[plant]
    for j in range(nmaj + n_min):
        major = j < nmaj
        dma = dm[prng(key, "dma", j, n=len(dm))]
        mains = sm_by_dma[dma]
        sm = mains[(prng(key, "sm", j, n=len(mains)) + j) % len(mains)]
        wet = prng(key, "cause", j) < (0.85 if major else 0.3)
        cause = "wet-weather inflow and infiltration" if wet else "blockage"
        code = "WWI" if wet else "BLK"
        ovf_id = f"{sm}:{dte.isoformat()}:{code}"
        vol = big_vols[j] if key == BIG_STORM and major else (round(5000 + prng(key, "vol", j) * 25000, 1) if major else round(50 + prng(key, "vol", j) * 4400, 1))
        ovf_rows.append((ovf_id, sm, plant, dte, major, vol, cause,
                         round(2 + prng(key, "dur", j) * 28, 1) if major else round(0.5 + prng(key, "dur", j) * 6, 1),
                         RECEIVING[plant][prng(key, "rw", j, n=len(RECEIVING[plant]))],
                         storm_rain[(WWTP_REGION[plant], dte)]))
        if major and j < REPS.get(key, 0):
            OVF_REPORTS.append((ovf_id, plant, dte))

# keep overflow ids unique: the same main can spill twice on one storm day with the same cause
_grp = {}
for _i, _r in enumerate(ovf_rows):
    _grp.setdefault(_r[0], []).append(_i)
for _ids in _grp.values():
    if len(_ids) > 1:
        _ids.sort(key=lambda _i: (ovf_rows[_i][5], ovf_rows[_i][7], ovf_rows[_i][8]))
        for _i in _ids[1:]:
            ovf_rows[_i] = (ovf_rows[_i][0] + "-2",) + ovf_rows[_i][1:]
save(spark.createDataFrame(ovf_rows, "overflow_id STRING, sewer_main_id STRING, plant_id STRING, overflow_on DATE, is_major BOOLEAN, volume_kl DOUBLE, cause STRING, duration_hours DOUBLE, receiving_water STRING, rainfall_mm DOUBLE"), "sewer_overflows")
_t = spark.table(f"{SRC}.sewer_overflows")
_big = _t.filter("plant_id = 'WWTP-GLE' AND overflow_on = '2025-09-27' AND is_major")
print("overflows:", _t.count(), "| major:", _t.filter("is_major").count(), "| reports:", len(OVF_REPORTS),
      "| big storm:", _big.count(), "rows,", _big.agg({"volume_kl": "sum"}).collect()[0][0], "kL")
assert _t.count() == 809 and _t.filter("is_major").count() == 439 and len(OVF_REPORTS) == 12
assert _t.select("overflow_id").distinct().count() == _t.count(), "duplicate overflow_id"
assert round(_big.agg({"volume_kl": "sum"}).collect()[0][0], 1) == 355753.6

# COMMAND ----------

# DBTITLE 1,Main breaks (17,268) + 43 majors
# main_breaks: 17,268 rows with cohort-hazard counts (material x install era x soil);
# 43 majors designated with the gold risk tiers: 9 High / 23 Medium / 11 Low, incl. WM028204-20260501 (1186 customers)
YEARS = round(N_DAYS / 365.25, 6)
spark.createDataFrame([
    ("CI", "pre-1960", 0.55), ("MSCL", "pre-1960", 0.42), ("MSCL", "1960-1979", 0.30),
    ("DICL", "1960-1979", 0.28), ("PVC", "1960-1979", 0.12), ("DICL", "1980-1999", 0.14),
    ("PVC", "1980-1999", 0.05), ("PVC", "2000+", 0.02), ("PE", "2000+", 0.015)],
    "material STRING, era STRING, rate DOUBLE").createOrReplaceTempView("g_rates")


def lam_sql(scale):
    return f"""
    WITH m AS (
      SELECT main_id, material, soil_type, length_m / 1000.0 AS length_km,
        CASE WHEN install_year < 1960 THEN 'pre-1960' WHEN install_year < 1980 THEN '1960-1979'
             WHEN install_year < 2000 THEN '1980-1999' ELSE '2000+' END AS era
      FROM {SRC}.water_mains)
    SELECT m.main_id, r.rate * CASE m.soil_type WHEN 'reactive clay' THEN 1.5 WHEN 'alluvial' THEN 1.2
        WHEN 'sandy loam' THEN 0.9 ELSE 0.8 END * m.length_km * {YEARS} * {scale} AS lam
    FROM m JOIN g_rates r ON r.material = m.material AND r.era = m.era
    """


_total = spark.sql(lam_sql(1.0)).agg({"lam": "sum"}).collect()[0][0]
SCALE = 17268.0 / _total
_n = spark.sql(f"""
  WITH l AS ({lam_sql(SCALE)})
  SELECT main_id, floor(lam) + CASE WHEN {hf('main_id', 'frac')} < lam - floor(lam) THEN 1 ELSE 0 END AS n
  FROM l
""").toPandas().sort_values("main_id").reset_index(drop=True)
_n.loc[_n.main_id == "WM028204", "n"] = max(int(_n.loc[_n.main_id == "WM028204", "n"].iloc[0]), 1)
_d = 17268 - int(_n.n.sum())
if _d:
    _ord = sorted(_n.main_id, key=lambda m: prng("adj", m))
    if _d > 0:
        for m in _ord[:_d]:
            _n.loc[_n.main_id == m, "n"] += 1
    else:
        _c = 0
        for m in _ord:
            if _c == -_d:
                break
            v = int(_n.loc[_n.main_id == m, "n"].iloc[0])
            if v >= 2:
                _n.loc[_n.main_id == m, "n"] = v - 1
                _c += 1
assert int(_n.n.sum()) == 17268
spark.createDataFrame(_n).createOrReplaceTempView("g_main_n")

save(spark.sql(f"""
WITH b AS (
  SELECT n.main_id, seq FROM g_main_n n LATERAL VIEW explode(sequence(1, n.n)) t AS seq WHERE n.n >= 1
), r AS (
  SELECT b.seq, b.main_id, {h("concat(b.main_id, seq)", 'brkid', 1000000000)} AS rid, w.dma_id, w.region_id, w.material, w.soil_type
  FROM b JOIN {SRC}.water_mains w ON w.main_id = b.main_id
), f AS (
  SELECT r.*,
    CASE WHEN main_id = 'WM028204' AND seq = 1 THEN date '2026-05-01'
         ELSE greatest(date_add(date '{START}', {h("concat(main_id, seq)", 'bday', N_DAYS)} - 1), date '{START}') END AS failed_on,
    {pick("concat(main_id, seq)", 'ftype', ['burst', 'burst', 'leak', 'leak', 'split', 'shear'])} AS failure_type,
    {pick("concat(main_id, seq)", 'pcause', ['ground movement', 'corrosion', 'pressure surge', 'tree root intrusion', 'operational error'])} AS probable_cause,
    3 + floor(power({hf("concat(main_id, seq)", 'cust')}, 2) * 292) AS customers_affected,
    round(2 + {hf("concat(main_id, seq)", 'rhrs')} * 46, 1) AS repair_hours,
    round(1500 + power({hf("concat(main_id, seq)", 'rcost')}, 2) * 45000, 0) AS repair_cost_aud
  FROM r
), j AS (
  SELECT f.*, w2.hot_dry_day FROM f LEFT JOIN {SRC}.weather_daily w2
    ON w2.region_id = f.region_id AND w2.obs_date = f.failed_on
)
SELECT concat(main_id, '-', date_format(failed_on, 'yyyyMMdd'),
              CASE WHEN row_number() OVER (PARTITION BY main_id, failed_on ORDER BY rid) > 1
                   THEN concat('-', row_number() OVER (PARTITION BY main_id, failed_on ORDER BY rid))
                   ELSE '' END) AS break_id,
       main_id, dma_id, region_id, failed_on,
       timestamp(failed_on) + make_interval(0, 0, 0, 0, {h("concat(main_id, seq)", 'bhr', 24)}, 0, 0) AS failed_at,
       failure_type, material AS pipe_material, soil_type, hot_dry_day, probable_cause,
       customers_affected, repair_hours, repair_cost_aud,
       concat('WO-', lpad(CAST(row_number() OVER (ORDER BY rid) AS STRING), 6, '0')) AS work_order_id,
       false AS is_major
FROM j
"""), "main_breaks")

# --- risk tiers, replicating gold_main_break_risk exactly on the source tables ---
tier_map = dict(spark.sql(f"""
WITH obs AS (SELECT (datediff(MAX(failed_on), MIN(failed_on)) + 1) / 365.25 AS y FROM {SRC}.main_breaks),
br AS (SELECT main_id, COUNT(*) AS bt FROM {SRC}.main_breaks GROUP BY main_id),
m AS (
  SELECT w.main_id, w.material, w.soil_type, w.length_m / 1000.0 AS length_km,
    CASE WHEN w.install_year < 1960 THEN 'pre-1960' WHEN w.install_year < 1980 THEN '1960-1979'
         WHEN w.install_year < 2000 THEN '1980-1999' ELSE '2000+' END AS era,
    COALESCE(br.bt, 0) AS bt, obs.y
  FROM {SRC}.water_mains w CROSS JOIN obs LEFT JOIN br ON br.main_id = w.main_id),
cohort AS (SELECT m.*, SUM(bt) OVER (PARTITION BY material, era, soil_type) * 100.0
    / NULLIF(SUM(length_km) OVER (PARTITION BY material, era, soil_type) * y, 0) AS crate FROM m),
net AS (SELECT 2.0 / (SUM(bt) / SUM(length_km * y)) AS prior FROM cohort),
scored AS (SELECT c.*, (c.bt + net.prior * COALESCE(c.crate, 0) / 100.0) / (c.length_km * c.y + net.prior) AS score
    FROM cohort c CROSS JOIN net),
ranked AS (SELECT *, PERCENT_RANK() OVER (ORDER BY score DESC) AS pct FROM scored)
SELECT main_id, CASE WHEN pct <= 0.05 THEN 'High' WHEN pct <= 0.20 THEN 'Medium' ELSE 'Low' END AS tier FROM ranked
""").collect())

bk = spark.sql(f"SELECT break_id, main_id, failed_on FROM {SRC}.main_breaks").collect()
forced = next(b for b in bk if b.main_id == "WM028204" and b.failed_on == dt.date(2026, 5, 1))
target = {"High": 9, "Medium": 23, "Low": 11}
majors = [forced.break_id]
for tier, cnt in target.items():
    need = cnt - (1 if tier_map[forced.main_id] == tier else 0)
    cand = sorted([b for b in bk if tier_map.get(b.main_id) == tier and b.break_id != forced.break_id],
                  key=lambda b: prng("major", b.break_id))
    chosen, seen = [], set()
    for b in cand:
        if b.main_id not in seen:
            chosen.append(b.break_id)
            seen.add(b.main_id)
        if len(chosen) == need:
            break
    assert len(chosen) == need, (tier, need, len(chosen))
    majors += chosen
assert len(majors) == 43
_mstr = ", ".join(f"'{m}'" for m in majors)
spark.sql(f"""UPDATE {SRC}.main_breaks SET is_major = true,
  customers_affected = CASE WHEN break_id = '{forced.break_id}' THEN 1186 ELSE 300 + {h('break_id', 'majcust', 1300)} END
  WHERE break_id IN ({_mstr})""")
from collections import Counter
_b2m = {b.break_id: b.main_id for b in bk}
print("majors by tier:", dict(Counter(tier_map[_b2m[m]] for m in majors)))
# length-bias check (mirrors checks/03): corr(risk_score, length) ~ 0; tier rates High > Medium > Low
spark.sql(f"""
WITH obs AS (SELECT (datediff(MAX(failed_on), MIN(failed_on)) + 1) / 365.25 AS y FROM {SRC}.main_breaks),
br AS (SELECT main_id, COUNT(*) AS bt FROM {SRC}.main_breaks GROUP BY main_id),
m AS (SELECT w.main_id, w.material, w.soil_type, w.length_m / 1000.0 AS length_km,
    CASE WHEN w.install_year < 1960 THEN 'pre-1960' WHEN w.install_year < 1980 THEN '1960-1979'
         WHEN w.install_year < 2000 THEN '1980-1999' ELSE '2000+' END AS era,
    COALESCE(br.bt, 0) AS bt, obs.y
  FROM {SRC}.water_mains w CROSS JOIN obs LEFT JOIN br ON br.main_id = w.main_id),
cohort AS (SELECT m.*, SUM(bt) OVER (PARTITION BY material, era, soil_type) * 100.0
    / NULLIF(SUM(length_km) OVER (PARTITION BY material, era, soil_type) * y, 0) AS crate FROM m),
net AS (SELECT 2.0 / (SUM(bt) / SUM(length_km * y)) AS prior FROM cohort),
scored AS (SELECT c.*, (c.bt + net.prior * COALESCE(c.crate, 0) / 100.0) / (c.length_km * c.y + net.prior) AS score
    FROM cohort c CROSS JOIN net),
ranked AS (SELECT *, CASE WHEN PERCENT_RANK() OVER (ORDER BY score DESC) <= 0.05 THEN 'High'
    WHEN PERCENT_RANK() OVER (ORDER BY score DESC) <= 0.20 THEN 'Medium' ELSE 'Low' END AS tier FROM scored)
SELECT main_id, tier, score, length_km, bt, y FROM ranked
""").createOrReplaceTempView("g_risk_check")
_bias = spark.sql("SELECT corr(score, length_km) AS r FROM g_risk_check").collect()[0].r
print(f"risk-score/length correlation: {_bias:.4f}")
assert abs(_bias) < 0.10
_rates = {r.tier: r.rate for r in spark.sql(
    "SELECT tier, SUM(bt) / SUM(length_km) / MAX(y) AS rate FROM g_risk_check GROUP BY tier").collect()}
assert _rates["High"] > _rates["Medium"] > _rates["Low"], _rates
print("tier breaks/km/yr:", {k: round(v, 2) for k, v in _rates.items()})
print("majors:", spark.sql(f"SELECT count(*) FROM {SRC}.main_breaks WHERE is_major").collect()[0][0],
      "| forced:", spark.sql(f"SELECT customers_affected FROM {SRC}.main_breaks WHERE break_id = '{forced.break_id}'").collect()[0][0])

# COMMAND ----------

# DBTITLE 1,Bills (1.4M)
# bills: exactly 7 quarterly bills per account = 1,400,000 rows; charges reconcile exactly
save(spark.sql(f"""
WITH s AS (
  SELECT p.account_id, p.meter_id, p.tariff_code, p.concession_card, p.avg_daily_kl, q.qidx, q.start_day
  FROM {SRC}.property360 p
  CROSS JOIN (SELECT * FROM VALUES (1, 1), (2, 91), (3, 182), (4, 273), (5, 366), (6, 456), (7, 546) AS q(qidx, start_day)) q
), t AS (
  SELECT s.*, {h("concat(account_id, qidx)", 'bstart', 5)} AS j,
    90 + CASE WHEN CAST(floor({hf("concat(account_id, qidx)", 'bdur')} * 10) AS INT) < 3 THEN -2
              WHEN CAST(floor({hf("concat(account_id, qidx)", 'bdur')} * 10) AS INT) > 7 THEN 2 ELSE 0 END AS dur
  FROM s
), f AS (
  SELECT t.*, start_day + j AS ps, start_day + j + dur - 1 AS pe FROM t
), c AS (
  SELECT f.*,
    round(avg_daily_kl * dur, 1) AS billed_kl,
    CASE WHEN tariff_code IN ('RES-STD', 'RES-TIER') THEN 26.50 WHEN tariff_code = 'BUS-STD' THEN 92.00 ELSE 210.00 END AS fixed
  FROM f
)
SELECT concat('BILL-', account_id, '-', qidx) AS bill_id, account_id, meter_id,
  date_add(date '{START}', ps - 1) AS bill_period_start,
  date_add(date '{START}', pe - 1) AS bill_period_end,
  least(date_add(date '{START}', pe + {h("concat(account_id, qidx)", 'issue', 12)} - 1), date '{END}') AS issued_on,
  billed_kl, tariff_code,
  round(billed_kl * 3.20, 2) AS usage_charge_aud, fixed AS fixed_charge_aud,
  round(billed_kl * 1.90, 2) AS wastewater_charge_aud,
  round(round(billed_kl * 3.20, 2) + fixed + round(billed_kl * 1.90, 2), 2) AS total_aud,
  CASE WHEN qidx <= 6 AND {hf("concat(account_id, qidx)", 'stat')} < 0.85 THEN 'paid'
       WHEN qidx <= 6 AND {hf("concat(account_id, qidx)", 'stat')} < 0.95 THEN 'overdue'
       WHEN qidx <= 6 THEN 'pending'
       WHEN {hf("concat(account_id, qidx)", 'stat')} < 0.35 THEN 'paid'
       WHEN {hf("concat(account_id, qidx)", 'stat')} < 0.90 THEN 'issued'
       ELSE 'overdue' END AS bill_status
FROM c
"""), "bills")

_ng = spark.sql(f"""SELECT count(*) AS g FROM (
  SELECT DISTINCT date_trunc('QUARTER', b.bill_period_start), p.region_id, b.tariff_code
  FROM {SRC}.bills b JOIN {SRC}.property360 p ON p.account_id = b.account_id)""").collect()[0].g
assert _ng == 168, _ng
print("billing groups (7 quarters x 6 regions x 4 tariffs):", _ng)

# COMMAND ----------

# DBTITLE 1,Daily operations tables
# Daily operations: storage_daily (6,810), pumping_daily (5,448), plant_daily (6,129)
save(spark.sql(f"""
WITH g AS (
  SELECT storage_id, capacity_ml, date_add(date '{START}', CAST(idx AS INT)) AS obs_date, idx + 1 AS day_no
  FROM {SRC}.storages CROSS JOIN range(0, {N_DAYS}) r(idx)
), l AS (
  SELECT g.*, round(greatest(5, least(98, 55 + 18 * sin(2 * 3.1415926 * dayofyear(obs_date) / 365.0)
    + ({hf("concat(storage_id, day_no)", 'lvl')} - 0.5) * 14)), 1) AS level_pct FROM g
)
SELECT storage_id, obs_date, level_pct,
  round(capacity_ml * level_pct / 100.0, 1) AS volume_ml,
  round(capacity_ml * (0.002 + {hf("concat(storage_id, day_no)", 'infl')} * 0.012), 1) AS inflow_ml,
  round(capacity_ml * (0.002 + {hf("concat(storage_id, day_no)", 'rel')} * 0.012), 1) AS release_ml,
  round(capacity_ml * (0.0002 + {hf("concat(storage_id, day_no)", 'evap')} * 0.0018)
    * CASE WHEN month(obs_date) IN (12, 1, 2) THEN 1.6 WHEN month(obs_date) IN (6, 7, 8) THEN 0.5 ELSE 1.0 END, 2) AS evaporation_ml
FROM l
"""), "storage_daily")

save(spark.sql(f"""
WITH g AS (
  SELECT pump_station_id, date_add(date '{START}', CAST(idx AS INT)) AS operating_date, idx + 1 AS day_no
  FROM {SRC}.pump_stations CROSS JOIN range(0, {N_DAYS}) r(idx)
), v AS (
  SELECT g.*, round(12 + {hf("concat(pump_station_id, day_no)", 'ml')} * 50, 1) AS ml_pumped,
    round(2 + {hf("concat(pump_station_id, day_no)", 'hrs')} * 20, 1) AS run_hours,
    round(300 + {hf("concat(pump_station_id, day_no)", 'kwh')} * 160, 0) AS kwh_per_ml,
    round(55 + {hf("concat(pump_station_id, day_no)", 'price')} * 95, 2) AS price_aud_per_mwh,
    round(45 + {hf("concat(pump_station_id, day_no)", 'urban')} * 45, 1) AS urban_storage_level_pct
  FROM g
)
SELECT pump_station_id, operating_date, ml_pumped, run_hours,
  round(ml_pumped * kwh_per_ml / 1000.0, 2) AS energy_mwh, kwh_per_ml, price_aud_per_mwh,
  round(ml_pumped * kwh_per_ml / 1000.0 * price_aud_per_mwh, 2) AS energy_cost_aud,
  urban_storage_level_pct
FROM v
"""), "pumping_daily")

save(spark.sql(f"""
WITH g AS (
  SELECT p.plant_id, p.plant_kind, date_add(date '{START}', CAST(idx AS INT)) AS operating_date, idx + 1 AS day_no
  FROM {SRC}.treatment_plants p CROSS JOIN range(0, {N_DAYS}) r(idx)
), v AS (
  SELECT g.*,
    CASE WHEN plant_kind = 'water treatment' THEN round(30 + {hf("concat(plant_id, day_no)", 'prod')} * 120, 1)
         WHEN plant_kind = 'seawater desalination' THEN round(8 + {hf("concat(plant_id, day_no)", 'prod')} * 60, 1)
         ELSE NULL END AS production_ml,
    CASE WHEN plant_kind = 'wastewater treatment' THEN round(15 + {hf("concat(plant_id, day_no)", 'infl')} * 80, 1)
         ELSE round((30 + {hf("concat(plant_id, day_no)", 'prod')} * 120) * 1.05, 1) END AS inflow_ml,
    CASE WHEN plant_kind = 'wastewater treatment' THEN round(2 + {hf("concat(plant_id, day_no)", 'rec')} * 8, 1)
         ELSE 0.0 END AS recycled_ml_supplied
  FROM g
)
SELECT plant_id, operating_date, production_ml, inflow_ml, recycled_ml_supplied,
  round(COALESCE(production_ml, inflow_ml) * (CASE WHEN plant_kind = 'seawater desalination' THEN 3.5
    WHEN plant_kind = 'wastewater treatment' THEN 0.45 ELSE 0.6 END), 2) AS energy_mwh,
  round(COALESCE(production_ml, inflow_ml) * (CASE WHEN plant_kind = 'wastewater treatment' THEN 0.1 ELSE 1.1 END), 1) AS chlorine_dose_kg
FROM v
"""), "plant_daily")
print("daily operations done")

# COMMAND ----------

# DBTITLE 1,Documents and PDFs (56)
# documents (56 rows) and their PDFs in /Volumes/workspace/water_utilities/raw/documents/
import os

DOCROOT = f"/Volumes/{CATALOG}/water_utilities/raw/documents"


def make_pdf(text: str) -> bytes:
    stream = f"BT /F1 14 Tf 60 740 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n" + str(xref).encode() + b"\n%%EOF"
    return out


majors = spark.sql(f"SELECT break_id, main_id, dma_id, failed_on FROM {SRC}.main_breaks WHERE is_major ORDER BY failed_on, break_id").collect()
by_bid = {b.break_id: b for b in majors}
forced_bid = next(b.break_id for b in majors if b.main_id == "WM028204")
_rep = [forced_bid] + [b.break_id for b in sorted(majors, key=lambda b: prng("docrep", b.break_id)) if b.break_id != forced_bid][:24]
_rep = sorted(_rep, key=lambda bid: (by_bid[bid].failed_on, bid))

docs = []
for i, bid in enumerate(_rep, 1):
    b = by_bid[bid]
    docs.append((f"DOC-BRK-{i:04d}", "incident_report", f"Incident report: main break {b.main_id} on {b.failed_on}",
                 min(b.failed_on + dt.timedelta(days=2 + prng("dpub", bid, n=15)), dt.date(2026, 11, 12)),
                 f"incident_report/brk_{i:04d}.pdf", b.dma_id, None, bid, None))
for i, (ovf_id, plant, dte) in enumerate(sorted(OVF_REPORTS, key=lambda x: x[2]), 1):
    docs.append((f"DOC-OFR-{i:04d}", "sewer_overflow_report", f"Sewer overflow report {ovf_id}",
                 min(dte + dt.timedelta(days=3 + prng("opub", ovf_id, n=10)), dt.date(2026, 11, 12)),
                 f"sewer_overflow_report/ofr_{i:04d}.pdf", None, plant, None, ovf_id))
for i, dma in enumerate(sorted(NOTICE), 1):
    docs.append((f"DOC-WQN-{i:04d}", "water_quality_notice", f"Water quality notice: {dma} summer 2025-26",
                 dt.date(2025, 12, 15), f"water_quality_notice/wqn_{i:04d}.pdf", dma, None, None, None))
for i, ps in enumerate(pump_stations[:6], 1):
    docs.append((f"DOC-MEMO-{i:04d}", "pumping_memo", f"Pumping memo: {ps[1]}",
                 dt.date(2025, 6, 1) + dt.timedelta(days=prng("mpub", i, n=500)),
                 f"pumping_memo/memo_{i:04d}.pdf", None, None, None, None))
docs.append(("DOC-GUIDE-001", "data_guide", "Torrens Gulf Water demo data guide",
             dt.date(2025, 1, 5), "guide/data_guide.pdf", None, None, None, None))
assert len(docs) == 56, len(docs)

for d in docs:
    path = f"{DOCROOT}/{d[4]}"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(make_pdf(d[2]))
print("PDFs written:", len(docs))

save(spark.createDataFrame(
    [(d[0], d[1], d[2], d[3], f"{DOCROOT}/{d[4]}", d[5], d[6], d[7], d[8]) for d in docs],
    "doc_id STRING, doc_type STRING, title STRING, published_on DATE, volume_path STRING, dma_id STRING, plant_id STRING, break_id STRING, overflow_id STRING"), "documents")

# COMMAND ----------

# DBTITLE 1,Final validation
# Final validation: all 22 tables at their expected row counts
EXPECTED = {"accounts": 200000, "bills": 1400000, "district_metered_areas": 240, "dma_flow_daily": 163440,
            "documents": 56, "main_breaks": 17268, "meter_reads": 6792000, "meters": 200000,
            "plant_daily": 6129, "properties": 200000, "property360": 200000, "pump_stations": 8,
            "pumping_daily": 5448, "service_regions": 6, "sewer_mains": 6000, "sewer_overflows": 809,
            "storage_daily": 6810, "storages": 10, "treatment_plants": 9, "water_mains": 40000,
            "water_quality_samples": 23351, "weather_daily": 4086}
_ok = True
for t, n in sorted(EXPECTED.items()):
    a = spark.table(f"{SRC}.{t}").count()
    flag = "ok " if a == n else "FAIL"
    if a != n:
        _ok = False
    print(f"{flag} {t:24s} expected {n:>10,}  actual {a:>10,}")
assert _ok, "row counts mismatch"
_extra = [
    ("bills per account = 7", spark.sql(f"SELECT count(DISTINCT n) FROM (SELECT account_id, count(*) n FROM {SRC}.bills GROUP BY account_id)").collect()[0][0] == 1),
    ("56 PDF files exist", sum(len(os.listdir(f"{DOCROOT}/{s}")) for s in ["guide", "incident_report", "pumping_memo", "sewer_overflow_report", "water_quality_notice"]) == 56),
]
for name, res in _extra:
    print(("ok " if res else "FAIL"), name)
    assert res
print("ALL VALIDATION PASSED")

# COMMAND ----------

