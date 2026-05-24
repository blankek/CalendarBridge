const providersEl = document.querySelector("#providers");
const eventsEl = document.querySelector("#events");
const errorsEl = document.querySelector("#errors");
const fromEl = document.querySelector("#from");
const toEl = document.querySelector("#to");
const refreshEl = document.querySelector("#refresh");
const syncNowEl = document.querySelector("#sync-now");
const logoutEl = document.querySelector("#logout");
const authViewEl = document.querySelector("#auth-view");
const appShellEl = document.querySelector("#app-shell");
const authLoginOpenEl = document.querySelector("#auth-login-open");
const authRegisterOpenEl = document.querySelector("#auth-register-open");
const loginForm = document.querySelector("#login-form");
const registerForm = document.querySelector("#register-form");
const authMessageEl = document.querySelector("#auth-message");
const profileOpenEl = document.querySelector("#profile-open");
const profileCloseEl = document.querySelector("#profile-close");
const profilePanelEl = document.querySelector("#profile-panel");
const profilesEl = document.querySelector("#profiles");
const profileSelectEl = document.querySelector("#profile-select");
const accountsEl = document.querySelector("#accounts");
const teamsEl = document.querySelector("#teams");
const syncPlanEl = document.querySelector("#sync-plan");
const leaderOverviewEl = document.querySelector("#leader-overview");
const scheduleRangeEl = document.querySelector("#schedule-range");
const scheduleTeamEl = document.querySelector("#schedule-team");
const accessNoteEl = document.querySelector("#access-note");
const profileForm = document.querySelector("#profile-form");
const accountForm = document.querySelector("#account-form");
const teamForm = document.querySelector("#team-form");
const discoverAccountsEl = document.querySelector("#discover-accounts");
const refreshLabel = "Обновить события";
const syncLabel = "Синхронизировать";

const roleLabels = {
  developer: "Разработчик",
  manager: "Менеджер",
  leader: "Руководитель",
};

let profilesCache = [];
let accountsCache = [];
let teamsCache = [];
let currentUser = null;
let selectedProfileId = Number(localStorage.getItem("calendarbridge.profile_id") || 0);
let selectedTeamId = Number(localStorage.getItem("calendarbridge.team_id") || 0);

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

function currentProfile() {
  return profilesCache.find((profile) => profile.id === selectedProfileId) || null;
}

function ownProfileId() {
  return Number(currentUser?.profile_id || 0);
}

function canManageTeams() {
  return ["manager", "leader"].includes(currentProfile()?.role);
}

function isLeader() {
  return currentProfile()?.role === "leader";
}

function profileVisibleInPicker(profile) {
  return isLeader() || profile.id === ownProfileId();
}

function providerTitle(name) {
  return { google: "Google", microsoft: "Outlook", yandex: "Yandex" }[name] || name;
}

function renderProviders(status) {
  providersEl.innerHTML = Object.entries(status)
    .map(([name, item]) => {
      if (name === "yandex") return renderYandexProvider(item);
      const action = item.auth_path && item.configured
        ? `<a class="button primary" href="${item.auth_path}">${item.connected ? "Переподключить" : "Подключить"}</a>`
        : "";
      const disconnect = item.connected && item.disconnect_path ? `<a class="button" href="${item.disconnect_path}">Отключить</a>` : "";
      const label = item.connected ? "подключен" : item.configured ? "настроен" : "не настроен";
      return `<article class="provider">
        <div><strong>${providerTitle(name)}</strong><div class="status">${label}</div></div>
        <div class="actions">${action}${disconnect}</div>
      </article>`;
    })
    .join("");
}

function renderYandexProvider(item) {
  const username = escapeHtml(item.username || "");
  const disconnect = item.connected && item.disconnect_path
    ? `<a class="button" href="${item.disconnect_path}">Отключить</a>`
    : "";
  return `<article class="provider provider-yandex">
    <div>
      <strong>Yandex</strong>
      <div class="status">${item.connected ? "подключен" : "не подключен"}</div>
    </div>
    <form class="yandex-form" data-yandex-form>
      <input name="username" placeholder="Yandex email" value="${username}" required>
      <input name="app_password" type="password" placeholder="${item.connected ? "Новый пароль приложения" : "Пароль приложения"}" ${item.connected ? "" : "required"}>
      <input name="base_url" placeholder="CalDAV URL" value="${escapeHtml(item.base_url || "https://caldav.yandex.ru")}">
      <button type="submit" class="primary">${item.connected ? "Сохранить" : "Подключить"}</button>
      ${disconnect}
    </form>
  </article>`;
}

function formatDate(value, options = {}) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("ru-RU", options).format(date);
}

function dayKey(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value || "Без даты";
  return date.toISOString().slice(0, 10);
}

function dayTitle(value) {
  return formatDate(value, { weekday: "long", day: "2-digit", month: "long" });
}

function timeTitle(value) {
  if (!value) return "";
  if (!value.includes("T")) return "Весь день";
  return formatDate(value, { hour: "2-digit", minute: "2-digit" });
}

function renderEvents(payload) {
  errorsEl.innerHTML = payload.errors.map((error) => `<div>${providerTitle(error.provider)}: ${escapeHtml(error.error)}</div>`).join("");
  scheduleRangeEl.textContent = `${formatDate(fromEl.value, { day: "2-digit", month: "long", hour: "2-digit", minute: "2-digit" })} - ${formatDate(toEl.value, { day: "2-digit", month: "long", hour: "2-digit", minute: "2-digit" })}`;
  if (!selectedTeamId) {
    eventsEl.innerHTML = `<article class="empty">Выберите команду, чтобы увидеть расписание ее участников.</article>`;
    return;
  }
  if (!payload.events.length) {
    eventsEl.innerHTML = `<article class="empty">В выбранном диапазоне событий нет.</article>`;
    return;
  }
  const groups = new Map();
  payload.events.forEach((event) => {
    const key = dayKey(event.start);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(event);
  });
  eventsEl.innerHTML = [...groups.entries()]
    .map(([key, events]) => `<section class="schedule-day">
      <header>${dayTitle(events[0].start || key)}</header>
      ${events.map(renderScheduleEvent).join("")}
    </section>`)
    .join("");
}

function renderScheduleEvent(event) {
  return `<article class="schedule-event">
    <div class="event-time">${timeTitle(event.start)}<span>${timeTitle(event.end)}</span></div>
    <div>
      <h3>${escapeHtml(event.title)}</h3>
      <div class="source">${providerTitle(event.provider)} · ${escapeHtml(event.calendar_name)}</div>
      ${event.location ? `<div class="source">${escapeHtml(event.location)}</div>` : ""}
    </div>
    <div>${event.url ? `<a href="${event.url}" target="_blank" rel="noreferrer">Открыть</a>` : ""}</div>
  </article>`;
}

function renderSyncReport(report) {
  const summaryClass = report.errors.length ? "warning" : "success";
  const details = report.errors.length
    ? `<details class="sync-errors" open>
        <summary>Ошибки синхронизации: ${report.errors.length}</summary>
        ${report.errors.map(renderSyncError).join("")}
      </details>`
    : "";
  errorsEl.innerHTML = `<div class="${summaryClass}">Создано: ${report.created}, обновлено: ${report.updated}, пропущено: ${report.skipped}, ошибок: ${report.errors.length}</div>${details}`;
}

function renderSyncError(error) {
  const route = [error.team, error.source, error.target].filter(Boolean).join(" → ");
  const eventTitle = error.event ? `<div><strong>Событие:</strong> ${escapeHtml(error.event)}</div>` : "";
  const account = error.account ? `<div><strong>Календарь:</strong> ${escapeHtml(error.account)}</div>` : "";
  return `<article class="sync-error">
    ${route ? `<div><strong>Маршрут:</strong> ${escapeHtml(route)}</div>` : ""}
    ${eventTitle}
    ${account}
    <pre>${escapeHtml(shortError(error.error || ""))}</pre>
  </article>`;
}

function shortError(value) {
  const text = String(value);
  return text.length > 900 ? `${text.slice(0, 900)}...` : text;
}

function renderProfiles(profiles) {
  profilesCache = profiles;
  if (!profiles.length) {
    profilesEl.innerHTML = `<article class="empty">Профилей пока нет. Первый созданный профиль автоматически станет руководителем.</article>`;
  } else {
    profilesEl.innerHTML = profiles.filter(profileVisibleInPicker)
      .map((profile) => {
        const selected = profile.id === selectedProfileId;
        return `<article class="row-card ${selected ? "selected" : ""}">
        <div>
          <h3>${escapeHtml(profile.display_name)}</h3>
          <div class="source">${escapeHtml(profile.email || "email не указан")} · ${roleLabels[profile.role] || profile.role}</div>
          <div class="source">${profile.accounts.length} календарей подключено</div>
        </div>
        <div class="actions">
          <button data-select-profile="${profile.id}" class="${selected ? "selected-action" : "primary"}">${selected ? "Выбрано" : "Выбрать"}</button>
          ${isLeader() ? `<button data-delete-profile="${profile.id}">Удалить</button>` : ""}
        </div>
      </article>`;
      })
      .join("");
  }
  renderProfileSelect();
  renderAccess();
  renderScheduleTeamSelect();
}

function renderAccess() {
  const profile = currentProfile();
  if (!profile) {
    accessNoteEl.textContent = "Выберите или создайте профиль";
    syncNowEl.disabled = true;
  } else {
    accessNoteEl.textContent = `${profile.display_name} · ${roleLabels[profile.role] || profile.role}`;
    profileOpenEl.textContent = profile.display_name;
    syncNowEl.disabled = !canManageTeams();
  }
  document.querySelectorAll(".manager-only").forEach((item) => {
    item.classList.toggle("hidden", !canManageTeams());
  });
  document.querySelectorAll(".leader-only").forEach((item) => {
    item.classList.toggle("hidden", !isLeader());
  });
  const roleSelect = profileForm.querySelector('select[name="role"]');
  if (roleSelect) roleSelect.disabled = !isLeader();
  profileForm.classList.toggle("hidden", !isLeader());
  teamForm.classList.toggle("hidden", !canManageTeams());
  syncPlanEl.classList.toggle("hidden", !canManageTeams());
}

function renderProfileSelect() {
  const selectableProfiles = profilesCache.filter(profileVisibleInPicker);
  if (!selectableProfiles.some((profile) => profile.id === selectedProfileId)) {
    selectedProfileId = selectableProfiles[0]?.id || ownProfileId();
  }
  localStorage.setItem("calendarbridge.profile_id", String(selectedProfileId || ""));
  profileSelectEl.innerHTML = selectableProfiles
    .map((profile) => `<option value="${profile.id}" ${profile.id === selectedProfileId ? "selected" : ""}>${escapeHtml(profile.display_name)}</option>`)
    .join("");
  const disabled = !selectedProfileId;
  profileSelectEl.disabled = disabled;
  discoverAccountsEl.disabled = disabled;
  accountForm.querySelectorAll("input, select, button").forEach((item) => {
    item.disabled = disabled;
  });
}

function renderAccounts(accounts) {
  accountsCache = accounts;
  const visible = selectedProfileId ? accounts.filter((account) => account.profile_id === selectedProfileId) : [];
  if (!selectedProfileId) {
    accountsEl.innerHTML = `<article class="empty">Сначала создайте или выберите профиль пользователя.</article>`;
    return;
  }
  if (!visible.length) {
    accountsEl.innerHTML = `<article class="empty">У выбранного профиля пока нет календарей. Импортируйте подключенные календари или добавьте календарь вручную.</article>`;
    return;
  }
  accountsEl.innerHTML = visible
    .map((account) => `<article class="row-card">
      <div>
        <h3>${escapeHtml(account.display_name)}</h3>
        <div class="source">${providerTitle(account.provider)} · ${escapeHtml(account.calendar_name || account.calendar_id)}</div>
        ${account.email ? `<div class="source">${escapeHtml(account.email)}</div>` : ""}
      </div>
      <div class="actions">
        <label class="check"><input type="checkbox" data-account-enabled="${account.id}" ${account.enabled ? "checked" : ""}> Активен</label>
        <button data-delete-account="${account.id}">Удалить</button>
      </div>
    </article>`)
    .join("");
}

function renderTeams(teams, plan) {
  teamsCache = teams;
  if (!teams.length) {
    teamsEl.innerHTML = `<article class="empty">${canManageTeams() ? "Команд пока нет. Создайте команду и добавьте в нее профили пользователей." : "Команд пока нет."}</article>`;
  } else {
    teamsEl.innerHTML = teams.map(renderTeam).join("");
  }
  syncPlanEl.innerHTML = "";
  if (canManageTeams()) renderSyncPlan(plan);
  renderScheduleTeamSelect();
}

function renderScheduleTeamSelect() {
  if (!scheduleTeamEl) return;
  if (!teamsCache.some((team) => team.id === selectedTeamId)) {
    selectedTeamId = teamsCache[0]?.id || 0;
  }
  localStorage.setItem("calendarbridge.team_id", String(selectedTeamId || ""));
  scheduleTeamEl.innerHTML = teamsCache.length
    ? teamsCache.map((team) => `<option value="${team.id}" ${team.id === selectedTeamId ? "selected" : ""}>${escapeHtml(team.name)}</option>`).join("")
    : `<option value="">Нет доступных команд</option>`;
  scheduleTeamEl.disabled = !teamsCache.length;
}

function renderTeam(team) {
  const memberIds = new Set(team.profiles.map((profile) => profile.id));
  const profileOptions = profilesCache
    .filter((profile) => !memberIds.has(profile.id))
    .map((profile) => `<option value="${profile.id}">${escapeHtml(profile.display_name)}</option>`)
    .join("");
  const members = team.profiles.length
    ? team.profiles.map((profile) => `<span class="member">${escapeHtml(profile.display_name)} <span>${profile.active_account_count || 0}/${profile.account_count || 0}</span>${canManageTeams() ? `<button title="Убрать из команды" data-remove-member="${team.id}:${profile.id}">×</button>` : ""}</span>`).join("")
    : `<span class="source">Профилей пока нет</span>`;
  const available = profilesCache.some((profile) => !memberIds.has(profile.id));
  return `<article class="row-card team-card">
    <div>
      <h3>${escapeHtml(team.name)}</h3>
      ${team.description ? `<div class="source">${escapeHtml(team.description)}</div>` : ""}
      <div class="members">${members}</div>
    </div>
    ${canManageTeams() ? `<div class="actions team-actions">
      <select data-team-select="${team.id}" ${available ? "" : "disabled"}>${profileOptions}</select>
      <button data-add-member="${team.id}" ${available ? "" : "disabled"}>Добавить профиль</button>
      <button data-delete-team="${team.id}">Удалить</button>
    </div>` : ""}
  </article>`;
}

function renderSyncPlan(plan) {
  if (!plan || !plan.link_count) {
    syncPlanEl.innerHTML = `<article class="empty">План синхронизации пуст: добавьте минимум два профиля с активными календарями в одну команду.</article>`;
    return;
  }
  syncPlanEl.innerHTML = `<article class="row-card">
    <div>
      <h3>План синхронизации</h3>
      <div class="source">${plan.link_count} направлений обмена событиями между календарями профилей</div>
    </div>
  </article>`;
}

function renderLeaderOverview() {
  if (!isLeader()) {
    leaderOverviewEl.innerHTML = `<article class="empty">Обзор доступен руководителю.</article>`;
    return;
  }
  const activeAccounts = accountsCache.filter((account) => account.enabled).length;
  const teamProfiles = teamsCache.reduce((sum, team) => sum + team.profiles.length, 0);
  const rows = profilesCache
    .map((profile) => `<article class="row-card">
      <div>
        <h3>${escapeHtml(profile.display_name)}</h3>
        <div class="source">${escapeHtml(profile.email || "email не указан")} · ${profile.accounts.length} календарей</div>
      </div>
      <div class="actions">
        <select data-role-profile="${profile.id}">
          ${Object.entries(roleLabels).map(([value, label]) => `<option value="${value}" ${profile.role === value ? "selected" : ""}>${label}</option>`).join("")}
        </select>
      </div>
    </article>`)
    .join("");
  leaderOverviewEl.innerHTML = `<article class="row-card">
    <div><h3>Обзор системы</h3><div class="source">Профилей: ${profilesCache.length}</div><div class="source">Активных календарей: ${activeAccounts}</div><div class="source">Команд: ${teamsCache.length}</div><div class="source">Участий в командах: ${teamProfiles}</div></div>
  </article>${rows}`;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (response.status === 401 && !url.endsWith("/api/me")) {
    showAuth();
  }
  if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
  return payload;
}

async function loadEventsAndStatus() {
  if (!selectedProfileId || !selectedTeamId) {
    renderEvents({ events: [], errors: [] });
    return;
  }
  const params = new URLSearchParams({
    from: isoFromLocalInput(fromEl.value),
    to: isoFromLocalInput(toEl.value),
    profile_id: String(selectedProfileId),
    team_id: String(selectedTeamId),
  });
  const events = await requestJson(`/api/events?${params}`);
  renderEvents(events);
}

async function loadProviderStatus() {
  if (!selectedProfileId) {
    renderProviders({});
    return;
  }
  const status = await requestJson(`/api/status?profile_id=${selectedProfileId}`);
  renderProviders(status);
}

async function loadDirectory() {
  if (!selectedProfileId) selectedProfileId = ownProfileId();
  const [profiles, accounts, plan] = await Promise.all([
    requestJson("/api/profiles"),
    requestJson(`/api/accounts?profile_id=${selectedProfileId}`),
    requestJson("/api/sync-plan"),
  ]);
  renderProfiles(profiles);
  const teamParams = selectedProfileId ? `?profile_id=${selectedProfileId}` : "";
  const teams = await requestJson(`/api/teams${teamParams}`);
  renderAccounts(accounts);
  renderTeams(teams, plan);
  renderLeaderOverview();
  await loadProviderStatus();
}

async function load() {
  refreshEl.disabled = true;
  refreshEl.textContent = "Обновляю...";
  try {
    await refreshAll();
  } finally {
    refreshEl.disabled = false;
    refreshEl.textContent = refreshLabel;
  }
}

async function refreshAll() {
  await loadDirectory();
  await loadEventsAndStatus();
}

async function runSyncNow() {
  if (!canManageTeams()) return;
  syncNowEl.disabled = true;
  syncNowEl.textContent = "Синхронизирую...";
  try {
    const report = await requestJson("/api/sync", {
      method: "POST",
      body: JSON.stringify({
        from: isoFromLocalInput(fromEl.value),
        to: isoFromLocalInput(toEl.value),
        actor_profile_id: selectedProfileId,
      }),
    });
    await load();
    renderSyncReport(report);
  } finally {
    syncNowEl.disabled = false;
    syncNowEl.textContent = syncLabel;
  }
}

function formData(form) {
  return Object.fromEntries(new FormData(form).entries());
}

function openAuthForm(mode) {
  const loginMode = mode === "login";
  loginForm.classList.toggle("hidden", !loginMode);
  registerForm.classList.toggle("hidden", loginMode);
  authLoginOpenEl.classList.toggle("selected-action", loginMode);
  authLoginOpenEl.classList.toggle("primary", !loginMode);
  authRegisterOpenEl.classList.toggle("selected-action", !loginMode);
}

function showAuth(message = "") {
  currentUser = null;
  authMessageEl.textContent = message;
  authViewEl.classList.remove("hidden");
  appShellEl.classList.add("hidden");
  loginForm.classList.add("hidden");
  registerForm.classList.add("hidden");
  authLoginOpenEl.classList.add("primary");
  authLoginOpenEl.classList.remove("selected-action");
  authRegisterOpenEl.classList.remove("selected-action");
}

async function showApp(user) {
  currentUser = user;
  selectedProfileId = Number(user.profile_id);
  localStorage.setItem("calendarbridge.profile_id", String(selectedProfileId));
  authMessageEl.textContent = "";
  authViewEl.classList.add("hidden");
  appShellEl.classList.remove("hidden");
  await load();
}

async function initAuth() {
  try {
    const payload = await requestJson("/api/me");
    await showApp(payload.user);
  } catch (error) {
    showAuth();
  }
}

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((item) => item.classList.remove("active"));
    document.querySelectorAll(".view").forEach((view) => view.classList.add("hidden"));
    tab.classList.add("active");
    document.querySelector(`#${tab.dataset.tab}-view`).classList.remove("hidden");
  });
});

authLoginOpenEl.addEventListener("click", () => openAuthForm("login"));
authRegisterOpenEl.addEventListener("click", () => openAuthForm("register"));

profileOpenEl.addEventListener("click", () => profilePanelEl.classList.remove("hidden"));
profileCloseEl.addEventListener("click", () => profilePanelEl.classList.add("hidden"));

profileForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = formData(profileForm);
  if (!isLeader()) delete data.role;
  await requestJson("/api/profiles", {
    method: "POST",
    body: JSON.stringify({ ...data, actor_profile_id: selectedProfileId || undefined }),
  });
  profileForm.reset();
  await refreshAll();
});

providersEl.addEventListener("submit", async (event) => {
  const form = event.target.closest("[data-yandex-form]");
  if (!form) return;
  event.preventDefault();
  if (!selectedProfileId) return;
  await requestJson("/api/yandex-credentials", {
    method: "POST",
    body: JSON.stringify({ ...formData(form), profile_id: selectedProfileId }),
  });
  form.reset();
  await refreshAll();
});

accountForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  await requestJson("/api/accounts", {
    method: "POST",
    body: JSON.stringify({ ...formData(accountForm), profile_id: selectedProfileId }),
  });
  accountForm.reset();
  await refreshAll();
});

teamForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  await requestJson("/api/teams", {
    method: "POST",
    body: JSON.stringify({ ...formData(teamForm), actor_profile_id: selectedProfileId }),
  });
  teamForm.reset();
  await refreshAll();
});

profileSelectEl.addEventListener("change", async () => {
  selectedProfileId = Number(profileSelectEl.value);
  if (!isLeader()) selectedProfileId = ownProfileId();
  await refreshAll();
});

scheduleTeamEl.addEventListener("change", async () => {
  selectedTeamId = Number(scheduleTeamEl.value || 0);
  localStorage.setItem("calendarbridge.team_id", String(selectedTeamId || ""));
  await loadEventsAndStatus();
});

discoverAccountsEl.addEventListener("click", async () => {
  if (!selectedProfileId) return;
  discoverAccountsEl.disabled = true;
  discoverAccountsEl.textContent = "Импортирую...";
  try {
    await requestJson("/api/accounts/discover", {
      method: "POST",
      body: JSON.stringify({ profile_id: selectedProfileId }),
    });
    await refreshAll();
  } finally {
    discoverAccountsEl.disabled = false;
    discoverAccountsEl.textContent = "Импортировать подключенные календари";
  }
});

document.body.addEventListener("click", async (event) => {
  const selectProfileId = event.target.dataset.selectProfile;
  const profileId = event.target.dataset.deleteProfile;
  const accountId = event.target.dataset.deleteAccount;
  const teamId = event.target.dataset.deleteTeam;
  const addTeamId = event.target.dataset.addMember;
  const removeMember = event.target.dataset.removeMember;
  if (selectProfileId) {
    if (!isLeader() && Number(selectProfileId) !== ownProfileId()) return;
    selectedProfileId = Number(selectProfileId);
    await refreshAll();
  }
  if (profileId) {
    await requestJson(`/api/profiles/${profileId}?actor_profile_id=${selectedProfileId}`, { method: "DELETE" });
    if (selectedProfileId === Number(profileId)) selectedProfileId = 0;
    await refreshAll();
  }
  if (accountId) {
    await requestJson(`/api/accounts/${accountId}`, { method: "DELETE" });
    await refreshAll();
  }
  if (teamId) {
    await requestJson(`/api/teams/${teamId}?actor_profile_id=${selectedProfileId}`, { method: "DELETE" });
    await refreshAll();
  }
  if (addTeamId) {
    const select = document.querySelector(`[data-team-select="${addTeamId}"]`);
    await requestJson(`/api/teams/${addTeamId}/members`, {
      method: "POST",
      body: JSON.stringify({ profile_id: select.value, actor_profile_id: selectedProfileId }),
    });
    await refreshAll();
  }
  if (removeMember) {
    const [removeTeamId, removeProfileId] = removeMember.split(":");
    await requestJson(`/api/teams/${removeTeamId}/members/${removeProfileId}?actor_profile_id=${selectedProfileId}`, { method: "DELETE" });
    await refreshAll();
  }
});

document.body.addEventListener("change", async (event) => {
  const accountId = event.target.dataset.accountEnabled;
  const roleProfileId = event.target.dataset.roleProfile;
  if (accountId) {
    await requestJson(`/api/accounts/${accountId}/enabled`, {
      method: "POST",
      body: JSON.stringify({ enabled: event.target.checked }),
    });
    await refreshAll();
  }
  if (roleProfileId) {
    await requestJson(`/api/profiles/${roleProfileId}/role`, {
      method: "POST",
      body: JSON.stringify({ role: event.target.value, actor_profile_id: selectedProfileId }),
    });
    await refreshAll();
  }
});

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const payload = await requestJson("/api/login", {
      method: "POST",
      body: JSON.stringify(formData(loginForm)),
    });
    loginForm.reset();
    await showApp(payload.user);
  } catch (error) {
    authMessageEl.textContent = error.message;
  }
});

registerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const payload = await requestJson("/api/register", {
      method: "POST",
      body: JSON.stringify(formData(registerForm)),
    });
    registerForm.reset();
    await showApp(payload.user);
  } catch (error) {
    authMessageEl.textContent = error.message;
  }
});

logoutEl.addEventListener("click", async () => {
  await requestJson("/api/logout", { method: "POST" }).catch(() => ({}));
  selectedProfileId = 0;
  localStorage.removeItem("calendarbridge.profile_id");
  showAuth();
});

initRange();
refreshEl.textContent = refreshLabel;
syncNowEl.textContent = syncLabel;
refreshEl.addEventListener("click", load);
syncNowEl.addEventListener("click", runSyncNow);
fromEl.addEventListener("change", loadEventsAndStatus);
toEl.addEventListener("change", loadEventsAndStatus);
initAuth();
