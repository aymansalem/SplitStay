import mimetypes
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import availability, stays

STATIC = Path(__file__).parent / "static"
# Some Windows registries report .js as plain text, which stops browsers running it.
mimetypes.add_type("text/javascript", ".js")

app = FastAPI(title="SplitStay API", version="0.2.0")
app.include_router(availability.router)
app.include_router(stays.router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def guest_page() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/staff", include_in_schema=False)
def staff_page() -> FileResponse:
    return FileResponse(STATIC / "staff.html")
