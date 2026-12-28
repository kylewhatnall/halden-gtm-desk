"""Serves the page and the saved runs. It never calls a model."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
app = FastAPI(title="Halden GTM Desk", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/")
@app.get("/runs")
def page():
    return FileResponse(ROOT / "index.html")


@app.get("/healthz")
def healthz():
    return {"ok": True}


app.mount("/runs", StaticFiles(directory=ROOT / "runs"))
app.mount("/fonts", StaticFiles(directory=ROOT / "fonts"))
