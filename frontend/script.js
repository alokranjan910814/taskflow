/* ══════════════════════════════════════════════
   TASKFLOW — script.js
   ══════════════════════════════════════════════ */

'use strict';

// ── Config ────────────────────────────────────
// Base URL points at VS Code Live Server origin so the CORS
// allowed-origins list in middleware.py accepts these requests.
// Change PORT to 8000 (FastAPI default) or whatever your backend runs on.
const API = 'http://127.0.0.1:8000';

// ── State ─────────────────────────────────────
const state = {
  token:         null,
  user:          null,
  projects:      [],
  currentProject: null,
  tasks:         [],          // tasks for current project
  allTasks:      [],          // tasks assigned to me (across projects)
  editingTaskId: null,
  editingProjectId: null,
};

// ══════════════════════════════════════════════
// API HELPERS
// ══════════════════════════════════════════════

async function apiFetch(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...options.headers };
  if (state.token) headers['Authorization'] = `Bearer ${state.token}`;

  const res = await fetch(`${API}${path}`, { ...options, headers });

  if (res.status === 204) return null;

  const data = await res.json().catch(() => ({}));

  if (!res.ok) {
    const msg = data.detail
      ? (typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail))
      : `HTTP ${res.status}`;
    throw new Error(msg);
  }
  return data;
}

// Form-encoded login (OAuth2PasswordRequestForm)
async function apiLogin(username, password) {
  const body = new URLSearchParams({ username, password });
  const res  = await fetch(`${API}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || 'Login failed');
  return data;
}

// ══════════════════════════════════════════════
// TOAST & UI UTILS
// ══════════════════════════════════════════════

let toastTimer = null;
function showToast(msg, type = 'success') {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className = `toast toast-${type}`;
  el.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add('hidden'), 3500);
}

function showError(elId, msg) {
  const el = document.getElementById(elId);
  if (!el) return;
  el.textContent = msg;
  el.classList.remove('hidden');
}
function clearError(elId) {
  const el = document.getElementById(elId);
  if (el) { el.textContent = ''; el.classList.add('hidden'); }
}

function setLoading(btn, loading) {
  if (loading) {
    btn.dataset.origText = btn.textContent;
    btn.innerHTML = '<span class="spinner"></span>';
    btn.disabled = true;
  } else {
    btn.textContent = btn.dataset.origText || btn.textContent;
    btn.disabled = false;
  }
}

function openModal(id)  { document.getElementById(id).classList.remove('hidden'); }
function closeModal(id) { document.getElementById(id).classList.add('hidden'); }

function badge(value, type) {
  return `<span class="badge badge-${value}">${value.replace('_', ' ')}</span>`;
}

function emptyState(icon, msg) {
  return `<div class="empty-state"><div class="empty-icon">${icon}</div><p>${msg}</p></div>`;
}

function fmtDate(iso) {
  if (!iso) return '—';
  // due_date is stored as plain text (may be "2025-08-15" or "next friday").
  // Try parsing as a date first; if it fails, show the raw string.
  const d = new Date(iso);
  if (!isNaN(d.getTime())) {
    return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
  }
  return iso; // natural-language phrase — display verbatim
}

// ══════════════════════════════════════════════
// VIEW ROUTING
// ══════════════════════════════════════════════

const VIEW_TITLES = {
  'dashboard':       'Dashboard',
  'projects':        'Projects',
  'project-detail':  'Project',
  'my-tasks':        'My Tasks',
  'quick-add':       'Quick Add',
};

function showView(name) {
  document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
  document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));

  const view = document.getElementById(`view-${name}`);
  if (view) view.classList.add('active');

  const navBtn = document.querySelector(`.nav-item[data-view="${name}"]`);
  if (navBtn) navBtn.classList.add('active');

  document.getElementById('page-title').textContent = VIEW_TITLES[name] || name;

  // Hide "New Project" button on irrelevant views
  const npBtn = document.getElementById('new-project-btn');
  npBtn.classList.toggle('hidden', name === 'project-detail');

  // Close sidebar on mobile
  if (window.innerWidth <= 768) {
    document.getElementById('sidebar').classList.remove('open');
  }
}

// ══════════════════════════════════════════════
// AUTH
// ══════════════════════════════════════════════

function saveSession(token, user) {
  state.token = token;
  state.user  = user;
  localStorage.setItem('tf_token', token);
  localStorage.setItem('tf_user',  JSON.stringify(user));
}

function clearSession() {
  state.token = null;
  state.user  = null;
  localStorage.removeItem('tf_token');
  localStorage.removeItem('tf_user');
}

function populateUserBadge(user) {
  document.getElementById('user-avatar').textContent       = (user.username || '?')[0].toUpperCase();
  document.getElementById('user-display-name').textContent = user.full_name || user.username;
  document.getElementById('user-display-email').textContent = user.email;
}

async function bootApp() {
  const token = localStorage.getItem('tf_token');
  const uRaw  = localStorage.getItem('tf_user');
  if (!token || !uRaw) return showAuthScreen();

  state.token = token;
  state.user  = JSON.parse(uRaw);

  try {
    const fresh = await apiFetch('/users/me');
    state.user = fresh;
    localStorage.setItem('tf_user', JSON.stringify(fresh));
    enterApp();
  } catch {
    clearSession();
    showAuthScreen();
  }
}

function showAuthScreen() {
  document.getElementById('auth-screen').classList.remove('hidden');
  document.getElementById('app-screen').classList.add('hidden');
}

function enterApp() {
  document.getElementById('auth-screen').classList.add('hidden');
  document.getElementById('app-screen').classList.remove('hidden');
  populateUserBadge(state.user);
  loadDashboard();
  showView('dashboard');
}

// ══════════════════════════════════════════════
// DASHBOARD
// ══════════════════════════════════════════════

async function loadDashboard() {
  try {
    const projects = await apiFetch('/projects');
    state.projects = projects;

    // Stats
    document.getElementById('stat-projects').textContent = projects.length;

    // Gather all tasks from first 5 projects for stats
    let open = 0, done = 0, urgent = 0;
    await Promise.all(projects.slice(0, 5).map(async p => {
      try {
        const res = await apiFetch(`/projects/${p.id}/tasks?page_size=100`);
        const tasks = res.items || [];
        open   += tasks.filter(t => t.status !== 'done').length;
        done   += tasks.filter(t => t.status === 'done').length;
        urgent += tasks.filter(t => t.priority === 'urgent').length;
      } catch { /* skip */ }
    }));

    document.getElementById('stat-tasks').textContent  = open;
    document.getElementById('stat-done').textContent   = done;
    document.getElementById('stat-urgent').textContent = urgent;

    // Recent projects grid (max 6)
    renderProjectCards('dashboard-projects', projects.slice(0, 6));
    populateProjectSelects();
  } catch (e) {
    showToast(e.message, 'error');
  }
}

function renderProjectCards(containerId, projects) {
  const el = document.getElementById(containerId);
  if (!projects.length) {
    el.innerHTML = emptyState('📁', 'No projects yet. Create one to get started.');
    return;
  }
  el.innerHTML = projects.map(p => `
    <div class="project-card" data-id="${p.id}">
      <h4>${escHtml(p.title)}</h4>
      <p>${escHtml(p.description || 'No description')}</p>
      <div class="project-meta">
        <span>🗂 ${p.task_count ?? '?'} tasks</span>
        <span>👥 ${p.member_count ?? '?'} members</span>
        <span>${p.is_active ? '🟢 Active' : '⚫ Inactive'}</span>
      </div>
    </div>
  `).join('');

  el.querySelectorAll('.project-card').forEach(card => {
    card.addEventListener('click', () => openProject(Number(card.dataset.id)));
  });
}

function populateProjectSelects() {
  const sel = document.getElementById('qa-project');
  sel.innerHTML = '<option value="">— select a project —</option>' +
    state.projects.map(p => `<option value="${p.id}">${escHtml(p.title)}</option>`).join('');
}

function escHtml(str) {
  return String(str ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

// ══════════════════════════════════════════════
// PROJECTS VIEW
// ══════════════════════════════════════════════

async function loadProjects() {
  try {
    const projects = await apiFetch('/projects');
    state.projects = projects;
    renderProjectCards('projects-list', projects);
    populateProjectSelects();
  } catch (e) {
    showToast(e.message, 'error');
  }
}

// Filter on client side
function filterProjects(query) {
  const q = query.toLowerCase();
  const filtered = state.projects.filter(p =>
    p.title.toLowerCase().includes(q) || (p.description || '').toLowerCase().includes(q)
  );
  renderProjectCards('projects-list', filtered);
}

// ══════════════════════════════════════════════
// PROJECT MODAL (create / edit)
// ══════════════════════════════════════════════

function openNewProjectModal() {
  state.editingProjectId = null;
  document.getElementById('modal-project-title').textContent = 'New Project';
  document.getElementById('proj-title').value = '';
  document.getElementById('proj-desc').value  = '';
  document.getElementById('proj-submit-btn').textContent = 'Create';
  clearError('proj-error');
  openModal('modal-project');
}

async function submitProject(e) {
  e.preventDefault();
  clearError('proj-error');
  const btn   = document.getElementById('proj-submit-btn');
  const title = document.getElementById('proj-title').value.trim();
  const desc  = document.getElementById('proj-desc').value.trim();

  if (!title) return showError('proj-error', 'Title is required.');
  setLoading(btn, true);
  try {
    if (state.editingProjectId) {
      await apiFetch(`/projects/${state.editingProjectId}`, {
        method: 'PATCH',
        body: JSON.stringify({ title, description: desc || null }),
      });
      showToast('Project updated');
    } else {
      await apiFetch('/projects', {
        method: 'POST',
        body: JSON.stringify({ title, description: desc || null }),
      });
      showToast('Project created');
    }
    closeModal('modal-project');
    loadDashboard();
    if (document.getElementById('view-projects').classList.contains('active')) loadProjects();
  } catch (err) {
    showError('proj-error', err.message);
  } finally {
    setLoading(btn, false);
  }
}

// ══════════════════════════════════════════════
// PROJECT DETAIL — KANBAN
// ══════════════════════════════════════════════

async function openProject(projectId) {
  const project = state.projects.find(p => p.id === projectId) ||
                  await apiFetch(`/projects/${projectId}`);
  state.currentProject = project;
  document.getElementById('page-title').textContent = project.title;
  showView('project-detail');

  // ── Cache-first render ──────────────────────────────────────────
  // Render from localStorage immediately so the list is never blank
  // while the live backend request is in flight (spec requirement).
  const cached = loadCachedTasks();
  if (cached.length) renderTaskList(cached);

  // Live fetch — overwrites cache + re-renders when data arrives
  await loadTasks();
}

async function loadTasks() {
  const pid = state.currentProject?.id;
  if (!pid) return;

  const status   = document.getElementById('filter-status').value;
  const priority = document.getElementById('filter-priority').value;
  const search   = document.getElementById('filter-search').value.trim();

  let qs = '?page_size=100';
  if (status)   qs += `&status=${status}`;
  if (priority) qs += `&priority=${priority}`;
  if (search)   qs += `&search=${encodeURIComponent(search)}`;

  try {
    const res = await apiFetch(`/projects/${pid}/tasks${qs}`);
    state.tasks = res.items || [];
    renderKanban(state.tasks);
    // Sync live data to localStorage cache and re-render the task list
    initTaskList(state.tasks);
  } catch (e) {
    showToast(e.message, 'error');
  }
}

function renderKanban(tasks) {
  const cols = { todo: [], in_progress: [], review: [], done: [] };
  tasks.forEach(t => { if (cols[t.status]) cols[t.status].push(t); });

  Object.entries(cols).forEach(([status, items]) => {
    const container = document.getElementById(`col-${status}`);
    const counter   = document.getElementById(`count-${status}`);
    counter.textContent = items.length;

    if (!items.length) {
      container.innerHTML = `<div class="empty-state" style="padding:24px 8px;font-size:12px">No tasks</div>`;
      return;
    }
    container.innerHTML = items.map(t => taskCardHTML(t)).join('');
    container.querySelectorAll('.task-card').forEach(card => {
      card.addEventListener('click', () => openTaskDetail(Number(card.dataset.id)));
    });
  });
}

function taskCardHTML(t) {
  const due = t.due_date ? `<span title="Due ${fmtDate(t.due_date)}">📅 ${fmtDate(t.due_date)}</span>` : '';
  return `
    <div class="task-card" data-id="${t.id}">
      <div class="task-card-title">${escHtml(t.title)}</div>
      <div class="task-card-meta">
        ${badge(t.priority)}
        ${t.estimated_hours ? `<span class="muted">⏱ ${t.estimated_hours}h</span>` : ''}
        ${due}
      </div>
    </div>`;
}

// ══════════════════════════════════════════════
// TASK MODAL (create / edit)
// ══════════════════════════════════════════════

function openNewTaskModal() {
  state.editingTaskId = null;
  document.getElementById('modal-task-title').textContent = 'New Task';
  document.getElementById('task-submit-btn').textContent  = 'Create';
  document.getElementById('form-task').reset();
  document.getElementById('task-editing-id').value = '';
  clearError('task-error');
  openModal('modal-task');
}

function openEditTaskModal(task) {
  state.editingTaskId = task.id;
  document.getElementById('modal-task-title').textContent = 'Edit Task';
  document.getElementById('task-submit-btn').textContent  = 'Save';
  document.getElementById('task-editing-id').value = task.id;
  document.getElementById('task-title').value    = task.title;
  document.getElementById('task-desc').value     = task.description || '';
  document.getElementById('task-priority').value = task.priority;
  document.getElementById('task-status').value   = task.status;
  document.getElementById('task-tags').value     = task.tags || '';
  document.getElementById('task-hours').value    = task.estimated_hours || '';
  // due_date is plain text — set directly into the text input
  document.getElementById('task-due').value      = task.due_date || '';
  clearError('task-error');
  closeModal('modal-task-detail');
  openModal('modal-task');
}

async function submitTask(e) {
  e.preventDefault();
  clearError('task-error');
  const btn = document.getElementById('task-submit-btn');
  const pid = state.currentProject?.id;

  const payload = {
    title:           document.getElementById('task-title').value.trim(),
    description:     document.getElementById('task-desc').value.trim() || null,
    priority:        document.getElementById('task-priority').value,
    status:          document.getElementById('task-status').value,
    tags:            document.getElementById('task-tags').value.trim() || null,
    estimated_hours: parseFloat(document.getElementById('task-hours').value) || null,
    // due_date is plain text — send as-is (e.g. "2025-08-15" or "next friday")
    due_date:        document.getElementById('task-due').value.trim() || null,
  };

  if (!payload.title) return showError('task-error', 'Title is required.');
  setLoading(btn, true);

  try {
    if (state.editingTaskId) {
      await apiFetch(`/tasks/${state.editingTaskId}`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      });
      showToast('Task updated');
    } else {
      if (!pid) throw new Error('No project selected');
      await apiFetch(`/projects/${pid}/tasks`, {
        method: 'POST',
        body: JSON.stringify({ ...payload, project_id: pid }),
      });
      showToast('Task created');
    }
    closeModal('modal-task');
    await loadTasks();
  } catch (err) {
    showError('task-error', err.message);
  } finally {
    setLoading(btn, false);
  }
}

// ══════════════════════════════════════════════
// TASK DETAIL MODAL
// ══════════════════════════════════════════════

let detailTaskCache = null;

async function openTaskDetail(taskId) {
  try {
    const task = await apiFetch(`/tasks/${taskId}`);
    detailTaskCache = task;
    renderTaskDetail(task);
    openModal('modal-task-detail');
    loadComments(taskId);
  } catch (e) {
    showToast(e.message, 'error');
  }
}

function renderTaskDetail(task) {
  document.getElementById('task-detail-title').textContent = task.title;
  const body = document.getElementById('task-detail-body');
  body.innerHTML = `
    <div class="task-detail-meta">
      ${badge(task.status)}
      ${badge(task.priority)}
      ${task.due_date ? `<span class="badge badge-todo">📅 Due ${fmtDate(task.due_date)}</span>` : ''}
      ${task.estimated_hours ? `<span class="badge badge-todo">⏱ ${task.estimated_hours}h</span>` : ''}
      <span class="badge badge-todo">Score: ${task.priority_score}</span>
    </div>
    ${task.description ? `<p class="task-detail-desc">${escHtml(task.description)}</p>` : ''}
    ${task.tags ? `<p class="muted">🏷 ${escHtml(task.tags)}</p>` : ''}
    ${task.ai_summary ? `
      <div class="task-detail-ai">
        <strong>✨ AI Summary</strong>
        ${escHtml(task.ai_summary)}
      </div>` : ''}
    <p class="muted">Created ${fmtDate(task.created_at)}
      ${task.completed_at ? ` · Completed ${fmtDate(task.completed_at)}` : ''}
    </p>
  `;

  // Wire footer buttons
  document.getElementById('task-detail-edit').onclick = () => openEditTaskModal(task);
  document.getElementById('task-detail-delete').onclick = () => deleteTask(task.id);
  document.getElementById('task-detail-summarise').onclick = () => summariseTask(task.id);
}

async function deleteTask(taskId) {
  if (!confirm('Delete this task? This cannot be undone.')) return;
  try {
    await apiFetch(`/tasks/${taskId}`, { method: 'DELETE' });
    closeModal('modal-task-detail');
    showToast('Task deleted');
    await loadTasks();
  } catch (e) {
    showToast(e.message, 'error');
  }
}

async function summariseTask(taskId) {
  const btn = document.getElementById('task-detail-summarise');
  setLoading(btn, true);
  try {
    const res = await apiFetch(`/tasks/${taskId}/summarise`, { method: 'POST' });
    showToast('AI summary generated');
    // Refresh detail
    detailTaskCache.ai_summary = res.summary;
    renderTaskDetail(detailTaskCache);
  } catch (e) {
    showToast(e.message, 'error');
  } finally {
    setLoading(btn, false);
  }
}

// ══════════════════════════════════════════════
// COMMENTS
// ══════════════════════════════════════════════

async function loadComments(taskId) {
  try {
    const comments = await apiFetch(`/tasks/${taskId}/comments`);
    const list = document.getElementById('comments-list');
    if (!comments.length) {
      list.innerHTML = `<p class="muted" style="font-size:13px">No comments yet.</p>`;
      return;
    }
    list.innerHTML = comments.map(c => `
      <div class="comment-item">
        <div class="comment-author">${escHtml(c.author?.username || 'User')}</div>
        ${escHtml(c.content)}
      </div>
    `).join('');
  } catch { /* silent */ }
}

async function postComment(taskId) {
  const input = document.getElementById('comment-input');
  const content = input.value.trim();
  if (!content) return;
  const btn = document.getElementById('comment-submit');
  setLoading(btn, true);
  try {
    await apiFetch(`/tasks/${taskId}/comments`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    });
    input.value = '';
    await loadComments(taskId);
  } catch (e) {
    showToast(e.message, 'error');
  } finally {
    setLoading(btn, false);
  }
}

// ══════════════════════════════════════════════
// MY TASKS
// ══════════════════════════════════════════════

async function loadMyTasks() {
  const list = document.getElementById('my-tasks-list');
  list.innerHTML = `<div class="empty-state"><span class="spinner"></span></div>`;
  try {
    const projects = state.projects.length ? state.projects : await apiFetch('/projects');
    state.projects = projects;

    const allTasks = [];
    await Promise.all(projects.map(async p => {
      try {
        const res = await apiFetch(`/projects/${p.id}/tasks?page_size=100&assignee_id=${state.user.id}`);
        (res.items || []).forEach(t => { t._projectTitle = p.title; allTasks.push(t); });
      } catch { /* skip */ }
    }));

    state.allTasks = allTasks;
    if (!allTasks.length) {
      list.innerHTML = emptyState('✅', 'No tasks assigned to you.');
      return;
    }
    list.innerHTML = allTasks.map(t => `
      <div class="task-list-item" data-id="${t.id}">
        <div class="task-list-item-title">${escHtml(t.title)}</div>
        <div class="task-list-item-meta">
          <span class="muted" style="font-size:12px">${escHtml(t._projectTitle)}</span>
          ${badge(t.priority)}
          ${badge(t.status)}
        </div>
      </div>
    `).join('');

    list.querySelectorAll('.task-list-item').forEach(item => {
      item.addEventListener('click', () => openTaskDetail(Number(item.dataset.id)));
    });
  } catch (e) {
    showToast(e.message, 'error');
  }
}

// ══════════════════════════════════════════════
// QUICK ADD
// ══════════════════════════════════════════════

async function quickPreview() {
  const text = document.getElementById('qa-text').value.trim();
  const btn  = document.getElementById('qa-preview-btn');
  clearError('qa-error');
  document.getElementById('qa-success').classList.add('hidden');

  if (!text) return showError('qa-error', 'Please enter a task description.');
  setLoading(btn, true);

  try {
    const data = await apiFetch('/quick-add/parse', {
      method: 'POST',
      body: JSON.stringify({ text }),
    });
    const preview = document.getElementById('qa-preview');
    preview.classList.remove('hidden');
    preview.innerHTML = `
      <p><strong>Title</strong><br>${escHtml(data.title || '—')}</p>
      <p><strong>Description</strong><br>${escHtml(data.description || '—')}</p>
      <p><strong>Priority</strong> ${badge(data.priority || 'medium')}
         &nbsp;<strong>Est. Hours</strong> ${data.estimated_hours ?? '—'}</p>
      ${data.tags?.length ? `<p><strong>Tags</strong><br>${data.tags.map(t => `<span class="badge badge-todo">${escHtml(t)}</span>`).join(' ')}</p>` : ''}
    `;
  } catch (e) {
    showError('qa-error', e.message);
  } finally {
    setLoading(btn, false);
  }
}

async function quickCreate() {
  const text      = document.getElementById('qa-text').value.trim();
  const projectId = document.getElementById('qa-project').value;
  const btn       = document.getElementById('qa-create-btn');
  clearError('qa-error');
  document.getElementById('qa-success').classList.add('hidden');

  if (!text)      return showError('qa-error', 'Please enter a task description.');
  if (!projectId) return showError('qa-error', 'Please select a project.');

  setLoading(btn, true);
  try {
    const task = await apiFetch(`/quick-add/create?project_id=${projectId}`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    });
    document.getElementById('qa-text').value = '';
    document.getElementById('qa-preview').classList.add('hidden');
    const succ = document.getElementById('qa-success');
    succ.textContent = `✅ Task "${task.title}" created successfully.`;
    succ.classList.remove('hidden');
    showToast('Task created via Quick Add');
  } catch (e) {
    showError('qa-error', e.message);
  } finally {
    setLoading(btn, false);
  }
}

// ══════════════════════════════════════════════
// TASK LIST — localStorage cache key
// ══════════════════════════════════════════════

const LS_TASKS_KEY = 'tf_tasks_cache';

/**
 * Persist the current task list to localStorage as a JSON string.
 * Called every time the list changes (add / edit / delete / fresh fetch).
 */
function saveTasks(tasks) {
  try {
    localStorage.setItem(LS_TASKS_KEY, JSON.stringify(tasks));
  } catch { /* storage full — silent */ }
}

/**
 * Return the cached task array from localStorage, or [] if nothing is stored.
 * Called on page load so the list is populated immediately, before the
 * backend request completes.
 */
function loadCachedTasks() {
  try {
    const raw = localStorage.getItem(LS_TASKS_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

// ══════════════════════════════════════════════
// TASK LIST — DOM rendering with createElement
// ══════════════════════════════════════════════

/**
 * Render `tasks` into #task-items-list using createElement + appendChild.
 *
 * User-supplied text (title, due_date) is ALWAYS set via .textContent,
 * never concatenated into an innerHTML string.
 *
 * Each item gets Edit and Delete buttons wired with addEventListener.
 */
function renderTaskList(tasks) {
  const ul = document.getElementById('task-items-list');
  if (!ul) return;

  // Clear previous items safely
  while (ul.firstChild) ul.removeChild(ul.firstChild);

  if (!tasks.length) {
    const empty = document.createElement('li');
    empty.className = 'task-item';
    empty.style.justifyContent = 'center';
    empty.style.color = 'var(--text-muted)';
    empty.style.fontSize = '13px';
    empty.textContent = 'No tasks yet — add one above.';
    ul.appendChild(empty);
    return;
  }

  tasks.forEach(task => ul.appendChild(buildTaskItem(task)));
}

/**
 * Build a single <li class="task-item"> for the given task object.
 * Returns the element; does not append it.
 */
function buildTaskItem(task) {
  const li = document.createElement('li');
  li.className  = 'task-item';
  li.dataset.id = task.id;

  // Priority badge — textContent, not innerHTML
  const priorityBadge = document.createElement('span');
  priorityBadge.className   = `badge badge-${task.priority}`;
  priorityBadge.textContent = task.priority;

  // Title — textContent for user-supplied string
  const titleSpan = document.createElement('span');
  titleSpan.className   = 'task-item-title';
  titleSpan.textContent = task.title;       // ← user value via textContent

  // Due date — textContent
  const dueSpan = document.createElement('span');
  dueSpan.className   = 'task-item-due';
  dueSpan.textContent = task.due_date ? '\uD83D\uDCC5 ' + task.due_date : '';

  // Controls
  const controls = document.createElement('div');
  controls.className = 'task-item-controls';

  // Edit — addEventListener, no inline onclick
  const editBtn = document.createElement('button');
  editBtn.type        = 'button';
  editBtn.className   = 'task-item-edit';
  editBtn.textContent = 'Edit';
  editBtn.setAttribute('aria-label', 'Edit task: ' + task.title);
  editBtn.addEventListener('click', () => startInlineEdit(li, task));

  // Delete — addEventListener, no inline onclick
  const delBtn = document.createElement('button');
  delBtn.type        = 'button';
  delBtn.className   = 'task-item-delete';
  delBtn.textContent = 'Delete';
  delBtn.setAttribute('aria-label', 'Delete task: ' + task.title);
  delBtn.addEventListener('click', () => deleteTaskItem(task.id, li));

  controls.appendChild(editBtn);
  controls.appendChild(delBtn);

  li.appendChild(priorityBadge);
  li.appendChild(titleSpan);
  li.appendChild(dueSpan);
  li.appendChild(controls);

  return li;
}

// ══════════════════════════════════════════════
// TASK LIST — inline edit
// ══════════════════════════════════════════════

function startInlineEdit(li, task) {
  if (li.querySelector('.task-item-edit-row')) return; // already editing

  const titleSpan = li.querySelector('.task-item-title');
  const controls  = li.querySelector('.task-item-controls');

  titleSpan.style.display = 'none';
  controls.style.display  = 'none';

  const editRow = document.createElement('div');
  editRow.className = 'task-item-edit-row';

  const input = document.createElement('input');
  input.type      = 'text';
  input.className = 'task-item-edit-input';
  input.maxLength = 300;
  input.value     = task.title;
  input.setAttribute('aria-label', 'Edit task title');

  const saveBtn = document.createElement('button');
  saveBtn.type        = 'button';
  saveBtn.className   = 'task-item-save';
  saveBtn.textContent = 'Save';

  const cancelBtn = document.createElement('button');
  cancelBtn.type        = 'button';
  cancelBtn.className   = 'task-item-cancel';
  cancelBtn.textContent = 'Cancel';

  // Save — addEventListener
  saveBtn.addEventListener('click', async () => {
    const newTitle = input.value.trim();
    if (!newTitle) {
      input.style.borderColor = 'var(--danger)';
      input.focus();
      return;
    }
    setLoading(saveBtn, true);
    try {
      await apiFetch('/tasks/' + task.id, {
        method: 'PATCH',
        body: JSON.stringify({ title: newTitle }),
      });
      state.tasks = state.tasks.map(t =>
        t.id === task.id ? Object.assign({}, t, { title: newTitle }) : t
      );
      saveTasks(state.tasks);
      renderTaskList(state.tasks);
      showToast('Task updated');
      loadTasks(); // refresh kanban
    } catch (e) {
      showToast(e.message, 'error');
      setLoading(saveBtn, false);
    }
  });

  // Cancel — addEventListener
  cancelBtn.addEventListener('click', () => renderTaskList(state.tasks));

  editRow.appendChild(input);
  editRow.appendChild(saveBtn);
  editRow.appendChild(cancelBtn);

  li.insertBefore(editRow, controls);
  input.focus();
  input.select();
}

// ══════════════════════════════════════════════
// TASK LIST — delete item
// ══════════════════════════════════════════════

async function deleteTaskItem(taskId, li) {
  if (!confirm('Delete this task? This cannot be undone.')) return;

  li.style.opacity       = '0.4';
  li.style.pointerEvents = 'none';

  try {
    await apiFetch('/tasks/' + taskId, { method: 'DELETE' });
    state.tasks = state.tasks.filter(t => t.id !== taskId);
    saveTasks(state.tasks);
    renderTaskList(state.tasks);
    showToast('Task deleted');
    loadTasks(); // refresh kanban
  } catch (e) {
    li.style.opacity       = '';
    li.style.pointerEvents = '';
    showToast(e.message, 'error');
  }
}

// ══════════════════════════════════════════════
// TASK LIST — validation helpers
// ══════════════════════════════════════════════

/**
 * Validate the add-task title field.
 * Shows an error element if blank; clears it when valid.
 * Returns true if the value is acceptable.
 */
function validateAddTaskTitle() {
  const input = document.getElementById('at-title');
  const error = document.getElementById('at-title-error');
  if (!input || !error) return true;

  const trimmed = input.value.trim();
  if (!trimmed) {
    error.textContent = 'Title is required and cannot be blank.';
    input.setAttribute('aria-invalid', 'true');
    input.style.borderColor = 'var(--danger)';
    return false;
  }
  // Clear the error as soon as the field becomes valid
  error.textContent = '';
  input.removeAttribute('aria-invalid');
  input.style.borderColor = '';
  return true;
}

// ══════════════════════════════════════════════
// TASK LIST — add-task form submit
// ══════════════════════════════════════════════

/**
 * Handle #add-task-form submit.
 * event.preventDefault() stops the browser's native form navigation.
 * Validates title, POSTs to backend, saves cache, re-renders via
 * createElement (never innerHTML for user values).
 */
async function handleAddTaskSubmit(e) {
  e.preventDefault();  // required by spec — no native form submission

  if (!validateAddTaskTitle()) return;

  const pid = state.currentProject && state.currentProject.id;
  if (!pid) { showToast('No project selected', 'error'); return; }

  const titleInput    = document.getElementById('at-title');
  const dueInput      = document.getElementById('at-due');
  const priorityInput = document.getElementById('at-priority');
  const submitBtn     = e.target.querySelector('button[type="submit"]');

  const payload = {
    title:      titleInput.value.trim(),
    due_date:   dueInput.value.trim() || null,
    priority:   priorityInput.value,
    project_id: pid,
  };

  setLoading(submitBtn, true);
  try {
    const newTask = await apiFetch('/projects/' + pid + '/tasks', {
      method: 'POST',
      body: JSON.stringify(payload),
    });

    // Prepend so the newest task appears first
    state.tasks = [newTask].concat(state.tasks);
    saveTasks(state.tasks);      // JSON.stringify → localStorage
    renderTaskList(state.tasks); // createElement → DOM

    // Reset form
    titleInput.value    = '';
    dueInput.value      = '';
    priorityInput.value = 'medium';

    showToast('Task added');
    loadTasks(); // refresh kanban columns
  } catch (err) {
    showToast(err.message, 'error');
  } finally {
    setLoading(submitBtn, false);
  }
}

/**
 * Called after tasks load from the backend.
 * Writes live data back to cache and re-renders the list.
 */
function initTaskList(liveTasks) {
  state.tasks = liveTasks;
  saveTasks(liveTasks);      // JSON.stringify → localStorage
  renderTaskList(liveTasks); // createElement → DOM
}

// ══════════════════════════════════════════════
// EVENT WIRING
// ══════════════════════════════════════════════

document.addEventListener('DOMContentLoaded', () => {

  // ── Auth tabs ──────────────────────────────
  document.querySelectorAll('.auth-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.auth-tab, .auth-form').forEach(el => el.classList.remove('active'));
      tab.classList.add('active');
      document.getElementById(`${tab.dataset.tab}-form`).classList.add('active');
    });
  });

  // ── Login form ─────────────────────────────
  document.getElementById('login-form').addEventListener('submit', async e => {
    e.preventDefault();
    clearError('login-error');
    const btn      = e.target.querySelector('button[type="submit"]');
    const username = document.getElementById('login-username').value.trim();
    const password = document.getElementById('login-password').value;
    setLoading(btn, true);
    try {
      const { access_token } = await apiLogin(username, password);
      state.token = access_token;
      const user  = await apiFetch('/users/me');
      saveSession(access_token, user);
      enterApp();
    } catch (err) {
      showError('login-error', err.message);
    } finally {
      setLoading(btn, false);
    }
  });

  // ── Register form ──────────────────────────
  document.getElementById('register-form').addEventListener('submit', async e => {
    e.preventDefault();
    clearError('register-error');
    const btn = e.target.querySelector('button[type="submit"]');
    const payload = {
      username:  document.getElementById('reg-username').value.trim(),
      email:     document.getElementById('reg-email').value.trim(),
      full_name: document.getElementById('reg-fullname').value.trim() || null,
      password:  document.getElementById('reg-password').value,
    };
    setLoading(btn, true);
    try {
      await apiFetch('/auth/register', { method: 'POST', body: JSON.stringify(payload) });
      showToast('Account created — please sign in');
      document.querySelector('.auth-tab[data-tab="login"]').click();
      document.getElementById('login-username').value = payload.username;
    } catch (err) {
      showError('register-error', err.message);
    } finally {
      setLoading(btn, false);
    }
  });

  // ── Logout ─────────────────────────────────
  document.getElementById('logout-btn').addEventListener('click', () => {
    clearSession();
    showAuthScreen();
  });

  // ── Sidebar toggle ─────────────────────────
  document.getElementById('sidebar-toggle').addEventListener('click', () => {
    document.getElementById('sidebar').classList.toggle('open');
  });
  document.getElementById('sidebar-close').addEventListener('click', () => {
    document.getElementById('sidebar').classList.remove('open');
  });

  // ── Nav items ──────────────────────────────
  document.querySelectorAll('.nav-item').forEach(btn => {
    btn.addEventListener('click', () => {
      const view = btn.dataset.view;
      showView(view);
      if (view === 'projects')  loadProjects();
      if (view === 'my-tasks')  loadMyTasks();
      if (view === 'dashboard') loadDashboard();
      if (view === 'quick-add') populateProjectSelects();
    });
  });

  // ── New project button ─────────────────────
  document.getElementById('new-project-btn').addEventListener('click', openNewProjectModal);

  // ── Project form ───────────────────────────
  document.getElementById('form-project').addEventListener('submit', submitProject);

  // ── Task filters ───────────────────────────
  ['filter-status', 'filter-priority'].forEach(id => {
    document.getElementById(id).addEventListener('change', loadTasks);
  });
  document.getElementById('filter-search').addEventListener('input', () => {
    clearTimeout(document.getElementById('filter-search')._timer);
    document.getElementById('filter-search')._timer = setTimeout(loadTasks, 350);
  });

  // ── Project search ─────────────────────────
  document.getElementById('project-search').addEventListener('input', e => {
    filterProjects(e.target.value);
  });

  // ── Add task button ────────────────────────
  document.getElementById('add-task-btn').addEventListener('click', openNewTaskModal);

  // ── Task form ──────────────────────────────
  document.getElementById('form-task').addEventListener('submit', submitTask);

  // ── Back to projects ───────────────────────
  document.getElementById('back-to-projects').addEventListener('click', () => {
    state.currentProject = null;
    showView('projects');
    loadProjects();
  });

  // ── Modal close buttons ────────────────────
  document.querySelectorAll('.modal-close, [data-modal]').forEach(btn => {
    btn.addEventListener('click', () => {
      if (btn.dataset.modal) closeModal(btn.dataset.modal);
    });
  });

  // ── Close modal on overlay click ───────────
  document.querySelectorAll('.modal-overlay').forEach(overlay => {
    overlay.addEventListener('click', e => {
      if (e.target === overlay) closeModal(overlay.id);
    });
  });

  // ── Quick add ──────────────────────────────
  document.getElementById('qa-preview-btn').addEventListener('click', quickPreview);
  document.getElementById('qa-create-btn').addEventListener('click', quickCreate);

  // ── Comment submit ─────────────────────────
  document.getElementById('comment-submit').addEventListener('click', () => {
    if (detailTaskCache) postComment(detailTaskCache.id);
  });

  // ── Add-task form (spec requirements §3-6) ─
  const addTaskForm = document.getElementById('add-task-form');
  if (addTaskForm) {
    // Submit — preventDefault + validate + POST + cache + createElement render
    addTaskForm.addEventListener('submit', handleAddTaskSubmit);

    // Live validation: clear error as soon as the title field becomes valid,
    // so the error message disappears the moment the user starts typing
    const titleInput = document.getElementById('at-title');
    if (titleInput) {
      titleInput.addEventListener('input', () => {
        // Only validate (and clear the error) if an error is already showing
        if (document.getElementById('at-title-error').textContent) {
          validateAddTaskTitle();
        }
      });
    }
  }

  // ── Boot ───────────────────────────────────
  bootApp();
});
