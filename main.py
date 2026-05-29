"""
Дашборд для Застройщика на данных контактов из amoCRM.

Точка входа для хостинга: main.py (FastAPI).
Приложение слушает порт из переменной окружения PORT.
Если задан DATABASE_URL (PostgreSQL) — данные синхронизируются в БД,
иначе аналитика считается напрямую из Excel-выгрузки в папке data/.
"""
import os
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from analytics import build_dashboard_data, sync_to_postgres

# .env генерируется хостингом автоматически (PORT, DATABASE_URL).
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DATA_FILE = BASE_DIR / "data" / "amocrm_contacts.xlsx"


@asynccontextmanager
async def lifespan(_: FastAPI):
    """При старте пробуем загрузить данные в PostgreSQL, если он доступен."""
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        try:
            rows = sync_to_postgres(DATA_FILE, database_url)
            print(f"[startup] Синхронизировано контактов в PostgreSQL: {rows}")
        except Exception as exc:  # БД не критична — дашборд работает и из Excel
            print(f"[startup] PostgreSQL недоступен, работаем из Excel: {exc}")
    else:
        print("[startup] DATABASE_URL не задан — аналитика считается из Excel.")
    yield


app = FastAPI(title="Дашборд Застройщика — amoCRM", version="1.0.0", lifespan=lifespan)


@app.get("/api/dashboard")
def api_dashboard() -> JSONResponse:
    """Все агрегаты для дашборда одним JSON-ответом."""
    data = build_dashboard_data(DATA_FILE)
    return JSONResponse(data)


@app.get("/api/health")
def api_health() -> dict:
    return {"status": "ok", "data_file_exists": DATA_FILE.exists()}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


# Статика (css/js) — отдаётся по /static/...
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
