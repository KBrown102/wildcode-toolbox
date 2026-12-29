/* WildCode 工具箱 外壳 —— 页面骨架（窗口按钮、导航、弹窗、RPC）
 *
 * 各页实现挂在 window.PAGES 上，文件在 assets/pages/ 下，按需加载。
 * 前后端走本地 HTTP RPC（POST /rpc/<方法名>，参数为 JSON 数组）。
 */

const PAGE_NAMES = {
  memory: '内存清理', disk: '垃圾清理', process: '进程管理',
  uninstall: '应用卸载', startup: '启动项', widgets: '组件中心', settings: '设置',
};

const PAGES_READY = {};
let currentPage = 'widgets';

/* ------------------------------------------------------------------ 工具 */
function $(sel, root) { return (root || document).querySelector(sel); }
function $all(sel, root) { return Array.from((root || document).querySelectorAll(sel)); }

function esc(text) {
  return String(text == null ? '' : text)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function fmtBytes(num) {
  const value = Number(num) || 0;
  if (value <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let index = 0;
  let size = value;
  while (size >= 1024 && index < units.length - 1) { size /= 1024; index += 1; }
  return (index === 0 ? size.toFixed(0) : size.toFixed(size >= 100 ? 0 : 1)) + ' ' + units[index];
}

function fmtPercent(value) {
  const num = Number(value) || 0;
  return num.toFixed(1) + '%';
}

function toast(message, isError) {
  const node = $('#toast');
  node.textContent = message;
  node.classList.toggle('err', !!isError);
  node.classList.add('show');
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => node.classList.remove('show'), 2600);
}

async function rpc(name, ...args) {
  const response = await fetch('/rpc/' + name, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(args),
  });
  if (!response.ok) throw new Error('HTTP ' + response.status);
  const payload = await response.json();
  if (!payload.ok) throw new Error(payload.error || '调用失败');
  return payload.data;
}

/* 自绘确认框：不弹系统对话框，风格跟界面一致 */
function confirmBox(options) {
  return new Promise(resolve => {
    const mask = document.createElement('div');
    mask.className = 'modal-mask';
    mask.innerHTML = `
      <div class="modal">
        <h2>${esc(options.title || '确认')}</h2>
        <div class="body">${esc(options.body || '')}</div>
        <div class="foot">
          <button class="btn ghost" data-act="no">${esc(options.cancel || '取消')}</button>
          <button class="btn ${options.danger ? 'danger' : 'primary'}" data-act="yes">${esc(options.ok || '确定')}</button>
        </div>
      </div>`;
    const close = answer => { mask.remove(); resolve(answer); };
    mask.addEventListener('click', event => {
      const act = event.target.closest('[data-act]');
      if (act) close(act.dataset.act === 'yes');
      else if (event.target === mask) close(false);
    });
    document.body.appendChild(mask);
    mask.querySelector('[data-act="yes"]').focus();
  });
}

/* 轻量右键菜单：跟界面同一套明度，条目传 [标签, 回调] 数组 */
function showMenu(x, y, items) {
  document.querySelectorAll('.ctx-menu').forEach(node => node.remove());
  const menu = document.createElement('div');
  menu.className = 'ctx-menu';
  menu.style.cssText = `position:fixed;left:${x}px;top:${y}px;z-index:60;min-width:160px;
    padding:5px;border-radius:10px;background:rgba(20,24,27,.95);
    backdrop-filter:blur(18px);box-shadow:0 12px 30px rgba(0,0,0,.45)`;
  items.forEach(([label, action]) => {
    const node = document.createElement('div');
    node.textContent = label;
    node.style.cssText = 'padding:7px 10px;border-radius:7px;font-size:12.5px;color:#dfe6e8;cursor:pointer;white-space:nowrap';
    node.addEventListener('mouseenter', () => { node.style.background = 'rgba(255,255,255,.10)'; });
    node.addEventListener('mouseleave', () => { node.style.background = 'transparent'; });
    node.addEventListener('click', () => { menu.remove(); action(); });
    menu.appendChild(node);
  });
  document.body.appendChild(menu);
  // 贴边时往回挪，别跑出窗口
  const box = menu.getBoundingClientRect();
  if (box.right > innerWidth - 8) menu.style.left = Math.max(8, innerWidth - box.width - 8) + 'px';
  if (box.bottom > innerHeight - 8) menu.style.top = Math.max(8, innerHeight - box.height - 8) + 'px';
  const close = event => {
    if (!menu.contains(event.target)) { menu.remove(); document.removeEventListener('mousedown', close); }
  };
  const onKey = event => {
    if (event.key !== 'Escape') return;
    // 菜单吃掉这次 Esc，别再往上冒给「返回组件列表」那一层
    event.stopPropagation();
    menu.remove();
    document.removeEventListener('keydown', onKey);
    document.removeEventListener('mousedown', close);
  };
  document.addEventListener('keydown', onKey);
  setTimeout(() => document.addEventListener('mousedown', close), 0);
}

/* 五套主题取自壁纸的岩灰 / 暮海 / 松风 / 砂野 / 墨笺；清单以后端下发为准，这份仅兜底 */
const FALLBACK_THEMES = {
  rock: { label: '岩灰', base: '#121316', panel: '#17181c', accent: '#8a95a6' },
  sea: { label: '暮海', base: '#0d1219', panel: '#121821', accent: '#6f93cd' },
  pine: { label: '松风', base: '#0e1413', panel: '#131a18', accent: '#68a089' },
  sand: { label: '砂野', base: '#141110', panel: '#1a1614', accent: '#bd875e' },
  paper: { label: '墨笺', base: '#161513', panel: '#1b1a17', accent: '#a9997a' },
};
let themePacks = Object.assign({}, FALLBACK_THEMES);

function hexToRgb(hex) {
  const match = /^#?([0-9a-f]{6})$/i.exec(String(hex || '').trim());
  if (!match) return '';
  const value = parseInt(match[1], 16);
  return ((value >> 16) & 255) + ', ' + ((value >> 8) & 255) + ', ' + (value & 255);
}

function applyLook(themeId, accent) {
  const spec = themePacks[themeId] || themePacks.rock || FALLBACK_THEMES.rock;
  const root = document.documentElement;
  const color = accent || spec.accent;
  root.style.setProperty('--base', spec.base);
  root.style.setProperty('--panel', spec.panel || spec.base);
  root.style.setProperty('--accent', color);
  root.style.setProperty('--accent-deep', color);
  const rgb = hexToRgb(color) || hexToRgb(spec.accent);
  if (rgb) root.style.setProperty('--accent-rgb', rgb);
}

function setThemePacks(list) {
  if (Array.isArray(list) && list.length) {
    themePacks = Object.fromEntries(list.map(p => [p.id, p]));
  }
}

/* 托盘「小组件 → 打开配置…」走这里：切到组件中心并直接打开详情页 */
function openWidget(id) {
  switchPage('widgets');
  if (window.WTDetail) window.WTDetail.open(id);
}

/* 托盘「检查更新」发现新版时，打开设置页并滚到更新区 */
function openSettings(section) {
  switchPage('settings');
  let tries = 0;
  const tick = () => {
    tries += 1;
    const page = document.getElementById('page-settings');
    if (page && !page.hidden && PAGES_READY.settings) {
      const target = section === 'update'
        ? document.getElementById('set-update-panel')
        : page;
      if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      return;
    }
    if (tries < 40) setTimeout(tick, 50);
  };
  setTimeout(tick, 60);
}

/* 托盘改了自启 / 关窗收托盘后，让已打开的设置页重读配置 */
function reloadSettings() {
  const module = PAGES_READY.settings;
  if (module && module.onShow) module.onShow();
}

window.WT = { $, $all, esc, fmtBytes, fmtPercent, toast, rpc, confirm: confirmBox,
              menu: showMenu, THEMES: FALLBACK_THEMES, applyLook, applyBackground,
              setThemePacks, openWidget, openSettings, reloadSettings,
              video: { set: setVideoPrefs, state: () => Object.assign({}, videoPrefs),
                       on: onVideoChange },
              reloadWidgets: flag => loadWidgets(flag !== false) };
window.PAGES = PAGES_READY;

/* ------------------------------------------------------------------ 背景层 */
/* 图片走 #photo 的 CSS 背景，html 页面塞 iframe，视频交给 <video>；三者同一时刻只显示一个。 */
let videoPrefs = { muted: true, volume: 40, paused: false };
const videoWatchers = [];

function videoNode() { return $('#photo-video'); }

function onVideoChange(fn) {
  if (typeof fn === 'function') videoWatchers.push(fn);
}

function notifyVideo() {
  const node = videoNode();
  const shown = !!node && !node.hidden && !!node.getAttribute('src');
  const bar = $('#bgbar');
  if (bar) {
    bar.hidden = !shown;
    if (shown) {
      $('#bgbar-play').textContent = videoPrefs.paused ? '播放' : '暂停';
      $('#bgbar-mute').textContent = videoPrefs.muted ? '取消静音' : '静音';
      $('#bgbar-vol').value = videoPrefs.volume;
    }
  }
  videoWatchers.forEach(fn => { try { fn(Object.assign({}, videoPrefs), shown); } catch (_) {} });
}

/* 起播策略：先用静音起（Chromium 一定放行），起来之后再按用户上次的设置尝试出声；
   出声被策略挡回（会自己暂停），就退回静音继续播，不在墙上挂一块黑屏。 */
function applyVideoPrefs(prefs) {
  const node = videoNode();
  if (!node || !node.getAttribute('src')) return;
  node.volume = Math.max(0, Math.min(100, Number(prefs.volume) || 0)) / 100;
  if (prefs.paused) {
    try { node.pause(); } catch (_) {}
    return;
  }
  node.muted = true;
  const attempt = () => {
    let promise = null;
    try { promise = node.play(); } catch (_) { return; }
    if (!promise || !promise.then) return;
    promise.then(() => {
      if (!prefs.muted) {
        node.muted = false;
        if (node.paused) {          // 非静音被拦：退回静音再播
          node.muted = true;
          videoPrefs.muted = true;
          try { node.play(); } catch (_) {}
          notifyVideo();
        }
      }
    }).catch(() => {});
  };
  attempt();
}

let videoSaveTimer = null;

function setVideoPrefs(patch, persist) {
  Object.assign(videoPrefs, patch || {});
  applyVideoPrefs(videoPrefs);
  notifyVideo();
  if (persist === false) return;
  const mapping = { muted: 'bgMuted', volume: 'bgVolume', paused: 'bgPaused' };
  const keys = Object.keys(patch || {}).filter(key => mapping[key]);
  if (!keys.length) return;
  if (keys.length === 1 && keys[0] === 'volume') {   // 拖滑块别每一像素写一次盘
    clearTimeout(videoSaveTimer);
    videoSaveTimer = setTimeout(() => {
      rpc('settings_set', 'bgVolume', videoPrefs.volume).catch(() => {});
    }, 400);
    return;
  }
  keys.forEach(key => rpc('settings_set', mapping[key], patch[key]).catch(() => {}));
}

function bindBgBar() {
  $('#bgbar-play').addEventListener('click', () => {
    setVideoPrefs({ paused: !videoPrefs.paused });
  });
  $('#bgbar-mute').addEventListener('click', () => {
    setVideoPrefs({ muted: !videoPrefs.muted });
  });
  $('#bgbar-vol').addEventListener('input', event => {
    $('#bgbar').classList.add('on');
    setVideoPrefs({ volume: Number(event.target.value) });
  });
  $('#bgbar').addEventListener('mouseleave', () => $('#bgbar').classList.remove('on'));
}

function applyBackground(url, fit, media) {
  const photo = $('#photo');
  const frame = $('#photo-html');
  const video = videoNode();
  const ext = String(url || '').split('?')[0].toLowerCase();
  const isPage = ext.endsWith('.html');
  const isVideo = /\.(mp4|webm)$/.test(ext);
  if (media && typeof media === 'object') Object.assign(videoPrefs, media);

  if (isVideo) {
    frame.hidden = true;
    frame.removeAttribute('src');
    photo.style.background = 'transparent';
    photo.style.backgroundImage = '';
    video.classList.remove('fit-cover', 'fit-contain');
    video.classList.add(fit === 'contain' ? 'fit-contain' : 'fit-cover');
    if (video.getAttribute('src') !== url) {
      video.setAttribute('src', url);
      try { video.load(); } catch (_) {}
    }
    video.hidden = false;
    applyVideoPrefs(videoPrefs);
    notifyVideo();
    return;
  }

  if (video) {                        // 换回图片/页面时把视频停掉，别让它后台解码
    video.hidden = true;
    try { video.pause(); } catch (_) {}
    video.removeAttribute('src');
    try { video.load(); } catch (_) {}
  }

  if (isPage) {
    const src = ext + '?v=' + Date.now();
    if (frame.getAttribute('src') !== src) frame.setAttribute('src', src);
    frame.hidden = false;
    photo.style.backgroundImage = '';
    photo.style.background = 'transparent';
    notifyVideo();
    return;
  }
  frame.hidden = true;
  frame.removeAttribute('src');
  const mode = ['cover', 'contain', 'tile', 'center'].includes(fit) ? fit : 'cover';
  photo.classList.remove('fit-cover', 'fit-contain', 'fit-tile', 'fit-center');
  photo.classList.add('fit-' + mode);
  if (url) {
    photo.style.background = '';
    photo.style.backgroundImage = 'url("' + url + '")';
  } else {
    photo.style.backgroundImage = '';
    photo.style.background = 'transparent';
  }
  notifyVideo();
}

/* ------------------------------------------------------------------ 组件中心 */
let state = { cards: [], count: '—' };

function renderCards() {
  const box = $('#cards');
  box.innerHTML = state.cards.map(card => `
    <div class="card${card.enabled ? ' on' : ''}" data-id="${esc(card.id)}">
      <div class="card-top">
        <div class="tile">${esc(card.icon)}</div>
        <div class="card-title">
          <span class="card-name">${esc(card.name)}</span>
          ${card.category ? `<span class="card-cat">${esc(card.category)}</span>` : ''}
        </div>
        ${card.alwaysOn ? '' : `<div class="switch${card.enabled ? ' on' : ''}" role="switch"
             aria-checked="${card.enabled}" title="启用 / 停用"></div>`}
      </div>
      <div class="card-desc">${esc(card.summary)}</div>
      <div class="card-foot">
        <i class="led"></i>
        <span class="status-text">${esc(card.status)}</span>
        <span class="open">${card.alwaysOn ? '打开' : '打开配置'}</span>
      </div>
    </div>`).join('');
  $('#count').textContent = state.count;
}

function updateCard(card) {
  const node = document.querySelector(`.card[data-id="${card.id}"]`);
  if (!node) { renderCards(); return; }
  node.classList.toggle('on', card.enabled);
  const sw = $('.switch', node);
  if (sw) {
    sw.classList.toggle('on', card.enabled);
    sw.setAttribute('aria-checked', card.enabled);
  }
  $('.status-text', node).textContent = card.status;
}

async function loadWidgets(withSpinner) {
  if (withSpinner) {
    $('#cards').innerHTML = '<div class="notice" style="grid-column:1/-1">正在读取组件状态…</div>';
  }
  try {
    state = await rpc('bootstrap');
    applyTheme(state);
    renderCards();
  } catch (err) {
    $('#cards').innerHTML =
      `<div class="notice" style="grid-column:1/-1">读取失败：${esc(err.message || err)}</div>`;
  }
}

function applyTheme(data) {
  setThemePacks(data.themes);
  const activePack = data.themePack || data.theme || 'pine';
  applyLook(activePack, data.accent);
  const verText = $('#titlebar .brand-text .ver');
  if (verText) {
    const ver = data.fullVersion || data.version;
    if (ver) verText.textContent = 'v' + String(ver).replace(/^v/i, '');
  }
  const adminText = $('#admin-text');
  if (adminText) {
    adminText.textContent = data.isAdmin ? '管理员权限' : '普通权限';
    $('.badge .dot').classList.toggle('warn', !data.isAdmin);
  }
  const dim = Math.max(0, Math.min(100, Number(data.bgDim) || 0)) / 100;
  document.documentElement.style.setProperty('--dim', dim.toFixed(2));
  applyBackground(data.bgUrl, data.bgFit, {
    muted: data.bgMuted === undefined ? true : !!data.bgMuted,
    volume: data.bgVolume === undefined ? 40 : Number(data.bgVolume),
    paused: !!data.bgPaused,
  });
}

async function onSwitch(event, node) {
  event.stopPropagation();
  const cardNode = node.closest('.card');
  const id = cardNode.dataset.id;
  const next = !node.classList.contains('on');
  node.classList.toggle('on', next);
  cardNode.classList.toggle('on', next);
  try {
    const result = await rpc('toggle', id, next);
    if (!result || !result.ok) {
      node.classList.toggle('on', !next);
      cardNode.classList.toggle('on', !next);
      toast((result && result.message) || '保存失败', true);
      return;
    }
    state.cards = state.cards.map(card => card.id === id ? result.card : card);
    updateCard(result.card);
    $('#count').textContent = result.count;
    toast(result.message || '已保存');
  } catch (err) {
    node.classList.toggle('on', !next);
    cardNode.classList.toggle('on', !next);
    toast('保存失败：' + (err.message || err), true);
  }
}

PAGES_READY.widgets = {
  onShow() { loadWidgets(true); },
  refresh() { return loadWidgets(true); },
};

/* ------------------------------------------------------------------ 路由 */
function currentModule() { return PAGES_READY[currentPage]; }

async function refreshCurrent() {
  const module = currentModule();
  if (!module) return;
  if (module.refresh) await module.refresh();
}

function switchPage(key) {
  currentPage = key;
  $all('.nav-item').forEach(item => item.classList.toggle('on', item.dataset.page === key));
  $all('.page').forEach(page => { page.hidden = page.id !== 'page-' + key; });
  if (!document.getElementById('page-' + key)) {
    $('#page-other').hidden = false;
    $('#other-title').textContent = PAGE_NAMES[key] || '这一页';
  }
  $('#status-text').textContent = '当前功能：' + (PAGE_NAMES[key] || key);
  const module = PAGES_READY[key];
  if (module && module.onShow) module.onShow();
}

/* ------------------------------------------------------------------ 启动 */
function bindChrome() {
  const titlebar = $('#titlebar');

  /* 拖动由外壳的 TitleDrag 线程看物理鼠标完成，这里只处理双击最大化 */
  titlebar.addEventListener('dblclick', event => {
    if (event.target.closest('.wctl, .pill')) return;
    rpc('toggle_max');
  });

  $('#btn-min').addEventListener('click', () => rpc('minimize'));
  $('#btn-max').addEventListener('click', () => rpc('toggle_max'));
  $('#btn-close').addEventListener('click', () => {
    rpc('close').then(mode => { if (mode === 'tray') toast('已收进托盘，从托盘图标恢复'); }).catch(() => {});
  });
  $('#btn-refresh').addEventListener('click', () => {
    refreshCurrent().then(() => toast('已刷新')).catch(err => toast('刷新失败：' + err.message, true));
  });

  $all('.nav-item').forEach(item => {
    item.addEventListener('click', () => switchPage(item.dataset.page));
  });

  $('#cards').addEventListener('click', event => {
    const sw = event.target.closest('.switch');
    if (sw) { onSwitch(event, sw); return; }
    const card = event.target.closest('.card');
    if (card && card.dataset.id && window.WTDetail) window.WTDetail.open(card.dataset.id);
  });

  window.addEventListener('keydown', event => {
    if (event.key === 'F5') {
      event.preventDefault();
      refreshCurrent().then(() => toast('已刷新')).catch(() => {});
      return;
    }
    if (event.altKey && /^[1-7]$/.test(event.key)) {
      const items = $all('.nav-item');
      const item = items[Number(event.key) - 1];
      if (item) switchPage(item.dataset.page);
    }
  });

  bindBgBar();
}

/* 页面模块按需加载：进哪页才拉哪页的脚本，首屏只加载组件中心 */
function ensureModule(key) {
  if (PAGES_READY[key] || key === 'widgets') return Promise.resolve();
  return new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = 'assets/pages/' + key + '.js';
    script.onload = () => resolve();
    script.onerror = () => reject(new Error('页面脚本没加载上：' + key));
    document.head.appendChild(script);
  });
}

const originalSwitch = switchPage;
switchPage = function (key) {
  ensureModule(key).then(() => originalSwitch(key)).catch(() => originalSwitch(key));
};

bindChrome();
/* 先取一次外观，避免非组件页在照片挂上之前就画完了 */
rpc('bootstrap').then(data => {
  state = data;
  applyTheme(data);
  if (currentPage === 'widgets' && !$('#cards').children.length) renderCards();
}).catch(() => {});
/* 支持 ?page=memory 直接落到指定页（截图与单页调试用） */
const startPage = new URLSearchParams(location.search).get('page');
switchPage(PAGE_NAMES[startPage] ? startPage : 'widgets');
