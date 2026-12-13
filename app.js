// ===== Capsula: клиентская логика (данные приходят с сервера) =====

// ===== КУРСОР =====
const dot = document.getElementById('cursor-dot');
const circle = document.getElementById('cursor-circle');
let mouseX = 0, mouseY = 0;
let circleX = 0, circleY = 0;

document.addEventListener('mousemove', e => {
  mouseX = e.clientX; mouseY = e.clientY;
  dot.style.left = mouseX + 'px'; dot.style.top = mouseY + 'px';
});

function animateCircle() {
  circleX += (mouseX - circleX) * 0.15;
  circleY += (mouseY - circleY) * 0.15;
  circle.style.left = circleX + 'px'; circle.style.top = circleY + 'px';
  requestAnimationFrame(animateCircle);
}
animateCircle();

document.querySelectorAll('button, a, .card, .med-card, input, select').forEach(el => {
  el.addEventListener('mouseenter', () => circle.classList.add('hover'));
  el.addEventListener('mouseleave', () => circle.classList.remove('hover'));
});

// ===== ТЕМА =====
const themeBtn = document.getElementById('theme-toggle');
themeBtn.addEventListener('click', () => {
  const isDark = document.body.getAttribute('data-theme') === 'dark';
  document.body.setAttribute('data-theme', isDark ? 'light' : 'dark');
  themeBtn.innerText = isDark ? '🌙 Тема' : '☀️ Тема';
});

// ===== ВСПОМОГАТЕЛЬНОЕ =====
function val(id) { return document.getElementById(id).value; }
function setVal(id, v) { document.getElementById(id).value = v ?? ''; }
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function formatDate(iso) {
  if (!iso) return '—';
  const [y, m, d] = iso.split('-');
  return `${d}.${m}.${y}`;
}
function toast(text, type = 'info') {
  let box = document.getElementById('toast');
  if (!box) {
    box = document.createElement('div');
    box.id = 'toast';
    document.body.appendChild(box);
  }
  box.textContent = text;
  box.className = 'toast ' + type;
  box.classList.add('show');
  clearTimeout(box._timer);
  box._timer = setTimeout(() => box.classList.remove('show'), 3500);
}

// ===== API =====
const TOKEN_KEY = 'capsula_token';

function api(path, options = {}) {
  const token = localStorage.getItem(TOKEN_KEY);
  const headers = options.headers || {};
  if (token) headers['Authorization'] = 'Bearer ' + token;
  if (options.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(options.json);
    delete options.json;
  }
  return fetch(path, { ...options, headers }).then(async res => {
    let data = null;
    try { data = await res.json(); } catch { /* пустой ответ */ }
    if (!res.ok) {
      const msg = data && data.detail ? data.detail : `Ошибка сервера (${res.status})`;
      throw new Error(msg);
    }
    return data;
  });
}

const state = { user: null, medicines: [], reminders: [], family: [], integrations: null };

// ===== АВТОРИЗАЦИЯ =====
function openAuth() { document.getElementById('auth-login').classList.add('active'); }
function closeAuth() {
  document.getElementById('auth-login').classList.remove('active');
  document.getElementById('auth-register').classList.remove('active');
}
function openLogin() {
  document.getElementById('auth-register').classList.remove('active');
  document.getElementById('auth-login').classList.add('active');
}
function openRegister() {
  document.getElementById('auth-login').classList.remove('active');
  document.getElementById('auth-register').classList.add('active');
}

async function register() {
  const err = document.getElementById('reg-error');
  err.innerText = '';
  try {
    const data = await api('/api/auth/register', {
      method: 'POST',
      json: { name: val('reg-name'), email: val('reg-email'), password: val('reg-password') },
    });
    localStorage.setItem(TOKEN_KEY, data.token);
    closeAuth();
    await enterApp();
  } catch (e) { err.innerText = e.message; }
}

async function login() {
  const err = document.getElementById('login-error');
  err.innerText = '';
  try {
    const data = await api('/api/auth/login', {
      method: 'POST',
      json: { email: val('login-email'), password: val('login-password') },
    });
    localStorage.setItem(TOKEN_KEY, data.token);
    closeAuth();
    await enterApp();
  } catch (e) { err.innerText = e.message; }
}

async function guestLogin() {
  try {
    const data = await api('/api/auth/demo', { method: 'POST' });
    localStorage.setItem(TOKEN_KEY, data.token);
    closeAuth();
    await enterApp();
  } catch (e) { toast('Не удалось войти в демо: ' + e.message, 'error'); }
}

async function logout() {
  try { await api('/api/auth/logout', { method: 'POST' }); } catch { /* сессия уже истекла */ }
  localStorage.removeItem(TOKEN_KEY);
  closeApp();
}

function renderProfile() {
  if (!state.user) return;
  document.getElementById('profile-name').innerText = state.user.name;
  document.getElementById('profile-email').innerText = state.user.email;
}

function openProfileModal() {
  if (!state.user) return;
  setVal('prof-name', state.user.name);
  setVal('prof-email', state.user.email);
  setVal('prof-password', '');
  document.getElementById('prof-error').innerText = '';
  document.getElementById('profile-modal').classList.add('active');
}
function closeProfileModal() { document.getElementById('profile-modal').classList.remove('active'); }

async function saveProfile() {
  const err = document.getElementById('prof-error');
  err.innerText = '';
  try {
    state.user = await api('/api/me', {
      method: 'PATCH',
      json: { name: val('prof-name'), email: val('prof-email'), password: val('prof-password') },
    });
    closeProfileModal();
    renderProfile();
    toast('Профиль сохранён ✓');
  } catch (e) { err.innerText = e.message; }
}

// ===== СТАТУС ЛЕКАРСТВА =====
function getStatus(expiry) {
  if (!expiry) return 'ok';
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const diff = (new Date(expiry) - today) / (1000 * 60 * 60 * 24);
  if (diff < 0) return 'expired';
  if (diff <= 30) return 'soon';
  return 'ok';
}

const STATUS_LABELS = { ok: 'В норме', soon: 'Истекает', expired: 'Просрочено' };
let currentFilter = 'all';

function setFilter(f) {
  currentFilter = f;
  document.querySelectorAll('.chip').forEach(c => c.classList.toggle('active', c.dataset.filter === f));
  renderMedicines();
}

function renderMedicines() {
  const grid = document.getElementById('medicines-grid');
  const q = (val('search-input') || '').toLowerCase().trim();
  const list = state.medicines.filter(m => {
    const matches = !q || (m.name || '').toLowerCase().includes(q) || (m.purpose || '').toLowerCase().includes(q);
    return matches && (currentFilter === 'all' || getStatus(m.expiry) === currentFilter);
  });

  if (list.length === 0) {
    grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;">
      <div class="empty-icon">💊</div>
      <h3>Ничего не найдено</h3>
      <p>${state.medicines.length === 0 ? 'Добавьте первое лекарство — и оно появится здесь.' : 'Попробуйте изменить поиск или фильтр.'}</p>
      ${state.medicines.length === 0 ? '<button class="btn-primary" onclick="openModal()">+ Добавить лекарство</button>' : ''}
    </div>`;
    return;
  }

  grid.innerHTML = list.map(m => {
    const st = getStatus(m.expiry);
    return `<div class="med-card ${st}">
      <div class="med-header"><h3>${esc(m.name)}</h3><span class="badge ${st}">${STATUS_LABELS[st]}</span></div>
      <p><strong>Назначение:</strong> ${esc(m.purpose) || '—'}</p>
      <p><strong>Количество:</strong> ${m.quantity} ${esc(m.unit)}</p>
      <p><strong>Годен до:</strong> ${formatDate(m.expiry)}</p>
      ${m.dosage ? `<p><strong>Дозировка:</strong> ${esc(m.dosage)}</p>` : ''}
      <div class="med-actions">
        <button class="btn-mini" onclick="editMedicine(${m.id})">Изменить</button>
        <button class="btn-mini danger" onclick="deleteMedicine(${m.id})">Удалить</button>
      </div>
    </div>`;
  }).join('');
}

async function saveMedicine() {
  const name = val('med-name').trim();
  const data = {
    name,
    purpose: val('med-purpose').trim(),
    quantity: val('med-quantity'),
    unit: val('med-unit'),
    expiry: val('med-expiry'),
    dosage: val('med-dosage').trim(),
  };
  if (!name || !data.quantity || !data.expiry) {
    toast('Заполните название, количество и срок годности.', 'error');
    return;
  }
  const editId = val('med-edit-id');
  try {
    if (editId) {
      const updated = await api('/api/medicines/' + editId, { method: 'PUT', json: data });
      const i = state.medicines.findIndex(x => x.id == editId);
      if (i >= 0) state.medicines[i] = updated;
    } else {
      state.medicines.push(await api('/api/medicines', { method: 'POST', json: data }));
    }
    closeModal();
    renderMedicines();
  } catch (e) { toast(e.message, 'error'); }
}

function editMedicine(id) {
  const m = state.medicines.find(x => x.id == id);
  if (!m) return;
  setVal('med-edit-id', m.id);
  setVal('med-name', m.name);
  setVal('med-purpose', m.purpose);
  setVal('med-quantity', m.quantity);
  setVal('med-unit', m.unit);
  setVal('med-expiry', m.expiry);
  setVal('med-dosage', m.dosage);
  document.getElementById('modal-title').innerText = 'Изменить лекарство';
  openModal();
}

async function deleteMedicine(id) {
  const m = state.medicines.find(x => x.id == id);
  if (!m) return;
  if (!confirm(`Удалить «${m.name}»?`)) return;
  try {
    await api('/api/medicines/' + id, { method: 'DELETE' });
    state.medicines = state.medicines.filter(x => x.id != id);
    renderMedicines();
  } catch (e) { toast(e.message, 'error'); }
}

// ===== ПЕРЕХОД МЕЖДУ ЭКРАНАМИ =====
function openApp() {
  if (!localStorage.getItem(TOKEN_KEY)) { openAuth(); return; }
  enterApp();
}

async function enterApp() {
  try {
    const [user, meds, rems, fam, integrations] = await Promise.all([
      api('/api/me'),
      api('/api/medicines'),
      api('/api/reminders'),
      api('/api/family'),
      api('/api/integrations'),
    ]);
    state.user = user;
    state.medicines = meds;
    state.reminders = rems;
    state.family = fam;
    state.integrations = integrations;
  } catch (e) {
    localStorage.removeItem(TOKEN_KEY);
    toast('Сервер недоступен или сессия истекла. Войдите заново.', 'error');
    openAuth();
    return;
  }

  document.getElementById('landing').classList.remove('active');
  document.getElementById('app').classList.add('active');
  if (document.getElementById('bg-blobs')) document.getElementById('bg-blobs').style.display = 'none';
  window.scrollTo(0, 0);
  renderProfile();
  renderMedicines();
  renderReminders();
  renderFamily();
}

function closeApp() {
  document.getElementById('app').classList.remove('active');
  document.getElementById('landing').classList.add('active');
  if (document.getElementById('bg-blobs')) document.getElementById('bg-blobs').style.display = 'block';
  window.scrollTo(0, 0);
}

// ===== ПЕРЕКЛЮЧЕНИЕ ВКЛАДОК =====
function switchTab(name) {
  document.querySelectorAll('.side-link').forEach(l => l.classList.remove('active'));
  document.querySelector(`.side-link[data-tab="${name}"]`).classList.add('active');

  document.querySelectorAll('.tab-content').forEach(s => s.classList.remove('active'));
  const targetSection = document.getElementById('tab-' + name);
  if (targetSection) {
    targetSection.classList.add('active');
    window.scrollTo(0, 0);
  }
}

// ===== МОДАЛКИ =====
function openModal() {
  setVal('med-edit-id', '');
  document.getElementById('modal-title').innerText = 'Добавить лекарство';
  ['med-name', 'med-purpose', 'med-quantity', 'med-expiry', 'med-dosage'].forEach(id => setVal(id, ''));
  document.getElementById('modal').classList.add('active');
}
function closeModal() { document.getElementById('modal').classList.remove('active'); }
function showStub(title, text) {
  document.getElementById('stub-title').innerText = title;
  document.getElementById('stub-text').innerText = text;
  document.getElementById('stub').classList.add('active');
}
function closeStub() { document.getElementById('stub').classList.remove('active'); }

document.querySelectorAll('.modal').forEach(m => {
  m.addEventListener('click', e => { if (e.target === m) m.classList.remove('active'); });
});

// ===== АНИМАЦИЯ ПОЯВЛЕНИЯ =====
const observer = new IntersectionObserver(entries => {
  entries.forEach(e => { if (e.isIntersecting) e.target.classList.add('active'); });
}, { threshold: 0.1 });
document.querySelectorAll('.reveal').forEach(el => observer.observe(el));

// ===== НАПОМИНАНИЯ =====
function renderReminders() {
  const container = document.getElementById('reminders-list');
  const list = state.reminders;
  if (list.length === 0) {
    container.innerHTML = `<div class="empty-state">
      <div class="empty-icon">🔔</div>
      <h3>Пока нет напоминаний</h3>
      <p>Настрой график приёма — и мы будем напоминать в нужное время.</p>
      <button class="btn-primary" onclick="openReminderModal()">Настроить график</button>
    </div>`;
    return;
  }
  container.innerHTML = list.map(r => `<div class="reminder-item">
    <div class="reminder-icon">💊</div>
    <div class="reminder-info"><h4>${esc(r.medicine)}</h4><p>${esc(r.time)}${r.note ? ' · ' + esc(r.note) : ''}</p></div>
    <button class="btn-mini danger" onclick="deleteReminder(${r.id})">Удалить</button>
  </div>`).join('');
}

function openReminderModal() {
  const sel = document.getElementById('rem-medicine');
  sel.innerHTML = state.medicines.length
    ? state.medicines.map(m => `<option>${esc(m.name)}</option>`).join('')
    : '<option value="">Сначала добавьте лекарство</option>';
  setVal('rem-time', '');
  setVal('rem-note', '');
  document.getElementById('reminder-modal').classList.add('active');
}
function closeReminderModal() { document.getElementById('reminder-modal').classList.remove('active'); }

async function saveReminder() {
  const medicine = val('rem-medicine');
  const time = val('rem-time');
  const note = val('rem-note').trim();
  if (!medicine || !time) { toast('Выберите лекарство и время.', 'error'); return; }
  try {
    state.reminders.push(await api('/api/reminders', { method: 'POST', json: { medicine, time, note } }));
    closeReminderModal();
    renderReminders();
  } catch (e) { toast(e.message, 'error'); }
}

async function deleteReminder(id) {
  try {
    await api('/api/reminders/' + id, { method: 'DELETE' });
    state.reminders = state.reminders.filter(r => r.id != id);
    renderReminders();
  } catch (e) { toast(e.message, 'error'); }
}

// ===== СЕМЬЯ =====
function renderFamily() {
  const grid = document.getElementById('family-grid');
  grid.innerHTML = state.family.map(f => `<div class="family-card">
    <div class="avatar">${esc(f.avatar)}</div><h3>${esc(f.name)}</h3><p class="subtitle">${esc(f.role) || 'член семьи'}</p>
    <div class="med-actions"><button class="btn-mini danger" onclick="deleteFamilyMember(${f.id})">Удалить</button></div>
  </div>`).join('') + `<div class="family-card add" onclick="openFamilyModal()">
    <div class="avatar">+</div><h3>Добавить</h3>
  </div>`;
}
function openFamilyModal() {
  setVal('family-name', '');
  setVal('family-role', '');
  document.getElementById('family-modal').classList.add('active');
}
function closeFamilyModal() { document.getElementById('family-modal').classList.remove('active'); }

async function saveFamilyMember() {
  const name = val('family-name').trim();
  const role = val('family-role').trim();
  const avatar = val('family-avatar');
  if (!name) { toast('Введите имя.', 'error'); return; }
  try {
    state.family.push(await api('/api/family', { method: 'POST', json: { name, role, avatar } }));
    closeFamilyModal();
    renderFamily();
  } catch (e) { toast(e.message, 'error'); }
}

async function deleteFamilyMember(id) {
  try {
    await api('/api/family/' + id, { method: 'DELETE' });
    state.family = state.family.filter(f => f.id != id);
    renderFamily();
  } catch (e) { toast(e.message, 'error'); }
}

// ===== ИИ: РАСПОЗНАВАНИЕ ПО ФОТО =====
let aiPhotoFile = null;

function openPhotoModal() {
  aiPhotoFile = null;
  setVal('photo-result', '');
  document.getElementById('photo-preview').style.display = 'none';
  document.getElementById('photo-file').value = '';
  document.getElementById('photo-modal').classList.add('active');
}
function closePhotoModal() { document.getElementById('photo-modal').classList.remove('active'); }

function onPhotoSelected(input) {
  const file = input.files[0];
  if (!file) return;
  aiPhotoFile = file;
  const preview = document.getElementById('photo-preview');
  preview.src = URL.createObjectURL(file);
  preview.style.display = 'block';
  setVal('photo-result', '');
}

async function recognizePhoto() {
  if (!aiPhotoFile) { toast('Сначала выберите фото упаковки.', 'error'); return; }
  const btn = document.getElementById('photo-recognize-btn');
  btn.disabled = true;
  btn.innerText = 'Распознаю…';
  try {
    const form = new FormData();
    form.append('file', aiPhotoFile);
    const res = await fetch('/api/ai/recognize', { method: 'POST', body: form });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error(data?.detail || `Ошибка сервера (${res.status})`);
    if (data.recognized) {
      setVal('photo-result', '✓ ' + data.fields.name + (data.fields.dosage ? ' · ' + data.fields.dosage : ''));
      // Открываем форму добавления с уже заполненными полями
      setVal('med-edit-id', '');
      document.getElementById('modal-title').innerText = 'Добавить лекарство';
      ['med-quantity', 'med-expiry'].forEach(id => setVal(id, ''));
      setVal('med-name', data.fields.name);
      setVal('med-purpose', data.fields.purpose);
      setVal('med-dosage', data.fields.dosage);
      closePhotoModal();
      document.getElementById('modal').classList.add('active');
    } else {
      setVal('photo-result', data.message);
    }
  } catch (e) {
    setVal('photo-result', e.message);
  } finally {
    btn.disabled = false;
    btn.innerText = '🤖 Распознать';
  }
}

// ===== TELEGRAM: ПОДКЛЮЧЕНИЕ БОТА =====
let tgPollTimer = null;

async function openTelegramModal() {
  document.getElementById('telegram-modal').classList.add('active');
  await refreshTelegramModal();
  clearInterval(tgPollTimer);
  tgPollTimer = setInterval(async () => {
    const modal = document.getElementById('telegram-modal');
    if (!modal.classList.contains('active')) { clearInterval(tgPollTimer); return; }
    const box = document.getElementById('tg-code-box');
    if (box && box.style.display !== 'none') await refreshTelegramModal(false);
  }, 5000);
}
function closeTelegramModal() {
  document.getElementById('telegram-modal').classList.remove('active');
  clearInterval(tgPollTimer);
}

async function refreshTelegramModal(showSpin) {
  const body = document.getElementById('telegram-body');
  if (showSpin) body.innerHTML = '<p class="subtitle" style="text-align:center">Загружаю…</p>';
  try {
    const status = await api('/api/telegram/status');
    state.tgStatus = status;
    renderTelegramModal(status);
  } catch (e) {
    body.innerHTML = `<p class="auth-error">${esc(e.message)}</p>`;
  }
}

function renderTelegramModal(status) {
  const body = document.getElementById('telegram-body');
  if (!status.configured) {
    body.innerHTML = `
      <p>Бот пока не настроен на сервере — нужен токен от <strong>@BotFather</strong>.</p>
      <p class="subtitle">Когда появится токен: вставь его в файл <strong>.env</strong> в строку
      <code>TELEGRAM_BOT_TOKEN=...</code> и перезапусти сервер. После этого здесь появится кнопка привязки.</p>`;
    return;
  }
  if (status.linked) {
    body.innerHTML = `
      <p>✅ Аптечка привязана к боту <strong>@${esc(status.bot_username || '')}</strong>.</p>
      <p class="subtitle">Напоминания будут приходить в Telegram в назначенное время, а раз в день — сводка по срокам годности.</p>
      <div class="modal-footer" style="margin-top:15px">
        <button class="btn-ghost small" onclick="telegramTest()">Тестовое сообщение</button>
        <button class="btn-ghost small" onclick="telegramUnlink()">Отвязать</button>
      </div>`;
    return;
  }
  body.innerHTML = `
    <p>Привяжи аптечку к боту <strong>@${esc(status.bot_username || 'capsula_bot')}</strong> за два шага:</p>
    <div id="tg-code-box" style="display:none">
      <p class="subtitle">1. Открой бота в Telegram и отправь ему команду:</p>
      <p style="text-align:center"><code id="tg-code" style="font-size:1.3rem;letter-spacing:2px"></code></p>
      <p class="subtitle">2. Как только отправишь — здесь появится подтверждение (проверяю автоматически).</p>
    </div>
    <div id="tg-generate-box">
      <p class="subtitle">Сгенерируй код привязки — он действует 15 минут.</p>
    </div>
    <div class="modal-footer" style="margin-top:15px">
      <button class="btn-primary small" onclick="telegramGenerateCode()">Получить код</button>
    </div>`;
}

async function telegramGenerateCode() {
  try {
    const data = await api('/api/telegram/link-code', { method: 'POST' });
    document.getElementById('tg-generate-box').style.display = 'none';
    const box = document.getElementById('tg-code-box');
    box.style.display = 'block';
    document.getElementById('tg-code').textContent = '/start ' + data.code;
    toast('Код получен — отправь его боту в Telegram');
  } catch (e) { toast(e.message, 'error'); }
}

async function telegramTest() {
  try {
    await api('/api/telegram/test', { method: 'POST' });
    toast('Отправлено — проверь Telegram ✓');
  } catch (e) { toast(e.message, 'error'); }
}

async function telegramUnlink() {
  if (!confirm('Отвязать Telegram? Напоминания больше не будут приходить.')) return;
  try {
    await api('/api/telegram/unlink', { method: 'POST' });
    await refreshTelegramModal(true);
  } catch (e) { toast(e.message, 'error'); }
}
