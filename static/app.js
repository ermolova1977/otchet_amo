// Дашборд Застройщика — отрисовка KPI и графиков по данным amoCRM
const PALETTE = ["#2563eb", "#7c3aed", "#06b6d4", "#16a34a", "#f59e0b", "#ef4444", "#0ea5e9", "#a855f7"];

Chart.defaults.font.family = "Inter, system-ui, sans-serif";
Chart.defaults.color = "#475569";
Chart.defaults.plugins.legend.labels.boxWidth = 12;
Chart.defaults.plugins.legend.labels.boxHeight = 12;

async function load() {
  const res = await fetch("/api/dashboard");
  const data = await res.json();
  renderKPI(data.kpi);
  renderCharts(data.charts);
  renderPeriod(data.charts.by_day);
}

function renderPeriod(byDay) {
  const el = document.getElementById("period");
  if (byDay && byDay.labels.length) {
    el.textContent = `Период: ${byDay.labels[0]} — ${byDay.labels[byDay.labels.length - 1]}`;
  }
}

function kpiCard(val, lbl, sub) {
  return `<div class="kpi"><div class="val">${val}</div><div class="lbl">${lbl}</div>${
    sub ? `<div class="sub">${sub}</div>` : ""
  }</div>`;
}

function renderKPI(k) {
  document.getElementById("kpi").innerHTML = [
    kpiCard(k.total, "Всего контактов"),
    kpiCard(`${k.with_deal_pct}%`, "Со сделкой", `${k.with_deal} из ${k.total}`),
    kpiCard(`${k.from_call_pct}%`, "Лиды со звонка", `${k.from_call} контактов`),
    kpiCard(k.avg_per_day, "В среднем в день"),
    kpiCard(`${k.with_phone_pct}%`, "С телефоном"),
    kpiCard(k.with_task, "С активной задачей"),
    kpiCard(k.managers, "Менеджеров в работе"),
  ].join("");
}

function bar(id, d, color = PALETTE[0], horizontal = false) {
  new Chart(document.getElementById(id), {
    type: "bar",
    data: {
      labels: d.labels,
      datasets: [{ data: d.values, backgroundColor: color, borderRadius: 8, maxBarThickness: 46 }],
    },
    options: {
      indexAxis: horizontal ? "y" : "x",
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: { y: { beginAtZero: true, grid: { color: "#f1f5f9" } }, x: { grid: { display: false } } },
    },
  });
}

function line(id, d) {
  const ctx = document.getElementById(id).getContext("2d");
  const grad = ctx.createLinearGradient(0, 0, 0, 240);
  grad.addColorStop(0, "rgba(37,99,235,.35)");
  grad.addColorStop(1, "rgba(37,99,235,0)");
  new Chart(ctx, {
    type: "line",
    data: {
      labels: d.labels,
      datasets: [{
        data: d.values, fill: true, backgroundColor: grad,
        borderColor: "#2563eb", borderWidth: 2.5, tension: .35,
        pointRadius: 3, pointBackgroundColor: "#2563eb",
      }],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: { y: { beginAtZero: true, grid: { color: "#f1f5f9" } }, x: { grid: { display: false } } },
    },
  });
}

function donut(id, d, colors = PALETTE) {
  new Chart(document.getElementById(id), {
    type: "doughnut",
    data: { labels: d.labels, datasets: [{ data: d.values, backgroundColor: colors, borderWidth: 2, borderColor: "#fff" }] },
    options: {
      responsive: true, maintainAspectRatio: false, cutout: "62%",
      plugins: { legend: { position: "bottom" } },
    },
  });
}

function renderCharts(c) {
  line("chartByDay", c.by_day);
  bar("chartByManager", c.by_manager, PALETTE[1], true);
  donut("chartBySource", c.by_source);
  donut("chartDeal", c.deal_conversion, [PALETTE[3], "#e2e8f0"]);
  donut("chartLeadType", c.lead_type, [PALETTE[0], "#e2e8f0"]);
  donut("chartPhone", c.phone_fill, [PALETTE[2], "#e2e8f0"]);
  bar("chartCreator", c.by_creator, PALETTE[4], true);
  bar("chartEditor", c.editor_activity, PALETTE[5], true);
}

load();
