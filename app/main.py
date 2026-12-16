"""FastAPI entrypoint for SiteSaathi."""

from fastapi import FastAPI

app = FastAPI(title="SiteSaathi")


@app.get("/health")
def health() -> dict[str, str]:
    """Basic health check endpoint."""
    return {"status": "ok"}
