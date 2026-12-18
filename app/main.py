import mimetypes
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import availability, stays

STATIC = Path(__file__).parent / "static"

mimetypes.add_type("text/javascript", ".js")

app = FastAPI(
    title="SplitStay API",
    version="0.2.0",
)

# Allow the GitHub Pages frontend to access the API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://aymansalem.github.io",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)   

app.include_router(availability.router)
app.include_router(stays.router)

app.mount(
    "/static",
    StaticFiles(directory=STATIC),
    name="static",
)


@app.get("/", include_in_schema=False)
def guest_page() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/staff", include_in_schema=False)
def staff_page() -> FileResponse:
    return FileResponse(STATIC / "staff.html")