"use strict";

// ---------- API ----------
async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (res.status === 401 && !location.pathname.startsWith("/login") && !location.pathname.startsWith("/register") && !location.pathname.startsWith("/setup")) {
    location.href = "/login";
    throw new Error("unauthorized");
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data && data.detail;
    const msg = typeof detail === "string" ? detail : (detail ? JSON.stringify(detail) : res.statusText);
    throw new Error(msg);
  }
  return data;
}

function toast(msg, isError) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = "toast" + (isError ? " error" : "");
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.hidden = true; }, 3500);
}

function esc(s) {
  const d = document.createElement("div");
  d.textContent = s == null ? "" : String(s);
  return d.innerHTML;
}

const PRIORITY_LABEL = { high: "Высокий", medium: "Средний", low: "Низкий" };
const STATUS_LABEL = { new: "Новые", in_progress: "В работе", done: "Готово" };

function fmtDate(iso) {
  if (!iso) return "";
  const [y, m, d] = iso.split("-");
  return `${d}.${m}.${y}`;
}

// ---------- Auth pages ----------
async function submitAuthForm(formSel, path) {
  const form = document.querySelector(formSel);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    const body = { username: fd.get("username"), password: fd.get("password") };
    if (fd.get("code")) body.code = fd.get("code");
    try {
      await api(path, { method: "POST", body: JSON.stringify(body) });
      location.href = "/";
    } catch (err) { toast(err.message, true); }
  });
}
function initLoginPage() { submitAuthForm("#login-form", "/api/v1/auth/login"); wireLogout(); }
function initRegisterPage() { submitAuthForm("#register-form", "/api/v1/auth/register"); wireLogout(); }
function initSetupPage() { submitAuthForm("#setup-form", "/api/v1/auth/register"); }

function wireLogout() {
  const btn = document.getElementById("btn-logout");
  if (btn) btn.addEventListener("click", async () => {
    await api("/api/v1/auth/logout", { method: "POST" });
    location.href = "/login";
  });
}

// ---------- Board page ----------
let taskPageReload = null; // хук перерисовки страницы задачи (ставит initTaskPage)

function cardHtml(t) {
  const badges = [];
  if (t.priority) badges.push(`<span class="badge ${t.priority}">${PRIORITY_LABEL[t.priority] || t.priority}</span>`);
  if (t.due_date) badges.push(`<span class="badge ${t.overdue ? "overdue" : "due"}">до ${fmtDate(t.due_date)}</span>`);
  if (t.recurrence) badges.push(`<span class="badge rec">↻</span>`);
  return `<div class="card" draggable="true" data-id="${t.id}">
    <div class="card-title">${esc(t.title)}</div>
    <div class="meta">${badges.join("")}</div>
  </div>`;
}

let boardState = { tasks: [], search: "", overdue: false, priority: "", sort: "created_at:desc" };

async function loadBoard() {
  const params = new URLSearchParams();
  if (boardState.search) params.set("search", boardState.search);
  if (boardState.overdue) params.set("overdue", "true");
  if (boardState.priority) params.set("priority", boardState.priority);
  const [sortField, sortOrder] = boardState.sort.split(":");
  params.set("sort", sortField);
  params.set("order", sortOrder);
  params.set("limit", "200");
  const data = await api("/api/v1/tasks?" + params.toString());
  boardState.tasks = data.tasks;
  renderBoard();
  // доска показывает не более 200 задач — предупреждаем, если остальные скрыты
  const hint = document.getElementById("board-hint");
  if (hint) {
    hint.textContent = data.total > data.tasks.length
      ? `Показаны ${data.tasks.length} из ${data.total} — уточните фильтр или поиск`
      : "";
  }
}

function renderBoard() {
  const bodies = { new: document.querySelector('[data-drop="new"]'),
                   in_progress: document.querySelector('[data-drop="in_progress"]'),
                   done: document.querySelector('[data-drop="done"]') };
  Object.values(bodies).forEach(b => b.innerHTML = "");
  const counts = { new: 0, in_progress: 0, done: 0 };
  for (const t of boardState.tasks) {
    const col = bodies[t.status] || bodies["new"];
    col.insertAdjacentHTML("beforeend", cardHtml(t));
    counts[t.status] = (counts[t.status] || 0) + 1;
  }
  for (const [st, n] of Object.entries(counts)) {
    const el = document.querySelector(`[data-count="${st}"]`);
    if (el) el.textContent = n;
  }
  wireDragAndDrop();
  wireCardClicks();
}

function wireDragAndDrop() {
  document.querySelectorAll(".card").forEach(card => {
    card.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", card.dataset.id);
      card.classList.add("dragging");
    });
    card.addEventListener("dragend", () => card.classList.remove("dragging"));
  });
  document.querySelectorAll(".column-body").forEach(zone => {
    zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.closest(".column").classList.add("dragover"); });
    zone.addEventListener("dragleave", () => zone.closest(".column").classList.remove("dragover"));
    zone.addEventListener("drop", async (e) => {
      e.preventDefault();
      zone.closest(".column").classList.remove("dragover");
      const id = e.dataTransfer.getData("text/plain");
      const status = zone.dataset.drop;
      const task = boardState.tasks.find(t => String(t.id) === String(id));
      if (!task || task.status === status) return;
      try {
        await api(`/api/v1/tasks/${id}`, { method: "PATCH", body: JSON.stringify({ status }) });
        await loadBoard();
      } catch (err) { toast(err.message, true); }
    });
  });
}

function wireCardClicks() {
  document.querySelectorAll(".card").forEach(card => {
    card.addEventListener("click", () => { location.href = "/tasks/" + card.dataset.id; });
  });
}

// ---------- Task modal (create/edit) ----------
function openTaskModal(task) {
  const modal = document.getElementById("modal");
  const form = document.getElementById("task-form");
  form.reset();
  // form.reset() не возвращает disabled у rec-days (это не значение формы) —
  // явно сбрасываем блок повторения в исходное состояние, иначе после
  // редактирования повторяющейся задачи поле «дней» останется активным
  const recOn = document.getElementById("rec-on");
  const recDays = document.getElementById("rec-days");
  recOn.checked = false;
  recDays.disabled = true;
  recDays.value = "";
  document.getElementById("modal-title").textContent = task ? "Редактировать задачу" : "Новая задача";
  form.task_id.value = task ? task.id : "";
  if (task) {
    form.title.value = task.title;
    form.description.value = task.description || "";
    form.due_date.value = task.due_date || "";
    form.priority.value = task.priority || "";
    if (task.recurrence) {
      try {
        const days = JSON.parse(task.recurrence).every_days;
        recOn.checked = true;
        recDays.value = days;
        recDays.disabled = false;
      } catch (_) {}
    }
  }
  modal.hidden = false;
}

function initTaskModal() {
  const modal = document.getElementById("modal");
  const form = document.getElementById("task-form");
  const recOn = document.getElementById("rec-on");
  const recDays = document.getElementById("rec-days");

  recOn.addEventListener("change", () => { recDays.disabled = !recOn.checked; });

  // взаимоисключаемость в UI: срок и приоритет
  form.due_date.addEventListener("change", () => {
    if (form.due_date.value) form.priority.value = "";
  });
  form.priority.addEventListener("change", () => {
    if (form.priority.value) form.due_date.value = "";
  });
  // приоритет недоступен при повторении
  recOn.addEventListener("change", () => {
    if (recOn.checked) form.priority.value = "";
  });

  document.getElementById("modal-cancel").addEventListener("click", () => { modal.hidden = true; });
  modal.addEventListener("click", (e) => { if (e.target === modal) modal.hidden = true; });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = {
      title: form.title.value.trim(),
      description: form.description.value.trim() || null,
      due_date: form.due_date.value || null,
      priority: form.priority.value || null,
      // явный null при выключенной галочке очищает повторение (PATCH-семантика)
      recurrence: null,
    };
    if (recOn.checked) {
      const n = parseInt(recDays.value, 10);
      if (!n || n < 1) { toast("Укажите число дней ≥ 1", true); return; }
      body.recurrence = { every_days: n };
    }
    try {
      if (form.task_id.value) {
        await api(`/api/v1/tasks/${form.task_id.value}`, { method: "PATCH", body: JSON.stringify(body) });
      } else {
        await api("/api/v1/tasks", { method: "POST", body: JSON.stringify(body) });
      }
      modal.hidden = true;
      if (taskPageReload) await taskPageReload();  // страница задачи — перерисовать её
      else await loadBoard();                      // доска — перезагрузить
      toast("Сохранено");
    } catch (err) { toast(err.message, true); }
  });
}

function initBoardPage() {
  wireLogout();
  initTaskModal();
  let searchTimer;
  document.getElementById("search").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { boardState.search = e.target.value.trim(); loadBoard(); }, 250);
  });
  document.getElementById("filter-overdue").addEventListener("change", (e) => {
    boardState.overdue = e.target.checked;
    loadBoard();
  });
  document.getElementById("filter-priority").addEventListener("change", (e) => {
    boardState.priority = e.target.value;
    loadBoard();
  });
  document.getElementById("filter-sort").addEventListener("change", (e) => {
    boardState.sort = e.target.value;
    loadBoard();
  });
  document.getElementById("btn-new-task").addEventListener("click", () => openTaskModal(null));
  const importFile = document.getElementById("import-file");
  if (importFile) importFile.addEventListener("change", async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    const fmt = f.name.toLowerCase().endsWith(".csv") ? "csv" : "json";
    const fd = new FormData();
    fd.append("file", f);
    try {
      const res = await fetch(`/api/v1/import?format=${fmt}`, { method: "POST", body: fd });
      const data = await res.json().catch(() => null);
      if (!res.ok) throw new Error((data && data.detail) || res.statusText);
      const n = (v) => Array.isArray(v) ? v.length : (v || 0);
      toast(`Импорт: создано ${n(data.created)}, дубликатов пропущено ${n(data.skipped_duplicates)}, некорректных ${n(data.skipped_invalid)}`);
      await loadBoard();
    } catch (err) { toast(err.message, true); }
    e.target.value = "";
  });
  loadBoard();
}

// ---------- Task page ----------
async function initTaskPage(taskId) {
  wireLogout();
  initTaskModal(); // модалка редактирования есть в разметке страницы — подключаем обработчики
  const root = document.getElementById("task-root");

  async function render() {
    let t;
    try { t = await api(`/api/v1/tasks/${taskId}`); }
    catch (err) { root.innerHTML = `<p class="muted">Задача не найдена. <a href="/">На доску</a></p>`; return; }

    const meta = [];
    meta.push(`<span class="badge">${STATUS_LABEL[t.status] || t.status}</span>`);
    if (t.priority) meta.push(`<span class="badge ${t.priority}">Приоритет: ${PRIORITY_LABEL[t.priority]}</span>`);
    if (t.due_date) meta.push(`<span class="badge ${t.overdue ? "overdue" : "due"}">Срок: ${fmtDate(t.due_date)}${t.overdue ? " (просрочено)" : ""}</span>`);
    if (t.recurrence) {
      let days = "";
      try { days = JSON.parse(t.recurrence).every_days; } catch (_) {}
      meta.push(`<span class="badge rec">↻ каждые ${days} дн.</span>`);
    }
    meta.push(`<span class="muted">Автор: ${esc(t.author)} · создана ${fmtDate((t.created_at||"").slice(0,10))}</span>`);

    const commentsHtml = t.comments.map(c => `
      <div class="comment">
        <div class="c-head">${esc(c.author)} · ${fmtDate((c.created_at||"").slice(0,10))} ${fmtTime(c.created_at)}</div>
        <div>${esc(c.text)}</div>
      </div>`).join("") || `<p class="muted">Комментариев пока нет.</p>`;

    const historyHtml = t.history.map(h => `
      <div class="history-item">
        <span class="h-time">${fmtDate((h.created_at||"").slice(0,10))} ${fmtTime(h.created_at)}</span> ·
        <b>${esc(fieldLabel(h.field))}</b>: ${esc(h.old_value) || "—"} → ${esc(h.new_value) || "—"}
        <span class="muted">(${esc(h.changed_by)})</span>
      </div>`).join("");

    root.innerHTML = `
      <div class="task-page">
        <p><a href="/">← На доску</a></p>
        <h1>${esc(t.title)}</h1>
        <div class="task-meta">${meta.join("")}</div>
        ${t.description ? `<p>${esc(t.description).replace(/\n/g, "<br>")}</p>` : ""}
        <div class="modal-actions">
          ${t.status !== "done"
            ? `<button class="btn btn-primary" id="btn-done">✓ Завершить</button>`
            : `<button class="btn" id="btn-reopen">↩ Вернуть в работу</button>`}
          <button class="btn" id="btn-edit">✎ Редактировать</button>
          <button class="btn btn-danger" id="btn-delete">Удалить</button>
        </div>
        <div class="task-section">
          <h3>Комментарии</h3>
          <div id="comments">${commentsHtml}</div>
          <form id="comment-form" style="margin-top:10px">
            <textarea name="text" rows="2" placeholder="Новый комментарий…" required></textarea>
            <div style="margin-top:6px"><button class="btn btn-primary" type="submit">Добавить</button></div>
          </form>
        </div>
        <div class="task-section">
          <h3>История</h3>
          <div id="history">${historyHtml || `<p class="muted">Пусто.</p>`}</div>
        </div>
      </div>`;

    document.getElementById("btn-done")?.addEventListener("click", async () => {
      try { await api(`/api/v1/tasks/${taskId}`, { method: "PATCH", body: JSON.stringify({ status: "done" }) }); await render(); toast("Задача завершена"); }
      catch (err) { toast(err.message, true); }
    });
    document.getElementById("btn-reopen")?.addEventListener("click", async () => {
      try { await api(`/api/v1/tasks/${taskId}`, { method: "PATCH", body: JSON.stringify({ status: "in_progress" }) }); await render(); }
      catch (err) { toast(err.message, true); }
    });
    document.getElementById("btn-edit").addEventListener("click", () => openEditModal(t));
    document.getElementById("btn-delete").addEventListener("click", async () => {
      if (!confirm("Удалить задачу? Это действие необратимо.")) return;
      try { await api(`/api/v1/tasks/${taskId}`, { method: "DELETE" }); location.href = "/"; }
      catch (err) { toast(err.message, true); }
    });
    document.getElementById("comment-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const text = e.target.text.value.trim();
      if (!text) return;
      try {
        await api(`/api/v1/tasks/${taskId}/comments`, { method: "POST", body: JSON.stringify({ text }) });
        await render();
      } catch (err) { toast(err.message, true); }
    });
  }

  function fmtTime(iso) {
    if (!iso) return "";
    const m = String(iso).match(/T(\d{2}:\d{2})/);
    return m ? m[1] : "";
  }

  function fieldLabel(f) {
    return ({ created: "Создана", title: "Название", description: "Описание", status: "Статус",
              due_date: "Срок", priority: "Приоритет", recurrence: "Повторение",
              completed_at: "Завершена" })[f] || f;
  }

  function openEditModal(t) {
    openTaskModal(t); // модалка уже есть в разметке страницы (task.html)
  }

  taskPageReload = render; // модалка (initTaskModal) после сохранения перерисует страницу задачи
  await render();
}

// ---------- Страница /admin (смена плана 2026-12-13) ----------
function initAdminPage(isAdmin) {
  wireLogout();
  const body = document.getElementById("users-body");

  async function load() {
    let data;
    try { data = await api("/api/v1/admin/users"); }
    catch (err) { toast(err.message, true); return; }
    body.innerHTML = data.users.map(u => `
      <tr>
        <td>${u.id}</td>
        <td>${esc(u.username)}</td>
        <td>${u.is_admin ? "админ" : "пользователь"}</td>
        <td>${isAdmin
          ? `<label class="chk"><input type="checkbox" data-toggle="${u.id}" ${u.can_manage_users ? "checked" : ""}> управление пользователями</label>`
          : (u.can_manage_users ? "✓ выдано" : "—")}</td>
        <td>${fmtDate((u.created_at || "").slice(0, 10))}</td>
        <td><button class="btn" data-reset="${u.id}">Сбросить пароль</button></td>
      </tr>`).join("");
    body.querySelectorAll("[data-toggle]").forEach(cb => cb.addEventListener("change", async () => {
      try {
        await api(`/api/v1/admin/users/${cb.dataset.toggle}`, { method: "PATCH", body: JSON.stringify({ can_manage_users: cb.checked }) });
        toast("Сохранено");
      } catch (err) { toast(err.message, true); cb.checked = !cb.checked; }
    }));
    body.querySelectorAll("[data-reset]").forEach(btn => btn.addEventListener("click", async () => {
      const pw = prompt("Новый пароль (мин. 8 символов):");
      if (!pw) return;
      try {
        await api(`/api/v1/admin/users/${btn.dataset.reset}/reset-password`, { method: "POST", body: JSON.stringify({ password: pw }) });
        toast("Пароль сброшен");
      } catch (err) { toast(err.message, true); }
    }));
  }

  const form = document.getElementById("user-create");
  if (form) form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    try {
      await api("/api/v1/admin/users", { method: "POST", body: JSON.stringify({ username: fd.get("username"), password: fd.get("password") }) });
      form.reset();
      toast("Пользователь создан");
      await load();
    } catch (err) { toast(err.message, true); }
  });

  load();
}
