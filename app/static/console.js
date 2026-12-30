"use strict";
const el = (id) => document.getElementById(id);
const time = (row) =>
  new Date(row.timestamp).toLocaleTimeString([], { hour12: false });
let recent = [],
  current = null,
  busy = false;

function chart() {
  const box = el("chart");
  if (!recent.length) {
    box.textContent = "Waiting for the first request";
    return;
  }
  const w = box.clientWidth,
    h = box.clientHeight;
  const right = w - 10,
    bottom = h - 28;
  const max = Math.max(
    4,
    Math.ceil(Math.max(...recent.map((r) => r.duration_ms)) / 4) * 4,
  );
  const x = (i) => 52 + ((right - 52) * i) / Math.max(1, recent.length - 1);
  const y = (value) => bottom - (value / max) * (bottom - 12);
  const points = recent.map((r, i) => x(i) + "," + y(r.duration_ms)).join(" ");
  const grid = [0, 1, 2, 3, 4]
    .map((i) => {
      const v = (max * i) / 4;
      return `<path d="M52 ${y(v)}H${right}" stroke="#e5e9f2"/>
      <text x="0" y="${y(v) + 4}">${v} ms</text>`;
    })
    .join("");
  const dots = recent
    .map(
      (r, i) => `<circle cx="${x(i)}" cy="${y(r.duration_ms)}" r="3"
    fill="${r.status >= 500 ? "#d82847" : "#4653eb"}" stroke="white">
    <title>${time(r)} · ${r.duration_ms} ms · HTTP ${r.status}</title></circle>`,
    )
    .join("");
  box.innerHTML = `<svg width="100%" height="100%" font-size="11" fill="#667490">
    <defs><linearGradient id="fade" x2="0" y2="1"><stop stop-color="#5863ff" stop-opacity=".23"/>
    <stop offset="1" stop-color="#5863ff" stop-opacity=".01"/></linearGradient></defs>
    ${grid}<polygon points="52,${bottom} ${points} ${x(recent.length - 1)},${bottom}" fill="url(#fade)"/>
    <polyline points="${points}" fill="none" stroke="#4653eb" stroke-width="2"/>${dots}
    <text x="52" y="${h - 4}">${time(recent[0])}</text>
    <text x="${right}" text-anchor="end" y="${h - 4}">${recent.length > 1 ? time(recent.at(-1)) : ""}</text></svg>`;
}
new ResizeObserver(chart).observe(el("chart"));

function renderRequests(rows) {
  recent = rows;
  const n = rows.length;
  const sorted = rows.map((r) => r.duration_ms).sort((a, b) => a - b);
  el("scope").textContent = n ? "Last " + n + " requests" : "GET /work";
  el("latest").textContent = n ? rows.at(-1).duration_ms + " ms" : "—";
  el("p95").textContent = n ? sorted[Math.ceil(n * 0.95) - 1] + " ms" : "—";
  el("errors").textContent = n
    ? +((100 * rows.filter((r) => r.status >= 500).length) / n).toFixed(1) + "%"
    : "—";
  chart();
  el("requests").replaceChildren(
    ...rows
      .slice(-6)
      .reverse()
      .map((r) => {
        const tr = document.createElement("tr");
        tr.insertCell().textContent = time(r);
        tr.insertCell().textContent = "GET /work";
        const code = document.createElement("span");
        code.className = "pill " + (r.status >= 500 ? "bad" : "good");
        code.textContent = r.status;
        tr.insertCell().append(code);
        tr.insertCell().textContent = r.duration_ms + " ms";
        tr.insertCell().textContent = r.fault || "—";
        return tr;
      }),
  );
}

async function refresh() {
  try {
    const [status, ready] = await Promise.all([
      fetch("/status"),
      fetch("/ready"),
    ]);
    if (!status.ok) throw Error();
    const data = await status.json();
    if (current?.id !== data.active?.id) el("token").value = "";
    current = data.active;
    renderRequests(data.recent);
    const failed = recent.at(-1)?.status >= 500;
    el("health").className =
      "pill " +
      (!ready.ok ? "bad" : current ? "active" : failed ? "bad" : "good");
    el("health").textContent = !ready.ok
      ? "Database unavailable"
      : current
        ? current.kind.toUpperCase() +
          " · " +
          current.remaining_seconds +
          "s left"
        : failed
          ? "Last request failed"
          : "Ready";
    el("kind").disabled = el("duration").disabled =
      Boolean(current) || !data.enabled;
    if (current) el("kind").value = current.kind;
    el("duration").max = data.ttl_seconds;
    if (+el("duration").value > data.ttl_seconds)
      el("duration").value = data.ttl_seconds;
    el("action").disabled = !data.enabled || busy;
    el("action").textContent = !data.enabled
      ? "Simulations disabled"
      : current
        ? "Reset simulation"
        : "Start simulation";
    el("authLabel").textContent = current ? "Recovery token" : "Fault token";
    el("token").placeholder = current
      ? "Paste RECOVERY_TOKEN"
      : "Paste FAULT_TOKEN";
  } catch {
    el("health").className = "pill bad";
    el("health").textContent = "Disconnected";
    el("action").disabled = true;
  }
}

el("controls").onsubmit = async (event) => {
  event.preventDefault();
  const path = current
    ? "/reset/" + current.id
    : "/simulate-" + el("kind").value + "?seconds=" + el("duration").value;
  busy = el("action").disabled = true;
  el("feedback").textContent = "";
  const token = el("token").value.trim();
  el("token").value = "";
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { Authorization: "Bearer " + token },
    });
    if (!res.ok) {
      const detail = (await res.json()).detail;
      el("feedback").textContent =
        typeof detail === "string" ? detail : "Check the duration.";
    }
  } catch {
    el("feedback").textContent = "Could not reach the service.";
  } finally {
    busy = false;
    await refresh();
  }
};
el("run").onclick = async () => {
  el("run").disabled = true;
  try {
    await fetch("/work");
  } catch {
    el("feedback").textContent = "Could not reach the service.";
  } finally {
    el("run").disabled = false;
    await refresh();
  }
};
async function poll() {
  await refresh();
  setTimeout(poll, 2000);
}
poll();
