"""
Дашборд для Застройщика на данных amoCRM (контакты + сделки).

Точка входа для хостинга: main.py (FastAPI).
Приложение слушает порт из переменной окружения PORT.
Данные загружаются через интерфейс (кнопки «Загрузить Excel») и сохраняются
в папку data/ (относительный путь). Если задан DATABASE_URL (PostgreSQL),
данные дополнительно синхронизируются в БД.
"""
import os
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import analytics
from analytics import (
    CONTACTS_FILE,
    DATA_DIR,
    DEALS_FILE,
    build_contacts_data,
    build_deals_data,
    sync_to_postgres,
)

# .env генерируется хостингом автоматически (PORT, DATABASE_URL).
load_dotenv()

# Все пути относительные — вычисляются от расположения файла.
BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

ALLOWED_EXT = {".xlsx", ".xls"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    DATA_DIR.mkdir(exist_ok=True)
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        try:
            res = sync_to_postgres(database_url)
            print(f"[startup] Синхронизировано в PostgreSQL: {res}")
        except Exception as exc:  # БД не критична — дашборд работает и из Excel
            print(f"[startup] PostgreSQL недоступен, работаем из Excel: {exc}")
    else:
        print("[startup] DATABASE_URL не задан — аналитика считается из Excel.")
    yield


app = FastAPI(title="Дашборд Застройщика — amoCRM", version="2.0.0", lifespan=lifespan)


def _save_upload(file: UploadFile, dest: Path) -> None:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, f"Нужен файл Excel ({', '.join(sorted(ALLOWED_EXT))}), получен: {ext or '—'}")
    DATA_DIR.mkdir(exist_ok=True)
    data = file.file.read()
    dest.write_bytes(data)


# -------- Контакты --------
@app.get("/api/dashboard/contacts")
def api_contacts() -> JSONResponse:
    return JSONResponse(build_contacts_data())


@app.post("/api/upload/contacts")
async def upload_contacts(file: UploadFile = File(...)) -> JSONResponse:
    _save_upload(file, CONTACTS_FILE)
    _maybe_sync()
    return JSONResponse(build_contacts_data())


# -------- Сделки --------
@app.get("/api/dashboard/deals")
def api_deals() -> JSONResponse:
    return JSONResponse(build_deals_data())


@app.post("/api/upload/deals")
async def upload_deals(file: UploadFile = File(...)) -> JSONResponse:
    _save_upload(file, DEALS_FILE)
    _maybe_sync()
    return JSONResponse(build_deals_data())


def _maybe_sync() -> None:
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        try:
            sync_to_postgres(database_url)
        except Exception as exc:
            print(f"[upload] Синхронизация в PostgreSQL пропущена: {exc}")


@app.get("/api/health")
def api_health() -> dict:
    return {
        "status": "ok",
        "contacts_loaded": CONTACTS_FILE.exists(),
        "deals_loaded": DEALS_FILE.exists(),
    }


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
