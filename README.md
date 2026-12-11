# muSheetFlow

A full-stack application for processing and organizing music sheet documents. It helps musicians and orchestras upload PDF sheet music, extract instrument information via OCR, apply transformations, and export standardized results.

## Features

- **Project-based PDF management** — Upload and organize sheet music into projects
- **OCR instrument extraction** — Automatically detect instrument names from sheet headers (English, German, Italian)
- **Page transformations** — Rotation, splitting (left/right pages), cropping, deskewing, formatting, and contrast enhancement
- **Instrument mapping** — Standardize multilingual instrument names with key and voice detection
- **Voice splitting** — Review page groups and create separate PDFs that retain the source PDF's embedded title and author when available
- **Overlay generation** — Visual comparison of multiple score versions
- **Export pipeline** — Generate enhanced PDFs with searchable text layers
- **Job tracking** — Background processing with real-time progress monitoring

## Tech Stack

| Layer          | Technologies                                                        |
| -------------- | ------------------------------------------------------------------- |
| **Frontend**   | React, TypeScript, TanStack Router & Query, Tailwind CSS, Shadcn UI |
| **Backend**    | FastAPI, PyMuPDF, Tesseract OCR, OpenCV, Pillow                     |
| **Infra**      | Docker Compose                                                      |

## Getting Started

### Prerequisites

- Docker & Docker Compose **or**
- Python 3.x + Node.js 18+ + Tesseract OCR (`apt install tesseract-ocr tesseract-ocr-deu tesseract-ocr-ita tesseract-ocr-fra`)

### Run with Docker (production)

The app ships as a single image: FastAPI serves the API under `/api` and the built frontend.

```bash
./docker-build.sh                                # build ghcr.io/3engel/musheetflow:latest
docker compose -f docker-compose.prod.yml up -d
```

- App: http://localhost:3000

### Run with Podman Quadlet (server)

Create `~/.config/containers/systemd/musheetflow.container` (rootful: `/etc/containers/systemd/`):

```ini
[Unit]
Description=muSheetFlow
Wants=network-online.target
After=network-online.target

[Container]
Image=ghcr.io/3engel/musheetflow:latest
ContainerName=muSheetFlow
AutoUpdate=registry
PublishPort=3000:8000
Volume=/path/to/musheetflow/data:/app/data:Z
Environment=DATA_DIR=/app/data

[Service]
Restart=always

[Install]
WantedBy=default.target
```

Behind a reverse proxy, drop `PublishPort` and attach the container to the proxy's network instead; the app listens on port 8000.

```bash
systemctl --user daemon-reload                                   # rootful: without --user
systemctl --user start musheetflow
```

Logs: `journalctl --user -u musheetflow -f`

### Run with Docker Compose (development, hot reload)

```bash
docker compose up --build
```

- Backend: http://localhost:8000
- Frontend: http://localhost:3000

### Local Development

```bash
# Backend
cd backend
pip install -r requirements.txt
uvicorn api:app --reload

# Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

Or start both at once:

```bash
cd frontend && npm run start-all
```

### Backend Tests

Install `backend/requirements.txt`, then run the tests from `backend/`:

```bash
python -m unittest discover -s tests -v
```

## Project Structure

```
muSheetFlow/
├── Dockerfile                  # Single production image (frontend build + backend)
├── docker-compose.yml          # Development setup
├── docker-compose.prod.yml     # Production setup
├── backend/
│   ├── main.py                 # Production entrypoint (API under /api + frontend)
│   ├── api.py                  # Project & file endpoints
│   ├── api_jobs.py             # Job processing endpoints
│   ├── core/
│   │   ├── processor.py        # PDF/image transformation pipeline
│   │   └── mapping.py          # Instrument name standardization
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── routes/             # File-based routing (TanStack Router)
│   │   ├── components/         # UI components
│   │   └── lib/                # API client, types, queries
│   └── package.json
└── data/
    ├── instrument_mapping.json # Customizable instrument mappings
    ├── uploads/                # Uploaded PDFs (by project)
    └── exports/                # Processed job results
```

## Processing Pipeline

1. **PDF → Image** — Convert pages at 300 DPI
2. **Rotate & Deskew** — Apply rotation and auto-straighten via Hough line detection
3. **Split** — Optionally divide pages for two-page spreads
4. **Crop & Format** — Percentage-based crop with customizable canvas formatting (A4 Portrait, A4 Landscape, or As cropped)
5. **Enhance** — Dynamic contrast optimization
6. **OCR** — Extract instrument name from the top section of each page
7. **Reconstruct** — Embed images into PDF with searchable text layer

## Local voice-analysis benchmark

From `backend/`, run `python benchmark_voices.py /path/to/score.pdf --language English`.
The command prints JSON with the page count, detected parts and groups, unknown
pages, possible duplicates and processing time. Page indices are zero-based.

Use `--expected /path/to/reference.json` to count pages requiring a correction.
The reference must assign every page exactly once, using the same labels as the
selected language. A page counts once if its label or its ordered group differs.
Without a reference, the correction count is `null`.

```json
{"groups":[{"instrument":"Clarinet","voice":"2","key":"Bb","pages":[0,1]}]}
```

Keep real score PDFs and their evaluation files outside the repository.

Voice analysis uses the PDF header text when available and falls back to local
Tesseract for image-based pages. A continuation without an instrument heading
requires consecutive page numbering and agreement with any explicit page total.
Ambiguous pages and visually identical groups are flagged for review. The
review also distinguishes explicitly labelled covers, conductor scores,
instrument lists and advertisements.
