# Singapore eldercare geodata pipeline

A small, tested pipeline that checks a Singapore eldercare facility GeoJSON file, loads it into a
PostGIS database, and serves it through a read-only API.

I am a Master of Urban Planning student (NUS) with an architecture and GIS background. I built this to
practise the engineering side of geospatial work: databases, data checks, tests, an API and
documentation.

**Status: v0.1, work in progress.** The checking step has been run on the real data.gov.sg file
(133 facilities, all valid). Loading into PostGIS and the API are tested in CI against a PostGIS
container, but I have not yet run the full pipeline against the real file on a local database.

## What it does

```mermaid
flowchart LR
    A["Eldercare GeoJSON<br/>(downloaded from data.gov.sg)"] --> B["Python: read and check<br/>each feature"]
    B -->|bad features| R["Rejected with a reason<br/>(logged)"]
    B -->|good features| S[("PostGIS<br/>staging table")]
    S --> C[("PostGIS<br/>core table")]
    B --> L[("ingest_run<br/>log table")]
    C --> API["FastAPI<br/>/health, /facilities"]
```

1. **Check.** Each feature must be a point, with finite coordinates inside a Singapore bounding box,
   and a name. Duplicates are dropped. Bad features are rejected with a reason, not silently fixed.
2. **Load.** Good features go into a staging table, then are upserted into the core table. Running the
   same file twice does not create duplicates.
3. **Log.** Every run, successful or failed, is recorded in `ingest_run` with row counts.
4. **Quality gate.** A run fails if no features are valid, or if more than 20% are rejected
   (`--max-reject-ratio`).
5. **Serve.** `GET /facilities` returns GeoJSON, `GET /health` returns `{"status": "ok"}`.

## Run it (Windows PowerShell)

You need Python 3.11+, Git and Docker Desktop.

```powershell
git clone https://github.com/<your-username>/sg-eldercare-geodata.git
cd sg-eldercare-geodata
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

docker compose up -d                     # starts PostGIS and creates the tables

# Download the GeoJSON (see data/README.md), then:
python -m eldercare.ingest --file data/eldercare-services.geojson

uvicorn eldercare.api:app --reload       # open http://127.0.0.1:8000/docs
```

Defaults match `docker-compose.yml`. Set `DATABASE_URL` to use a different database.

## Tests

```powershell
pytest                                   # fast tests, no database needed
```

The database tests are skipped unless `TEST_DATABASE_URL` points at a throwaway PostGIS database
(they empty the eldercare tables). GitHub Actions runs everything, including the database tests,
against a real PostGIS container on every push: see `.github/workflows/ci.yml`.

Test data in `tests/fixtures/` is synthetic (invented names and places), not real facility data.

## Design decisions

- **Staging, then core.** The latest file is validated and loaded into staging first, so the core
  table is only touched by data that passed the checks.
- **Stable key.** A facility's key is a hash of its lower-cased name and coordinates, so a re-run
  updates the same row. Two services with the same name at the exact same point count as duplicates.
- **No deletes in v0.1.** A facility missing from a newer file stays in the table. Its
  `last_seen_run` stops advancing, which makes missing facilities easy to find.
- **Straight reject, no guessing.** A feature with swapped longitude and latitude is rejected, not
  swapped back. A wrong guess would put a real facility in the wrong place without anyone noticing.
- **SQL kept in one place.** The API's SQL lives in one small class, so tests can replace it with a
  fake and run without a database.

## Not built yet

This is the first version. Known gaps are tracked as issues:

- [x] Check the real file and fix the field names (done: names and addresses come from the HTML table in `Description`)
- [ ] Keep the postal code too; the file has it and it can be geocoded later
- [ ] Load planning-area boundaries and add a "facilities per planning area" view
- [ ] Download the file automatically instead of by hand
- [ ] API-key roles (viewer, admin) and a protected "run ingest" endpoint
- [ ] SFTP report upload and email summary after each run (local test containers)
- [ ] Map page (MapLibre)
- [ ] Architecture note for an AWS deployment

## Data

Eldercare Services, Ministry of Health, via data.gov.sg, under the
[Singapore Open Data Licence](https://data.gov.sg/open-data-licence). See `data/README.md`.
