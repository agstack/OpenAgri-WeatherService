"""The entry point uvicorn loads: sets up logging and builds the application."""

from fastapi import FastAPI

from src.core import app, log, config

log.setup_logging(config.LOGGING_LEVEL)

def create_app() -> FastAPI:
    """The FastAPI application with its start-up work (see core/app.py)."""
    return app.Application()
