// Дашборд Застройщика — вкладки «Контакты»/«Сделки», загрузка Excel, графики
const PALETTE = ["#2563eb", "#7c3aed", "#06b6d4", "#16a34a", "#f59e0b", "#ef4444", "#0ea5e9", "#a855f7", "#14b8a6"];

Chart.defaults.font.family = "Inter, system-ui, sans-serif";
Chart.defaults.color = "#475569";
Chart.defaults.plugins.legend.labels.boxWidth = 12;
Chart.defaults.plugins.legend.labels.boxHeight = 12;

let charts = [];          // активные экземпляры Chart (для уничтожения при перерисовке)
let currentTab = "contacts";

const fmtMoney = (n) => new Intl.NumberFormat("ru-RU").format(Math.round(n)) + " ₽";

// Конфигурация двух датасетов
const DATASETS = {
  contacts: {
    label: "Контакты",
    which: "контакты",
    kpi: (k) => [
      ["Всего контактов", k.total],
      ["Со сделкой", `${k.with_deal_pct}%`, `${k.with_deal} из ${k.total}`],
      ["Лиды со звонка", `${k.from_call_pct}%`, `${k.from_call} контактов`],
      ["В среднем в день", k.avg_per_day],
      ["С телефоном", `${k.with_phone_pct}%`],
      ["С активной задачей", k.with_task],
      ["Менеджеров", k.managers],
    ],
    charts: (c) => [
      { t: "Новые контакты по дням", id: "by_day", kind: "line", d: c.by_day, span: true },
      { t: "Контакты по менеджерам", id: "by_manager", kind: "barh", d: c.by_manager, color: 1 },
      { t: "Источники лидов", id: "by_source", kind: "donut", d: c.by_source },
      { t: "Конверсия в сделку", id: "deal_conversion", kind: "donut", d: c.deal_conversion, colors: [3, -1] },
      { t: "Тип лида", id: "lead_type", kind: "donut", d: c.lead_type, colors: [0, -1] },
      { t: "Заполненность телефонов", id: "phone_fill", kind: "donut", d: c.phone_fill, colors: [2, -1] },
      { t: "Кто создал контакты", id: "by_creator", kind: "barh", d: c.by_creator, color: 4 },
      { t: "Активность менеджеров", id: "editor_activity", kind: "barh", d: c.editor_activity, color: 5 },
    ],
  },
  deals: {
    label: "Сделки",
    which: "сделки",
    kpi: (k) => [
      ["Всего сделок", k.total],
      ["Активных", `${k.active_pct}%`, `${k.active} в работе`],
      ["Воронка", k.pipeline],
      ["Сумма бюджета", k.budget_sum > 0 ? fmtMoney(k.budget_sum) : "—"],
      ["Со звонка (beeline)", `${k.from_call_pct}%`, `${k.from_call} сделок`],
      ["С активной задачей", k.with_task],
      ["Этапов / менеджеров", `${k.stages} / ${k.managers}`],
    ],
    charts: (c) => {
      const list = [
        { t: "Воронка по этапам сделки", id: "funnel", kind: "barh", d: c.funnel, color: 0, span: true },
        { t: "Сделки по менеджерам", id: "by_manager", kind: "donut", d: c.by_manager },
        { t: "Источники сделок", id: "by_source", kind: "donut", d: c.by_source },
        { t: "Новые сделки по дням", id: "by_day", kind: "line", d: c.by_day },
        { t: "Запланированные задачи", id: "task_split", kind: "donut", d: c.task_split, colors: [3, -1] },
      ];
      if (c.budget_by_stage && c.budget_by_stage.labels.length)
        list.push({ t: "Бюджет по этапам", id: "budget_by_stage", kind: "barh", d: c.budget_by_stage, color: 6, money: true });
      return list;
    },
  },
};

// ---- Загрузка и рендер ----
async function loadTab(tab) {
  currentTab = tab;
  const ds = DATASETS[tab];
  document.getElementById("dataset-label").textContent = ds.label;
  document.getElementById("empty-which").textContent = ds.which;
  setStatus("загрузка…");

  const res = await fetch(`/api/dashboard/${tab}`);
  const data = await res.json();
  render(data, ds);
}

function setStatus(text, ok = false) {
  const el = document.getElementById("data-status");
  el.textContent = text;
  el.classList.toggle("ok", ok);
}

function render(data, ds) {
  destroyCharts();
  const kpiEl = document.getElementById("kpi");
  const chartsEl = document.getElementById("charts");
  const hint = document.getElementById("empty-hint");

  if (data.empty) {
    kpiEl.innerHTML = "";
    chartsEl.innerHTML = "";
    hint.hidden = false;
    setStatus("данные не загружены");
    document.getElementById("period").textContent = "—";
    return;
  }
  hint.hidden = true;
  setStatus("данные загружены ✓", true);

  // KPI
  kpiEl.innerHTML = ds.kpi(data.kpi).map(([lbl, val, sub]) =>
    `<div class="kpi"><div class="val">${val}</div><div class="lbl">${lbl}</div>${sub ? `<div class="sub">${sub}</div>` : ""}</div>`
  ).join("");

  // Период из by_day
  const bd = data.charts.by_day;
  document.getElementById("period").textContent =
    bd && bd.labels.length ? `Период: ${bd.labels[0]} — ${bd.labels[bd.labels.length - 1]}` : "—";

  // Charts
  const specs = ds.charts(data.charts);
  chartsEl.innerHTML = specs.map((s) =>
    `<div class="card${s.span ? " span-2" : ""}"><h3>${s.t}</h3><canvas id="cv_${s.id}"></canvas></div>`
  ).join("");
  specs.forEach(drawChart);
}

function destroyCharts() {
  charts.forEach((c) => c.destroy());
  charts = [];
}

function color(i) { return i < 0 ? "#e2e8f0" : PALETTE[i % PALETTE.length]; }

function drawChart(s) {
  const ctx = document.getElementById(`cv_${s.id}`);
  const moneyTick = s.money ? { ticks: { callback: (v) => new Intl.NumberFormat("ru-RU").format(v) } } : {};

  if (s.kind === "line") {
    const g = ctx.getContext("2d").createLinearGradient(0, 0, 0, 240);
    g.addColorStop(0, "rgba(37,99,235,.35)"); g.addColorStop(1, "rgba(37,99,235,0)");
    charts.push(new Chart(ctx, {
      type: "line",
      data: { labels: s.d.labels, datasets: [{ data: s.d.values, fill: true, backgroundColor: g, borderColor: "#2563eb", borderWidth: 2.5, tension: .35, pointRadius: 3, pointBackgroundColor: "#2563eb" }] },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, grid: { color: "#f1f5f9" } }, x: { grid: { display: false } } } },
    }));
  } else if (s.kind === "donut") {
    const cols = s.colors ? s.colors.map(color) : PALETTE;
    charts.push(new Chart(ctx, {
      type: "doughnut",
      data: { labels: s.d.labels, datasets: [{ data: s.d.values, backgroundColor: cols, borderWidth: 2, borderColor: "#fff" }] },
      options: { responsive: true, maintainAspectRatio: false, cutout: "62%", plugins: { legend: { position: "bottom" } } },
    }));
  } else { // barh / bar
    const horizontal = s.kind === "barh";
    charts.push(new Chart(ctx, {
      type: "bar",
      data: { labels: s.d.labels, datasets: [{ data: s.d.values, backgroundColor: color(s.color ?? 0), borderRadius: 8, maxBarThickness: 46 }] },
      options: {
        indexAxis: horizontal ? "y" : "x", responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false }, tooltip: s.money ? { callbacks: { label: (i) => fmtMoney(i.parsed.x ?? i.parsed.y) } } : {} },
        scales: { x: { beginAtZero: true, grid: { color: "#f1f5f9" }, ...(horizontal ? moneyTick : {}) }, y: { grid: { display: false } } },
      },
    }));
  }
}

// ---- Кнопка загрузки Excel ----
document.getElementById("file-input").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const btn = document.querySelector(".btn-upload");
  btn.classList.add("loading");
  setStatus("загрузка файла…");
  try {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`/api/upload/${currentTab}`, { method: "POST", body: fd });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `Ошибка ${res.status}`);
    }
    render(await res.json(), DATASETS[currentTab]);
  } catch (err) {
    setStatus("ошибка: " + err.message);
    alert("Не удалось загрузить файл: " + err.message);
  } finally {
    btn.classList.remove("loading");
    e.target.value = "";
  }
});

// ---- Переключение вкладок ----
document.querySelectorAll(".tab").forEach((t) =>
  t.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((x) => x.classList.remove("active"));
    t.classList.add("active");
    loadTab(t.dataset.tab);
  })
);

loadTab("contacts");
