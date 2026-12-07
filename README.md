# Torrens Gulf Water - Databricks demo

Source for a water-utility analytics demo built on synthetic data (Torrens Gulf Water Corporation, South Australia).

**Current state: fully rebuilt and live (2026-12-07).** The original lab workspace no longer exists; everything was regenerated in this workspace following `docs/REBUILD_GUIDE.md` — see its status note for deviations. New since the rebuild: the regulator-letters **Close & Notify** slice in the app (`app/water-incident-desk/ARCHITECTURE.md`, sections 6–7).

| Folder | Contents | Live workspace asset |
 | --- | --- | --- |
| `data/` | `generate_mock_data.py` — regenerates the 22 synthetic tables and the planted signals from scratch (no lab export needed) | 22 tables + `raw` volume (56 PDFs) in `workspace.water_utilities` |
| `pipeline/` | Lakeflow Spark Declarative Pipeline SQL (bronze/silver/gold) and exported settings | `water_utilities_medallion` pipeline (catalog `workspace`) |
| `dashboard/` | AI/BI dashboard export (`.lvdash.json`) | Torrens Gulf Water - Network, Assets & Incidents |
| `genie/` | Genie Agent exports (Finance, Network Ops, Leak Desk) | 3 Genie Agents |
| `checks/` | Validation queries: gold vs source reconciliation, leak alert calibration, risk score length bias | 3 saved SQL queries |
| `docs/REBUILD_GUIDE.md` | Step-by-step guide to rebuild everything in a new workspace | executed 2026-12-07 |
| `app/water-incident-desk/` | Incident & Report Desk app (APX: React + FastAPI), its bundle (`databricks.yml`), architecture docs, SQL views and agent config (`.agents`, `.claude`, `AGENTS.md`) | `water-incident-desk` app, live and writable |

## Notes

* Environment (verified 2026-12-07): catalog `workspace` (schemas `water_utilities`, `water_utilities_medallion`, `incident_desk`), SQL warehouse `fb80e211a049b40e`, Lakebase project `water-incident-desk`, app at https://water-incident-desk-7474649423114042.aws.databricksapps.com.
* Status writes (and Close & Notify letters) are verified working end-to-end against the live Lakebase branch.
* The six Genie reports (GENIE_DOCUMENT) cannot be exported via API and are not included.
* Data is fully synthetic. Never present its figures as real.
* Workspace Git folder: `/Users/libiandan0626@gmail.com/databricks_demo`, remote https://github.com/xxykkzj/databricks_demo (branch `main`).
* `genie/*.geniespace.json` is gitignored: Git folders cannot store those assets.
