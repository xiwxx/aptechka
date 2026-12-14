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
function setVal(id, v) { document.getElementById(id).value = v; }
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function formatDate(iso) {
  if (!iso) return '—';
  const [y, m, d] = iso.split('-');
  return `${d}.${m}.${y}`;
}

// ===== АВТОРИЗАЦИЯ =====
// Аккаунты и данные живут на сервере (FastAPI + SQLite).
// В браузере держим только токен (capsula_token) и профиль текущего пользователя.
let currentUser = null;

// Кэши списков: загружаются с сервера один раз, дальше поиск и фильтры работают мгновенно
let medsCache = [];
let remindersCache = [];
let familyCache = [];

function getSession() { return currentUser ? currentUser.email : null; }

async function loadAllData() {
  const [meds, reminders, family] = await Promise.all([apiMedicines(), apiReminders(), apiFamily()]);
  medsCache = meds;
  remindersCache = reminders;
  familyCache = family;
}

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
  const name = val('reg-name').trim();
  const email = val('reg-email').trim().toLowerCase();
  const pwd = val('reg-password');
  const pwd2 = val('reg-password2');
  const err = document.getElementById('reg-error');
  err.innerText = '';
  if (!name || !email || !pwd) { err.innerText = 'Заполните все поля.'; return; }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { err.innerText = 'Некорректный email.'; return; }
  if (pwd.length < 4) { err.innerText = 'Пароль должен быть минимум 4 символа.'; return; }
  if (pwd !== pwd2) { err.innerText = 'Пароли не совпадают.'; return; }
  try {
    const data = await apiRegister(name, email, pwd);
    setToken(data.access_token);
    currentUser = data.user;
  } catch (e) { err.innerText = e.message; return; }
  closeAuth();
  await enterApp();
}

async function login() {
  const email = val('login-email').trim().toLowerCase();
  const pwd = val('login-password');
  const err = document.getElementById('login-error');
  err.innerText = '';
  if (!email || !pwd) { err.innerText = 'Введите email и пароль.'; return; }
  try {
    const data = await apiLogin(email, pwd);
    setToken(data.access_token);
    currentUser = data.user;
  } catch (e) { err.innerText = e.message; return; }
  closeAuth();
  await enterApp();
}

function logout() {
  clearToken();
  currentUser = null;
  medsCache = [];
  remindersCache = [];
  familyCache = [];
  closeApp();
}

function renderProfile() {
  if (!currentUser) return;
  document.getElementById('profile-name').innerText = currentUser.name;
  document.getElementById('profile-email').innerText = currentUser.email;
}

function openProfileModal() {
  if (!currentUser) return;
  setVal('prof-name', currentUser.name);
  setVal('prof-email', currentUser.email);
  setVal('prof-password', '');
  document.getElementById('prof-error').innerText = '';
  document.getElementById('profile-modal').classList.add('active');
}
function closeProfileModal() { document.getElementById('profile-modal').classList.remove('active'); }

async function saveProfile() {
  const name = val('prof-name').trim();
  const newEmail = val('prof-email').trim().toLowerCase();
  const newPwd = val('prof-password');
  const err = document.getElementById('prof-error');
  err.innerText = '';

  if (!name || !newEmail) { err.innerText = 'Заполните имя и email.'; return; }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(newEmail)) { err.innerText = 'Некорректный email.'; return; }
  if (newPwd && newPwd.length < 4) { err.innerText = 'Пароль должен быть минимум 4 символа.'; return; }

  const payload = { name, email: newEmail };
  if (newPwd) payload.password = newPwd;
  try {
    currentUser = await apiUpdateProfile(payload); // сервер сам поменяет и email, и пароль
  } catch (e) { err.innerText = e.message; return; }
  closeProfileModal();
  renderProfile();
}

// ===== ЛЕКАРСТВА (данные приходят с сервера) =====
function getMedicines() { return medsCache; }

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
  let list = getMedicines().filter(m => {
    const matches = !q || (m.name || '').toLowerCase().includes(q) || (m.purpose || '').toLowerCase().includes(q);
    return matches && (currentFilter === 'all' || getStatus(m.expiry) === currentFilter);
  });

  if (list.length === 0) {
    grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;">
      <div class="empty-icon">💊</div>
      <h3>Ничего не найдено</h3>
      <p>${getMedicines().length === 0 ? 'Добавьте первое лекарство — и оно появится здесь.' : 'Попробуйте изменить поиск или фильтр.'}</p>
      ${getMedicines().length === 0 ? '<button class="btn-primary" onclick="openModal()">+ Добавить лекарство</button>' : ''}
    </div>`;
    return;
  }

  grid.innerHTML = list.map(m => {
    const st = getStatus(m.expiry);
    return `<div class="med-card ${st}">
      <div class="med-header"><h3>${esc(m.name)}</h3><span class="badge ${st}">${STATUS_LABELS[st]}</span></div>
      <p><strong>Назначение:</strong> ${esc(m.purpose) || '—'}</p>
      <p><strong>Количество:</strong> ${m.quantity ?? '—'} ${esc(m.unit)}</p>
      <p><strong>Годен до:</strong> ${formatDate(m.expiry)}</p>
      ${m.dosage ? `<p><strong>Дозировка:</strong> ${esc(m.dosage)}</p>` : ''}
      <div class="med-actions">
        <button class="btn-mini" onclick="editMedicine('${m.id}')">Изменить</button>
        <button class="btn-mini danger" onclick="deleteMedicine('${m.id}')">Удалить</button>
      </div>
    </div>`;
  }).join('');
}

async function saveMedicine() {
  const name = val('med-name').trim();
  const purpose = val('med-purpose').trim();
  const quantity = val('med-quantity').trim();
  const unit = val('med-unit');
  const expiry = val('med-expiry');
  const dosage = val('med-dosage').trim();

  if (!name || !quantity || !expiry) {
    alert('Заполните название, количество и срок годности.');
    return;
  }

  const editId = val('med-edit-id');
  const data = { name, purpose, quantity: Number(quantity), unit, expiry, dosage };

  try {
    if (editId) await apiUpdateMedicine(editId, data);
    else await apiAddMedicine(data);
    medsCache = await apiMedicines();
  } catch (e) { alert(e.message); return; }
  closeModal();
  renderMedicines();
}

function editMedicine(id) {
  const m = getMedicines().find(x => String(x.id) === String(id));
  if (!m) return;
  openModal(); // сначала открыть и очистить форму
  document.getElementById('modal-title').innerText = 'Изменить лекарство';
  setVal('med-edit-id', m.id);
  setVal('med-name', m.name);
  setVal('med-purpose', m.purpose || '');
  setVal('med-quantity', m.quantity ?? '');
  setVal('med-unit', m.unit || 'таб.');
  setVal('med-expiry', m.expiry || '');
  setVal('med-dosage', m.dosage || '');
}

async function deleteMedicine(id) {
  const m = getMedicines().find(x => String(x.id) === String(id));
  if (!m) return;
  if (!confirm(`Удалить «${m.name}»?`)) return;
  try {
    await apiDeleteMedicine(m.id);
    medsCache = await apiMedicines();
  } catch (e) { alert(e.message); return; }
  renderMedicines();
}

// ===== ПЕРЕХОД МЕЖДУ ЭКРАНАМИ =====
async function openApp() {
  if (!getToken()) { openAuth(); return; }
  try {
    currentUser = await apiMe(); // проверяем, что токен ещё живой
  } catch (e) {
    clearToken();
    currentUser = null;
    openAuth();
    return;
  }
  await enterApp();
}
async function enterApp() {
  document.getElementById('landing').classList.remove('active');
  document.getElementById('app').classList.add('active');
  if (document.getElementById('bg-blobs')) document.getElementById('bg-blobs').style.display = 'none';
  window.scrollTo(0, 0);
  try {
    await loadAllData();
  } catch (e) {
    alert(e.message); // сервер недоступен — покажем пустые списки
  }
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
async function switchTab(name) {
  document.querySelectorAll('.side-link').forEach(l => l.classList.remove('active'));
  document.querySelector(`.side-link[data-tab="${name}"]`).classList.add('active');

  document.querySelectorAll('.tab-content').forEach(s => s.classList.remove('active'));
  const targetSection = document.getElementById('tab-' + name);
  if (targetSection) {
    targetSection.classList.add('active');
    window.scrollTo(0, 0);
  }

  // свежие данные с сервера: в базе количество могли изменить из Telegram-бота
  if (name === 'medicines') {
    try {
      medsCache = await apiMedicines();
      renderMedicines();
    } catch { /* сервер недоступен — покажем кэш */ }
  }
}

// ===== МОДАЛКИ =====
function openModal() {
  document.getElementById('med-edit-id').value = '';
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
function getReminders() { return remindersCache; }

function renderReminders() {
  const container = document.getElementById('reminders-list');
  const list = getReminders();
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
    <div class="reminder-info"><h4>${esc(r.medicine_name)}</h4><p>${r.time}${r.note ? ' · ' + esc(r.note) : ''}</p></div>
    <button class="btn-mini danger" onclick="deleteReminder('${r.id}')">Удалить</button>
  </div>`).join('');
}
function openReminderModal() {
  const sel = document.getElementById('rem-medicine');
  const meds = getMedicines();
  sel.innerHTML = meds.length
    ? meds.map(m => `<option>${esc(m.name)}</option>`).join('')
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
  if (!medicine || !time) { alert('Выберите лекарство и время.'); return; }
  try {
    await apiAddReminder({ medicine_name: medicine, time, note });
    remindersCache = await apiReminders();
  } catch (e) { alert(e.message); return; }
  closeReminderModal();
  renderReminders();
}
async function deleteReminder(id) {
  try {
    await apiDeleteReminder(id);
    remindersCache = await apiReminders();
  } catch (e) { alert(e.message); return; }
  renderReminders();
}

// ===== СЕМЬЯ =====
function getFamily() { return familyCache; }

function renderFamily() {
  const grid = document.getElementById('family-grid');
  const list = getFamily();
  grid.innerHTML = list.map(f => `<div class="family-card">
    <div class="avatar">${esc(f.avatar)}</div><h3>${esc(f.name)}</h3><p class="subtitle">${esc(f.role) || 'член семьи'}</p>
    <div class="med-actions"><button class="btn-mini danger" onclick="deleteFamilyMember('${f.id}')">Удалить</button></div>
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
  if (!name) { alert('Введите имя.'); return; }
  try {
    await apiAddFamily({ name, role, avatar });
    familyCache = await apiFamily();
  } catch (e) { alert(e.message); return; }
  closeFamilyModal();
  renderFamily();
}
async function deleteFamilyMember(id) {
  try {
    await apiDeleteFamily(id);
    familyCache = await apiFamily();
  } catch (e) { alert(e.message); return; }
  renderFamily();
}

// ===== ТОСТЫ =====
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
    const res = await fetch(API_BASE + '/ai/recognize', {
      method: 'POST',
      body: form,
      headers: { 'ngrok-skip-browser-warning': 'true' },
    });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error((data && data.detail) || ('Ошибка сервера: ' + res.status));
    if (data.recognized) {
      toast('Распознано: ' + data.fields.name);
      // Открываем форму добавления с уже заполненными полями
      openModal();
      setVal('med-name', data.fields.name);
      setVal('med-purpose', data.fields.purpose);
      setVal('med-dosage', data.fields.dosage);
      closePhotoModal();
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

async function refreshTelegramModal(showSpin = true) {
  const body = document.getElementById('telegram-body');
  if (showSpin) body.innerHTML = '<p class="subtitle" style="text-align:center">Загружаю…</p>';
  try {
    const status = await api('/telegram/status');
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
    const data = await api('/telegram/link-code', { method: 'POST', body: {} });
    document.getElementById('tg-generate-box').style.display = 'none';
    const box = document.getElementById('tg-code-box');
    box.style.display = 'block';
    document.getElementById('tg-code').textContent = '/start ' + data.code;
    toast('Код получен — отправь его боту в Telegram');
  } catch (e) { toast(e.message, 'error'); }
}

async function telegramTest() {
  try {
    await api('/telegram/test', { method: 'POST', body: {} });
    toast('Отправлено — проверь Telegram ✓');
  } catch (e) { toast(e.message, 'error'); }
}

async function telegramUnlink() {
  if (!confirm('Отвязать Telegram? Напоминания больше не будут приходить.')) return;
  try {
    await api('/telegram/unlink', { method: 'POST', body: {} });
    await refreshTelegramModal(true);
  } catch (e) { toast(e.message, 'error'); }
}
