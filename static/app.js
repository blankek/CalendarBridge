const providersEl = document.querySelector("#providers");
const eventsEl = document.querySelector("#events");
const errorsEl = document.querySelector("#errors");
const fromEl = document.querySelector("#from");
const toEl = document.querySelector("#to");
const refreshEl = document.querySelector("#refresh");
const refreshLabel = "Обновить события";

function toLocalInputValue(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function isoFromLocalInput(value) {
  return new Date(value).toISOString();
}

function initRange() {
  const now = new Date();
  const next = new Date(now.getTime() + 14 * 24 * 60 * 60 * 1000);
  fromEl.value = toLocalInputValue(now);
  toEl.value = toLocalInputValue(next);
}

function providerTitle(name) {
  return { google: "Google", microsoft: "Outlook", yandex: "Yandex" }[name] || name;
}

function renderProviders(status) {
  providersEl.innerHTML = Object.entries(status)
    .map(([name, item]) => {
      const connectPath = item.auth_path || item.connect_path;
      const action = connectPath && item.configured
        ? `<a class="button primary" href="${connectPath}">${item.connected ? "Переподключить" : "Подключить"}</a>`
        : "";
      const disconnect = item.connected ? `<a class="button" href="${item.disconnect_path || `/disconnect/${name}`}">Отключить</a>` : "";
      const label = item.connected ? "подключен" : item.configured ? "настроен" : "не настроен";
      return `<article class="provider">
        <div><strong>${providerTitle(name)}</strong><div class="status">${label}</div></div>
        <div>${action}${disconnect}</div>
      </article>`;
    })
    .join("");
}

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("ru-RU", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function renderEvents(payload) {
  errorsEl.innerHTML = payload.errors.map((error) => `<div>${providerTitle(error.provider)}: ${error.error}</div>`).join("");
  if (!payload.events.length) {
    eventsEl.innerHTML = `<article class="event"><div></div><div><h2>Событий нет</h2><div class="source">Проверьте диапазон дат или подключение провайдеров.</div></div></article>`;
    return;
  }
  eventsEl.innerHTML = payload.events
    .map((event) => `<article class="event">
      <time>${formatDate(event.start)}<br>${formatDate(event.end)}</time>
      <div>
        <h2>${escapeHtml(event.title)}</h2>
        <div class="source">${providerTitle(event.provider)} · ${escapeHtml(event.calendar_name)}</div>
        ${event.location ? `<div>${escapeHtml(event.location)}</div>` : ""}
      </div>
      <div>${event.url ? `<a href="${event.url}" target="_blank" rel="noreferrer">Открыть</a>` : ""}</div>
    </article>`)
    .join("");
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

async function load() {
  refreshEl.disabled = true;
  refreshEl.textContent = "Обновляю...";
  try {
    const status = await fetch("/api/status").then((r) => r.json());
    renderProviders(status);
    const params = new URLSearchParams({
      from: isoFromLocalInput(fromEl.value),
      to: isoFromLocalInput(toEl.value),
    });
    const events = await fetch(`/api/events?${params}`).then((r) => r.json());
    renderEvents(events);
  } finally {
    refreshEl.disabled = false;
    refreshEl.textContent = refreshLabel;
  }
}

initRange();
refreshEl.textContent = refreshLabel;
refreshEl.addEventListener("click", load);
fromEl.addEventListener("change", load);
toEl.addEventListener("change", load);
load();
