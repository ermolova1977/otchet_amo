"""
Разбор выгрузки контактов amoCRM и расчёт агрегатов для дашборда.

Все цифры считаются из Excel-файла (data/amocrm_contacts.xlsx).
Дополнительно умеет заливать «сырые» контакты в PostgreSQL (DATABASE_URL).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

# Названия колонок в выгрузке amoCRM
COL_ID = "ID"
COL_CREATED = "Дата создания"
COL_UPDATED = "Дата изменения"
COL_RESP = "Ответственный"
COL_CREATOR = "Создатель"
COL_EDITOR = "Автор изменения"
COL_TAGS = "Теги"
COL_DEALS = "Сделки"
COL_TASK = "Ближайшая задача"
COL_MOBILE = "Мобильный телефон"
COL_WORK = "Рабочий телефон"


def _load_df(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path)
    # Даты в формате '29.05.2026 15:52:19' (день первым).
    for col in (COL_CREATED, COL_UPDATED):
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce", dayfirst=True)
    return df


def _has(series: pd.Series) -> pd.Series:
    """Маска «значение заполнено» (не NaN и не пустая строка)."""
    return series.notna() & (series.astype(str).str.strip() != "")


def build_dashboard_data(path: Path) -> dict:
    df = _load_df(path)
    total = int(len(df))
    if total == 0:
        return {"kpi": {}, "charts": {}}

    has_deal = _has(df[COL_DEALS]) if COL_DEALS in df else pd.Series(False, index=df.index)
    # Лиды со звонка — в названии сделки есть «по звонку».
    from_call = (
        df[COL_DEALS].astype(str).str.contains("по звонку", case=False, na=False)
        if COL_DEALS in df
        else pd.Series(False, index=df.index)
    )
    has_phone = (_has(df[COL_MOBILE]) if COL_MOBILE in df else False) | (
        _has(df[COL_WORK]) if COL_WORK in df else False
    )
    has_task = _has(df[COL_TASK]) if COL_TASK in df else pd.Series(False, index=df.index)

    # --- Динамика новых контактов по дням ---
    by_day_labels: list[str] = []
    by_day_values: list[int] = []
    avg_per_day = 0.0
    if COL_CREATED in df:
        created = df[COL_CREATED].dropna()
        if not created.empty:
            daily = created.dt.date.value_counts().sort_index()
            by_day_labels = [d.strftime("%d.%m") for d in daily.index]
            by_day_values = [int(v) for v in daily.values]
            span_days = max((created.max() - created.min()).days + 1, 1)
            avg_per_day = round(total / span_days, 1)

    def _counts(col: str, top: int | None = None) -> dict:
        if col not in df:
            return {"labels": [], "values": []}
        vc = df[col][_has(df[col])].value_counts()
        if top:
            vc = vc.head(top)
        return {"labels": [str(i) for i in vc.index], "values": [int(v) for v in vc.values]}

    kpi = {
        "total": total,
        "with_deal": int(has_deal.sum()),
        "with_deal_pct": round(100 * has_deal.sum() / total, 1),
        "from_call": int(from_call.sum()),
        "from_call_pct": round(100 * from_call.sum() / total, 1),
        "with_phone_pct": round(100 * has_phone.sum() / total, 1),
        "with_task": int(has_task.sum()),
        "managers": int(df[COL_RESP].nunique()) if COL_RESP in df else 0,
        "avg_per_day": avg_per_day,
    }

    charts = {
        "by_day": {"labels": by_day_labels, "values": by_day_values},
        "by_manager": _counts(COL_RESP),
        "by_source": _counts(COL_TAGS, top=8),
        "by_creator": _counts(COL_CREATOR),
        "lead_type": {
            "labels": ["Со звонка", "Прочие"],
            "values": [int(from_call.sum()), int(total - from_call.sum())],
        },
        "deal_conversion": {
            "labels": ["Есть сделка", "Без сделки"],
            "values": [int(has_deal.sum()), int(total - has_deal.sum())],
        },
        "phone_fill": {
            "labels": ["Телефон есть", "Телефона нет"],
            "values": [int(has_phone.sum()), int(total - has_phone.sum())],
        },
        "editor_activity": _counts(COL_EDITOR, top=8),
    }

    return {"kpi": kpi, "charts": charts}


def sync_to_postgres(path: Path, database_url: str) -> int:
    """Заливает сырые контакты в таблицу contacts (idempotent). Возвращает кол-во строк."""
    import psycopg2

    df = _load_df(path)
    keep = [c for c in (COL_ID, COL_CREATED, COL_UPDATED, COL_RESP, COL_CREATOR,
                        COL_EDITOR, COL_TAGS, COL_DEALS, COL_TASK, COL_MOBILE, COL_WORK)
            if c in df.columns]
    df = df[keep]

    conn = psycopg2.connect(database_url)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS contacts (
                    id           BIGINT PRIMARY KEY,
                    created_at   TIMESTAMP,
                    updated_at   TIMESTAMP,
                    responsible  TEXT,
                    creator      TEXT,
                    editor       TEXT,
                    tags         TEXT,
                    deals        TEXT,
                    next_task    TEXT,
                    mobile_phone TEXT,
                    work_phone   TEXT
                )
                """
            )
            for _, r in df.iterrows():
                cur.execute(
                    """
                    INSERT INTO contacts
                        (id, created_at, updated_at, responsible, creator, editor,
                         tags, deals, next_task, mobile_phone, work_phone)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (id) DO UPDATE SET
                        updated_at = EXCLUDED.updated_at,
                        responsible = EXCLUDED.responsible,
                        deals = EXCLUDED.deals
                    """,
                    (
                        int(r.get(COL_ID)) if pd.notna(r.get(COL_ID)) else None,
                        _none(r.get(COL_CREATED)),
                        _none(r.get(COL_UPDATED)),
                        _str(r.get(COL_RESP)),
                        _str(r.get(COL_CREATOR)),
                        _str(r.get(COL_EDITOR)),
                        _str(r.get(COL_TAGS)),
                        _str(r.get(COL_DEALS)),
                        _str(r.get(COL_TASK)),
                        _str(r.get(COL_MOBILE)),
                        _str(r.get(COL_WORK)),
                    ),
                )
        return len(df)
    finally:
        conn.close()


def _str(v):
    return None if pd.isna(v) else str(v).strip()


def _none(v):
    return None if pd.isna(v) else v.to_pydatetime() if hasattr(v, "to_pydatetime") else v
