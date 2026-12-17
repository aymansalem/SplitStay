import os
import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from supabase import create_client, Client


# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# Application
app = FastAPI(title="SplitStay API")


# Frontend access
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://aymansalem.github.io"
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


# Supabase connection
def get_supabase() -> Client:
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")

    if not url or not key:
        raise HTTPException(
            status_code=503,
            detail="Supabase connection is not configured."
        )

    return create_client(url, key)


# Root endpoint
@app.get("/")
def home():
    return {
        "message": "SplitStay API is running."
    }


# Health check
@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "SplitStay API"
    }


# Retrieve active hotels
@app.get("/hotels")
def get_hotels():
    try:
        supabase = get_supabase()

        result = (
            supabase.table("hotels")
            .select(
                "id, name, location, description, image_url"
            )
            .eq("active", True)
            .execute()
        )

        return {
            "hotels": result.data
        }

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("Supabase hotels query failed")

        raise HTTPException(
            status_code=500,
            detail="Could not retrieve hotels."
        ) from error