from fastapi import FastAPI
from fastapi.responses import JSONResponse

from db import session

app = FastAPI(title="Fee Refund Assistant")


@app.get("/health")
def health() -> JSONResponse:
    db_ok = session.database_is_up()
    return JSONResponse(
        status_code=200 if db_ok else 503,
        content={"status": "ok" if db_ok else "degraded", "database": "ok" if db_ok else "down"},
    )
