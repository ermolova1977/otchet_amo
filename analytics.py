"""
Разбор выгрузок amoCRM (контакты и сделки) и расчёт агрегатов для дашборда.

Все цифры считаются из Excel-файлов в папке data/ (пути относительные,
вычисляются от расположения этого модуля — переносимо на любой хостинг).
Файлы можно загрузить через интерфейс дашборда (кнопки «Загрузить Excel»).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

# Папка с данными — относительно расположения модуля (без абсолютных путей).
DATA_DIR = Path(__file__).resolve().parent / "data"
CONTACTS_FILE = DATA_DIR / "amocrm_contacts.xlsx"
DEALS_FILE = DATA_DIR / "amocrm_deals.xlsx"

# ---- Колонки выгрузки КОНТАКТОВ ----
C_ID = "ID"
C_CREATED = "Дата создания"
C_UPDATED = "Дата изменения"
C_RESP = "Ответственный"
C_CREATOR = "Создатель"
C_EDITOR = "Автор изменения"
C_TAGS = "Теги"
C_DEALS = "Сделки"
C_TASK = "Ближайшая задача"
C_MOBILE = "Мобильный телефон"
C_WORK = "Рабочий телефон"

# ---- Колонки выгрузки СДЕЛОК ----
D_ID = "ID"
D_NAME = "Название сделки"
D_RESP = "Ответственный"
D_STAGE = "Этап сделки"
D_PIPELINE = "Воронка"
D_BUDGET = "Бюджет"
D_CREATED = "Дата создания"
D_CLOSED = "Дата закрытия"
D_TAGS = "Теги сделки"
D_TASK = "Ближайшая задача"


def _has(series: pd.Series) -> pd.Series:
    """Маска «значение заполнено» (не NaN и не пустая строка)."""
    return series.notna() & (series.astype(str).str.strip() != "")


def _parse_dates(df: pd.DataFrame, cols: tuple[str, ...]) -> pd.DataFrame:
    for col in cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce", dayfirst=True)
    return df


def _counts(df: pd.DataFrame, col: str, top: int | None = None) -> dict:
    if col not in df.columns:
        return {"labels": [], "values": []}
    vc = df[col][_has(df[col])].value_counts()
    if top:
        vc = vc.head(top)
    return {"labels": [str(i) for i in vc.index], "values": [int(v) for v in vc.values]}


def _by_day(df: pd.DataFrame, col: str) -> dict:
    if col not in df.columns:
        return {"labels": [], "values": []}
    s = df[col].dropna()
    if s.empty:
        return {"labels": [], "values": []}
    daily = s.dt.date.value_counts().sort_index()
    return {
        "labels": [d.strftime("%d.%m") for d in daily.index],
        "values": [int(v) for v in daily.values],
    }


# ======================= КОНТАКТЫ =======================
def build_contacts_data(path: Path = CONTACTS_FILE) -> dict:
    if not Path(path).exists():
        return {"empty": True, "kpi": {}, "charts": {}}
    df = _parse_dates(pd.read_excel(path), (C_CREATED, C_UPDATED))
    total = int(len(df))
    if total == 0:
        return {"empty": True, "kpi": {}, "charts": {}}

    has_deal = _has(df[C_DEALS]) if C_DEALS in df else pd.Series(False, index=df.index)
    from_call = (
        df[C_DEALS].astype(str).str.contains("по звонку", case=False, na=False)
        if C_DEALS in df else pd.Series(False, index=df.index)
    )
    has_phone = (_has(df[C_MOBILE]) if C_MOBILE in df else False) | (
        _has(df[C_WORK]) if C_WORK in df else False
    )
    has_task = _has(df[C_TASK]) if C_TASK in df else pd.Series(False, index=df.index)

    by_day = _by_day(df, C_CREATED)
    avg_per_day = 0.0
    if C_CREATED in df and df[C_CREATED].notna().any():
        created = df[C_CREATED].dropna()
        span = max((created.max() - created.min()).days + 1, 1)
        avg_per_day = round(total / span, 1)

    kpi = {
        "total": total,
        "with_deal": int(has_deal.sum()),
        "with_deal_pct": round(100 * has_deal.sum() / total, 1),
        "from_call": int(from_call.sum()),
        "from_call_pct": round(100 * from_call.sum() / total, 1),
        "with_phone_pct": round(100 * has_phone.sum() / total, 1),
        "with_task": int(has_task.sum()),
        "managers": int(df[C_RESP].nunique()) if C_RESP in df else 0,
        "avg_per_day": avg_per_day,
    }
    charts = {
        "by_day": by_day,
        "by_manager": _counts(df, C_RESP),
        "by_source": _counts(df, C_TAGS, top=8),
        "by_creator": _counts(df, C_CREATOR),
        "lead_type": {"labels": ["Со звонка", "Прочие"],
                      "values": [int(from_call.sum()), int(total - from_call.sum())]},
        "deal_conversion": {"labels": ["Есть сделка", "Без сделки"],
                            "values": [int(has_deal.sum()), int(total - has_deal.sum())]},
        "phone_fill": {"labels": ["Телефон есть", "Телефона нет"],
                       "values": [int(has_phone.sum()), int(total - has_phone.sum())]},
        "editor_activity": _counts(df, C_EDITOR, top=8),
    }
    return {"empty": False, "kpi": kpi, "charts": charts}


# ======================= СДЕЛКИ =======================
def build_deals_data(path: Path = DEALS_FILE) -> dict:
    if not Path(path).exists():
        return {"empty": True, "kpi": {}, "charts": {}}
    df = _parse_dates(pd.read_excel(path), (D_CREATED,))
    total = int(len(df))
    if total == 0:
        return {"empty": True, "kpi": {}, "charts": {}}

    # Бюджет
    budget = pd.to_numeric(df[D_BUDGET], errors="coerce").fillna(0) if D_BUDGET in df else pd.Series(0, index=df.index)
    budget_sum = float(budget.sum())
    budget_avg = round(float(budget[budget > 0].mean()), 0) if (budget > 0).any() else 0.0

    # Активные/закрытые: «Дата закрытия» = «не закрыта» (текст) → активна
    if D_CLOSED in df:
        closed_txt = df[D_CLOSED].astype(str).str.strip().str.lower()
        is_open = closed_txt.isin(["не закрыта", "nan", ""])
    else:
        is_open = pd.Series(True, index=df.index)
    active = int(is_open.sum())

    from_call = (df[D_TAGS].astype(str).str.contains("beeline", case=False, na=False)
                 if D_TAGS in df else pd.Series(False, index=df.index))
    has_task = _has(df[D_TASK]) if D_TASK in df else pd.Series(False, index=df.index)

    # Бюджет по этапам (если есть суммы)
    budget_by_stage = {"labels": [], "values": []}
    if D_STAGE in df and budget_sum > 0:
        g = budget.groupby(df[D_STAGE]).sum().sort_values(ascending=False)
        budget_by_stage = {"labels": [str(i) for i in g.index], "values": [float(v) for v in g.values]}

    kpi = {
        "total": total,
        "active": active,
        "active_pct": round(100 * active / total, 1),
        "budget_sum": budget_sum,
        "budget_avg": budget_avg,
        "stages": int(df[D_STAGE].nunique()) if D_STAGE in df else 0,
        "managers": int(df[D_RESP].nunique()) if D_RESP in df else 0,
        "from_call": int(from_call.sum()),
        "from_call_pct": round(100 * from_call.sum() / total, 1),
        "with_task": int(has_task.sum()),
        "pipeline": str(df[D_PIPELINE].dropna().iloc[0]) if (D_PIPELINE in df and df[D_PIPELINE].notna().any()) else "—",
    }
    charts = {
        "funnel": _counts(df, D_STAGE),            # этапы воронки
        "by_manager": _counts(df, D_RESP),
        "by_source": _counts(df, D_TAGS, top=8),
        "by_day": _by_day(df, D_CREATED),
        "budget_by_stage": budget_by_stage,
        "task_split": {"labels": ["С задачей", "Без задачи"],
                       "values": [int(has_task.sum()), int(total - has_task.sum())]},
    }
    return {"empty": False, "kpi": kpi, "charts": charts}


# ======================= PostgreSQL (опционально) =======================
def sync_to_postgres(database_url: str) -> dict:
    """Заливает контакты и сделки в PostgreSQL (idempotent). Возвращает счётчики."""
    import psycopg2

    result = {"contacts": 0, "deals": 0}
    conn = psycopg2.connect(database_url)
    try:
        with conn, conn.cursor() as cur:
            if CONTACTS_FILE.exists():
                result["contacts"] = _sync_contacts(cur)
            if DEALS_FILE.exists():
                result["deals"] = _sync_deals(cur)
        return result
    finally:
        conn.close()


def _sync_contacts(cur) -> int:
    df = _parse_dates(pd.read_excel(CONTACTS_FILE), (C_CREATED, C_UPDATED))
    cur.execute(
        """CREATE TABLE IF NOT EXISTS contacts (
            id BIGINT PRIMARY KEY, created_at TIMESTAMP, updated_at TIMESTAMP,
            responsible TEXT, creator TEXT, editor TEXT, tags TEXT,
            deals TEXT, next_task TEXT, mobile_phone TEXT, work_phone TEXT)"""
    )
    for _, r in df.iterrows():
        cur.execute(
            """INSERT INTO contacts (id, created_at, updated_at, responsible, creator,
                   editor, tags, deals, next_task, mobile_phone, work_phone)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (id) DO UPDATE SET updated_at=EXCLUDED.updated_at,
                   responsible=EXCLUDED.responsible, deals=EXCLUDED.deals""",
            (_int(r.get(C_ID)), _dt(r.get(C_CREATED)), _dt(r.get(C_UPDATED)),
             _s(r.get(C_RESP)), _s(r.get(C_CREATOR)), _s(r.get(C_EDITOR)),
             _s(r.get(C_TAGS)), _s(r.get(C_DEALS)), _s(r.get(C_TASK)),
             _s(r.get(C_MOBILE)), _s(r.get(C_WORK))),
        )
    return len(df)


def _sync_deals(cur) -> int:
    df = _parse_dates(pd.read_excel(DEALS_FILE), (D_CREATED,))
    cur.execute(
        """CREATE TABLE IF NOT EXISTS deals (
            id BIGINT PRIMARY KEY, name TEXT, responsible TEXT, stage TEXT,
            pipeline TEXT, budget NUMERIC, created_at TIMESTAMP,
            closed TEXT, tags TEXT, next_task TEXT)"""
    )
    for _, r in df.iterrows():
        cur.execute(
            """INSERT INTO deals (id, name, responsible, stage, pipeline, budget,
                   created_at, closed, tags, next_task)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (id) DO UPDATE SET stage=EXCLUDED.stage,
                   budget=EXCLUDED.budget, closed=EXCLUDED.closed""",
            (_int(r.get(D_ID)), _s(r.get(D_NAME)), _s(r.get(D_RESP)), _s(r.get(D_STAGE)),
             _s(r.get(D_PIPELINE)), _num(r.get(D_BUDGET)), _dt(r.get(D_CREATED)),
             _s(r.get(D_CLOSED)), _s(r.get(D_TAGS)), _s(r.get(D_TASK))),
        )
    return len(df)


def _s(v):
    return None if pd.isna(v) else str(v).strip()


def _int(v):
    return None if pd.isna(v) else int(v)


def _num(v):
    n = pd.to_numeric(v, errors="coerce")
    return None if pd.isna(n) else float(n)


def _dt(v):
    if pd.isna(v):
        return None
    return v.to_pydatetime() if hasattr(v, "to_pydatetime") else v
