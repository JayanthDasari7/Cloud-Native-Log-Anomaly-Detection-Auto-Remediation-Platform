"use strict";
const $ = (id) => document.getElementById(id);
const icons = {
  external:
    "M14 4h6v6M20 4 10 14M10 5H5a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1v-5",
  clock: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 6v6l4 2",
  error: "M12 3 1.7 21h20.6L12 3Zm0 6v5m0 3v.2",
  latency: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2",
  cpu: "M5 5h14v14H5ZM9 9h6v6H9ZM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
  memory: "M3 5h18v13H3ZM7 9v5m5-5v5m5-5v5M7 18v2m5-2v2m5-2v2",
  pulse: "M2 12h5l3-8 4 16 3-8h5",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  x: "M6 6l12 12M6 18 18 6",
  right: "M9 5l7 7-7 7",
};
function icon(key) {
  return (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' +
    icons[key] +
    '"/></svg>'
  );
}
document
  .querySelectorAll("[data-icon]")
  .forEach((i) => (i.innerHTML = icon(i.dataset.icon)));
const metrics = {
  error: ["5xx error rate", "#df456b"],
  latency: ["P95 latency", "#4254e4"],
  cpu: ["CPU usage", "#8652d8"],
  memory: ["Memory usage", "#0b988a"],
};
let data = null,
  selected = "latency",
  page = 0,
  currentId = null,
  offline = false;
const full = () => location.hash === "#incidents";
const date = (t) => new Date(t * 1000);
const stamp = (t) => date(t).toLocaleTimeString([], { hour12: false });
const short = (t) =>
  date(t).toLocaleTimeString([], {
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
  });
const when = (t) =>
  date(t).toLocaleDateString([], { month: "short", day: "numeric" }) +
  " · " +
  stamp(t);
function unit(k) {
  return k === "latency" ? "ms" : "%";
}
function scale(k, v) {
  return v * (k === "latency" ? 1000 : 100);
}
function value(k, v) {
  return v == null
    ? "—"
    : String(+scale(k, v).toFixed(k === "latency" ? 0 : 1));
}
function duration(t) {
  if (t == null) return "—";
  return t < 60
    ? t.toFixed(1) + " s"
    : Math.floor(t / 60) + "m " + Math.floor(t % 60) + "s";
}
function escapeText(s) {
  const node = document.createElement("span");
  node.textContent = s;
  return node.innerHTML;
}
function statusRow(r) {
  if (r.recovered_at) return ["good", "Resolved"];
  if (r.result === "running") return ["warn", "Remediating"];
  if (r.result === "succeeded") return ["warn", "Verifying"];
  return ["bad", "Open"];
}
function badge(r) {
  const [cls, label] = statusRow(r);
  return '<span class="badge ' + cls + '">' + label + "</span>";
}
function outcome(r) {
  const action =
    { reset: "Fault reset", restart: "Rollout restart", scale: "Scale to two" }[
      r.action
    ] || "Alert only";
  const labels = {
    running: "Running Ansible",
    succeeded: action + " succeeded",
    failed: "Playbook failed",
    interrupted: "Action interrupted",
    cooldown: "Cooldown active",
    blocked: "Action blocked",
  };
  return labels[r.result] || action;
}
function currentSeries() {
  const rows = data?.series || [],
    end = rows.at(-1)?.at || Date.now() / 1000;
  return rows.filter((r) => r.at >= end - Number($("range").value));
}
function paths(rows, k, start, end, top, left, right, bottom, ceiling, id) {
  const color = metrics[k][1];
  const x = (t) => left + ((right - left) * (t - start)) / (end - start);
  const y = (v) => bottom - ((bottom - top) * v) / ceiling;
  let output =
    '<defs><linearGradient id="' +
    id +
    '" x2="0" y2="1"><stop stop-color="' +
    color +
    '" stop-opacity=".26"/><stop offset="1" stop-color="' +
    color +
    '" stop-opacity=".015"/></linearGradient></defs>';
  let segment = [];
  function finish() {
    if (!segment.length) return;
    let coords = segment
      .map((r) => x(r.at).toFixed(2) + "," + y(r[k]).toFixed(2))
      .join(" ");
    output +=
      '<polygon points="' +
      x(segment[0].at) +
      "," +
      bottom +
      " " +
      coords +
      " " +
      x(segment.at(-1).at) +
      "," +
      bottom +
      '" fill="url(#' +
      id +
      ')"/><polyline points="' +
      coords +
      '" fill="none" stroke="' +
      color +
      '" stroke-width="2" stroke-linejoin="round"/>';
    const last = segment.at(-1);
    output +=
      '<circle cx="' +
      x(last.at) +
      '" cy="' +
      y(last[k]) +
      '" r="3" fill="' +
      color +
      '"/>';
    segment = [];
  }
  for (const r of rows) {
    if (
      r[k] == null ||
      (segment.length && r.at - segment.at(-1).at > data.latest.poll * 2.5)
    )
      finish();
    if (r[k] != null) segment.push(r);
  }
  finish();
  return output;
}
function createMetrics() {
  for (const [key, [name, color]] of Object.entries(metrics)) {
    const button = document.createElement("button");
    button.className = "metric";
    button.style.setProperty("--color", color);
    button.id = key;
    button.innerHTML =
      '<span class="metricLabel"><i>' +
      icon(key) +
      "</i>" +
      name +
      '</span><span class="metricBottom"><strong></strong><span class="spark" aria-hidden="true"></span></span>';
    button.onclick = () => {
      selected = key;
      draw();
    };
    $("metrics").append(button);
  }
}
function draw() {
  const rows = currentSeries(),
    latest = data?.latest;
  for (const key of Object.keys(metrics)) {
    const button = $(key);
    button.setAttribute("aria-pressed", key === selected);
    const v = offline || data?.stale ? null : latest?.values[key];
    button.querySelector("strong").innerHTML =
      value(key, v) + (v == null ? "" : "<small>" + unit(key) + "</small>");
    const spark = button.querySelector(".spark");
    const recent = rows.slice(-45);
    const peak = Math.max(0.0001, ...recent.map((r) => r[key] || 0));
    spark.innerHTML = recent.length
      ? '<svg viewBox="0 0 100 40" preserveAspectRatio="none">' +
        paths(
          recent,
          key,
          recent[0].at,
          recent.at(-1).at + 0.01,
          4,
          1,
          96,
          36,
          peak,
          "mini" + key,
        ) +
        "</svg>"
      : "";
  }
  const k = selected,
    box = $("chart"),
    [name, color] = metrics[k];
  $("chartTitle").textContent = name + " over time";
  $("signalInfo").textContent = latest
    ? k === "latency" || k === "error"
      ? latest.window + " s rolling window"
      : "Process usage · configured budget"
    : "";
  $("baseline").textContent = latest
    ? "Baseline " + latest.baseline_count + " / " + latest.baseline_required
    : "";
  const limit = latest?.limits[k];
  $("threshold").textContent = latest
    ? "Threshold " + value(k, limit) + unit(k)
    : "Threshold";
  box.onpointermove = null;
  box.onpointerleave = null;
  if (!rows.some((r) => r[k] != null)) {
    box.textContent = "Waiting for workload measurements";
    return;
  }
  const w = box.clientWidth,
    h = box.clientHeight;
  if (!w) return;
  const l = k === "latency" ? 62 : 44,
    right = w - 10,
    b = h - 27,
    top = 12;
  const end = rows.at(-1).at,
    start = end - Number($("range").value);
  const ceiling = Math.max(
    limit * 1.15,
    ...rows.map((r) => (r[k] || 0) * 1.12),
  );
  let svg = '<svg width="100%" height="100%" fill="#62708b" font-size="11">';
  for (let i = 0; i <= 4; i++) {
    const y = b - ((b - top) * i) / 4;
    svg +=
      '<path d="M' +
      l +
      " " +
      y +
      "H" +
      right +
      '" stroke="#e6eaf2"/><text x="0" y="' +
      (y + 4) +
      '">' +
      value(k, (ceiling * i) / 4) +
      unit(k) +
      "</text>";
  }
  const ticks = w < 450 ? 3 : 6;
  for (let i = 0; i <= ticks; i++) {
    const t = start + ((end - start) * i) / ticks;
    svg +=
      '<text x="' +
      (l + ((right - l) * i) / ticks) +
      '" y="' +
      (h - 3) +
      '" text-anchor="' +
      (i === 0 ? "start" : i === ticks ? "end" : "middle") +
      '">' +
      short(t) +
      "</text>";
  }
  svg +=
    '<path d="M' +
    l +
    " " +
    (b - ((b - top) * limit) / ceiling) +
    "H" +
    right +
    '" stroke="#e98250" stroke-width="1.4" stroke-dasharray="5 5"/>';
  svg +=
    paths(rows, k, start, end, top, l, right, b, ceiling, "area") + "</svg>";
  box.innerHTML = svg + '<div id="tooltip" hidden></div>';
  box.setAttribute(
    "aria-label",
    name +
      " over time. Latest recorded value " +
      value(k, rows.at(-1)[k]) +
      unit(k),
  );
  box.onpointermove = (e) => {
    const x = e.clientX - box.getBoundingClientRect().left;
    const t = start + ((end - start) * (x - l)) / (right - l);
    const nearest = rows.reduce((a, r) =>
      Math.abs(r.at - t) < Math.abs(a.at - t) ? r : a,
    );
    const tip = $("tooltip");
    tip.hidden =
      Math.abs(nearest.at - t) > Math.max(latest.poll * 2, (end - start) / 50);
    tip.style.left = Math.max(0, Math.min(w - 160, x - 72)) + "px";
    tip.style.top = "4px";
    tip.textContent =
      stamp(nearest.at) +
      " · " +
      value(k, nearest[k]) +
      (nearest[k] == null ? "" : unit(k));
  };
  box.onpointerleave = () => {
    $("tooltip").hidden = true;
  };
}
function details(r) {
  $("incidentNumber").textContent = "Incident #" + r.id;
  const format = (v) => value(r.signal, v) + unit(r.signal);
  const attrs = [
    ["Detected", when(r.detected_at)],
    ["Observed", format(r.value)],
    ["Threshold", format(r.threshold)],
    [
      "Detection method",
      r.method === "z-score" ? "Z-score " + r.z.toFixed(2) : "Fixed threshold",
    ],
    ["Alert", r.alert],
    ["Remediation", outcome(r)],
    ["Triggered by", r.trigger],
    ["Action started", r.started_at && when(r.started_at)],
    ["Action finished", r.finished_at && when(r.finished_at)],
    ["Fault cleared by", r.clear_reason],
    ["Recovery verified", r.recovered_at ? when(r.recovered_at) : "Pending"],
    [
      "Recovery time",
      r.recovered_at && duration(r.recovered_at - r.detected_at),
    ],
  ];
  $("detailBody").innerHTML =
    '<h2 id="incidentTitle">' +
    escapeText(r.title) +
    "</h2>" +
    badge(r) +
    "<h3>Probable cause</h3><p>" +
    escapeText(r.cause) +
    "</p><p>" +
    escapeText(r.evidence) +
    "</p><dl>" +
    attrs
      .filter((pair) => pair[1])
      .map(
        ([label, v]) =>
          "<div><dt>" + label + "</dt><dd>" + escapeText(v) + "</dd></div>",
      )
      .join("") +
    "</dl>" +
    (r.fault_id
      ? "<h3>Fault ID</h3><code>" + escapeText(r.fault_id) + "</code>"
      : "");
}
function renderList() {
  const filter = $("filter").value,
    size = full() ? 10 : 5;
  const list = (data?.incidents || []).filter(
    (r) =>
      filter === "all" || Boolean(r.recovered_at) === (filter === "resolved"),
  );
  const pages = Math.ceil(list.length / size);
  page = Math.max(0, Math.min(pages - 1, page));
  $("pagination").hidden = !full() || pages < 2;
  $("back").disabled = page === 0;
  $("next").disabled = page >= pages - 1;
  $("page").textContent = "Page " + (page + 1) + " of " + pages;
  const rows = list.slice(page * size, (page + 1) * size);
  const focused = document.activeElement?.dataset?.key;
  $("list").innerHTML = rows.length
    ? "<table><thead><tr><th>Incident</th><th>Status</th><th>Detected</th><th>Action</th><th>Recovery time</th><th></th></tr></thead><tbody>" +
      rows
        .map(
          (r) =>
            '<tr><td><button data-key="' +
            r.id +
            '">#' +
            r.id +
            " · " +
            escapeText(r.title) +
            "</button><small>" +
            escapeText(r.cause) +
            "</small></td><td>" +
            badge(r) +
            "</td><td>" +
            when(r.detected_at) +
            "</td><td>" +
            outcome(r) +
            "</td><td>" +
            (r.recovered_at ? duration(r.recovered_at - r.detected_at) : "—") +
            "</td><td><i>" +
            icon("right") +
            "</i></td></tr>",
        )
        .join("") +
      "</tbody></table>"
    : '<div class="empty"><strong>' +
      (filter === "all" ? "No incidents recorded" : "No matching incidents") +
      "</strong>" +
      (filter === "all"
        ? "Confirmed incidents and recovery times will appear here."
        : "Choose another status to see more results.") +
      "</div>";
  $("list")
    .querySelectorAll("tr:has(button)")
    .forEach((tr, i) => {
      tr.onclick = () => {
        currentId = rows[i].id;
        details(rows[i]);
        $("detail").showModal();
      };
      const btn = tr.querySelector("button");
      if (btn.dataset.key === focused) btn.focus({ preventScroll: true });
    });
  if ($("detail").open) {
    const current = data.incidents.find((r) => r.id === currentId);
    if (current) details(current);
  }
}
function route() {
  $("overview").hidden = full();
  $("viewAll").hidden = full();
  $("historyTitle").textContent = full() ? "Incidents" : "Recent incidents";
  $("incidents").style.marginTop = full() ? "28px" : "0";
  $("summaryLink").toggleAttribute("aria-current", !full());
  $("historyLink").toggleAttribute("aria-current", full());
  $("filter").value = "all";
  page = 0;
  renderList();
  draw();
  window.scrollTo(0, 0);
}
function render() {
  const sample = data?.latest,
    s = data?.summary;
  let label = "Waiting for data",
    cls = "neutral",
    note = "";
  if (offline || data?.stale) {
    label = offline ? "Disconnected" : "Awaiting data";
    note = offline
      ? "Control API unavailable. Incident history may be outdated."
      : "No recent measurements. Check the detector and Prometheus.";
  } else {
    if (sample.state === "unknown") {
      label = "Unknown";
      note = "Waiting for fresh traffic and a complete measurement window.";
    } else if (sample.state === "degraded") {
      label = "Degraded";
      cls = "bad";
    } else if (s.total > s.resolved) {
      label = "Verifying";
      cls = "warn";
      note =
        "Healthy observations · " +
        sample.healthy_polls +
        " of " +
        sample.recovery_required;
    } else {
      label = "Healthy";
      cls = "good";
    }
    if (!sample.logs_available)
      note += " Loki unavailable. Log correlation is paused.";
  }
  $("warning").hidden = !note;
  $("warning").textContent = note;
  $("health").textContent = label;
  $("health").className = "badge " + cls;
  $("updated").textContent = sample
    ? "Updated " + stamp(sample.sampled_at)
    : "";
  $("mttr").textContent = duration(s?.mttr);
  $("open").textContent = s ? s.total - s.resolved : "—";
  $("resolved").textContent = s?.resolved ?? "—";
  $("auto").textContent = data ? (data.auto ? "Enabled" : "Off") : "—";
  $("source").textContent =
    offline || data?.stale
      ? "Unknown"
      : sample?.logs_available
        ? "Loki"
        : "Unavailable";
  for (const [name, port] of [
    ["workload", data?.app_port],
    ["grafana", data?.grafana_port],
  ]) {
    if (port) {
      const url = new URL(location.origin);
      url.port = port;
      $(name).href = url.href;
    }
  }
  draw();
  renderList();
}
async function refresh() {
  try {
    const response = await fetch("/api/overview", {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw Error();
    data = await response.json();
    offline = false;
  } catch {
    offline = true;
  }
  render();
  setTimeout(refresh, 3000);
}
$("close").onclick = () => $("detail").close();
$("filter").onchange = () => {
  page = 0;
  renderList();
};
$("range").onchange = draw;
$("back").onclick = () => {
  page--;
  renderList();
};
$("next").onclick = () => {
  page++;
  renderList();
};
window.addEventListener("hashchange", route);
createMetrics();
route();
new ResizeObserver(draw).observe($("chart"));
refresh();
