'use strict';

const appEl = document.getElementById('app');
const toastEl = document.getElementById('toast');

const store = {
  get(key, fallback) {
    try { return localStorage.getItem(key) || fallback; } catch (e) { return fallback; }
  },
  set(key, value) {
    try { localStorage.setItem(key, value); } catch (e) { /* 忽略隐私模式 */ }
  },
};

const state = {
  auth: { required: false, authed: false, mode: 'none' },
  folders: [],
  allowRoot: false,
  defaultDest: '',
  uploadTargets: [],
  pendingHash: null,
  renderSeq: 0,
  searchSeq: 0,
  searchAbort: null,
  searchTimer: null,
  sort: store.get('fstation_sort', 'name'),
  layout: store.get('fstation_layout', 'list'),
  lastList: null,
  currentEntries: [],
  textWrap: store.get('fstation_wrap', '1') === '1',
  viewer: {
    kind: '', items: [], index: -1, folderId: '', filePath: '', fileName: '', fromPath: '', backHash: '#/', text: '',
    chapters: null, chapterIndex: -1, loadedIndex: -1, focusIndex: -1, chapterLoading: false, bookTitle: '',
  },
};
if (!['name', 'time', 'size', 'kind'].includes(state.sort)) state.sort = 'name';
if (!['list', 'grid'].includes(state.layout)) state.layout = 'list';

function isLanHost(hostname) {
  const host = String(hostname || '').replace(/^\[|\]$/g, '').toLowerCase();
  if (!host) return false;
  if (host === 'localhost' || host === '::1' || host.endsWith('.local') || host.endsWith('.lan') || host.endsWith('.home.arpa')) return true;
  if (/^127\./.test(host) || /^10\./.test(host) || /^192\.168\./.test(host) || /^169\.254\./.test(host)) return true;
  if (/^172\.(1[6-9]|2\d|3[01])\./.test(host)) return true;
  if (/^(fc|fd|fe8|fe9|fea|feb)[0-9a-f]{0,2}:/.test(host)) return true;
  return false;
}

const ACCESS_MODE = isLanHost(location.hostname) ? 'lan' : 'public';
const ACCESS_LABEL = ACCESS_MODE === 'lan' ? '局域网' : '公网';
const ACCESS_TITLE = ACCESS_MODE === 'lan'
  ? `局域网直连（${location.host}）`
  : (location.protocol === 'https:' ? `公网访问（${location.host} · HTTPS 加密）` : `公网访问（${location.host}）`);

const IMAGE_EXTS = new Set(['jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'svg', 'avif', 'heic', 'heif', 'jfif', 'ico']);
const VIDEO_EXTS = new Set(['mp4', 'm4v', 'webm', 'mov', 'ogv', 'mkv', 'avi', 'flv', 'wmv', 'ts']);
const AUDIO_EXTS = new Set(['mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'oga', 'opus', 'wma']);
const PDF_EXTS = new Set(['pdf']);
const TEXT_EXTS = new Set(['txt', 'md', 'markdown', 'json', 'js', 'mjs', 'cjs', 'ts', 'tsx', 'jsx', 'html', 'htm', 'css', 'scss', 'less', 'py', 'java', 'c', 'h', 'cpp', 'hpp', 'cc', 'cs', 'go', 'rs', 'rb', 'php', 'sh', 'bash', 'zsh', 'bat', 'cmd', 'ps1', 'sql', 'yml', 'yaml', 'xml', 'csv', 'log', 'ini', 'conf', 'toml', 'env', 'srt', 'ass', 'lrc', 'vue', 'svelte', 'tex', 'properties', 'gradle', 'kt', 'kts', 'swift', 'dart', 'lua', 'r', 'pl', 'proto', 'graphql', 'gql']);
const TEXT_NAMES = new Set(['makefile', 'dockerfile', 'license', 'readme', 'changelog', 'notice', 'authors']);
const ARCHIVE_EXTS = new Set(['zip', 'rar', '7z', 'tar', 'gz', 'bz2', 'xz', 'iso']);
const DOC_EXTS = new Set(['doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'wps', 'et', 'dps', 'rtf', 'odt', 'ods', 'odp', 'epub']);

/* ---------- 基础工具 ---------- */

function $(sel, root = document) { return root.querySelector(sel); }
function $$(sel, root = document) { return Array.from(root.querySelectorAll(sel)); }

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

function icon(name, extra = '') {
  return `<svg class="ic ${extra}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
}

function wrapIcon(name, extra = '') { return icon(name, extra); }

function baseName(path) {
  const parts = String(path || '').split('/').filter(Boolean);
  return parts[parts.length - 1] || '';
}
function parentDir(path) {
  const parts = String(path || '').split('/').filter(Boolean);
  parts.pop();
  return parts.join('/');
}
function fileExtClient(name) {
  const idx = name.lastIndexOf('.');
  return idx > 0 ? name.slice(idx + 1).toLowerCase() : '';
}
function kindForName(name) {
  const ext = fileExtClient(name);
  const low = name.toLowerCase();
  if (IMAGE_EXTS.has(ext)) return 'image';
  if (VIDEO_EXTS.has(ext)) return 'video';
  if (AUDIO_EXTS.has(ext)) return 'audio';
  if (PDF_EXTS.has(ext)) return 'pdf';
  if (ARCHIVE_EXTS.has(ext)) return 'archive';
  if (DOC_EXTS.has(ext)) return 'doc';
  if (TEXT_EXTS.has(ext) || TEXT_NAMES.has(low)) return 'text';
  return 'other';
}
function kindIcon(kind) {
  return ({ folder: 'folder', image: 'image', video: 'video', audio: 'music', pdf: 'pdf', text: 'text', archive: 'archive', doc: 'doc', other: 'file' }[kind]) || 'file';
}
function typeLabel(itemOrName) {
  const ext = typeof itemOrName === 'string' ? fileExtClient(itemOrName) : (itemOrName.ext || fileExtClient(itemOrName.name || ''));
  if (ext && ext.length <= 6) return ext.toUpperCase();
  return '文件';
}

function formatSize(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = n / 1024;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) { value /= 1024; i += 1; }
  const text = value >= 100 ? value.toFixed(0) : value >= 10 ? value.toFixed(1) : value.toFixed(2);
  return `${text.replace(/\.0+$/, '').replace(/(\.\d)0$/, '$1')} ${units[i]}`;
}

function formatTime(ts) {
  const n = Number(ts);
  if (!n) return '';
  const d = new Date(n * 1000);
  if (Number.isNaN(d.getTime())) return '';
  const now = new Date();
  const pad = (v) => String(v).padStart(2, '0');
  const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  const dayStart = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = dayStart(now) - dayStart(d);
  if (diff === 0) return `今天 ${hm}`;
  if (diff === 86400000) return `昨天 ${hm}`;
  if (d.getFullYear() === now.getFullYear()) return `${d.getMonth() + 1}月${d.getDate()}日 ${hm}`;
  return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日`;
}

function highlight(text, needle) {
  if (!needle) return esc(text);
  const lower = text.toLocaleLowerCase();
  const n = needle.toLocaleLowerCase();
  let out = '';
  let pos = 0;
  while (pos < text.length) {
    const idx = lower.indexOf(n, pos);
    if (idx < 0) { out += esc(text.slice(pos)); break; }
    out += esc(text.slice(pos, idx)) + `<mark>${esc(text.slice(idx, idx + n.length))}</mark>`;
    pos = idx + n.length;
  }
  return out;
}

/* ---------- URL 与路由 ---------- */

function browseHash(folderId, path = '') {
  const p = new URLSearchParams();
  if (path) p.set('p', path);
  const qs = p.toString();
  return `#/f/${encodeURIComponent(folderId)}${qs ? '?' + qs : ''}`;
}
function viewHash(folderId, path, from = '') {
  const p = new URLSearchParams();
  p.set('p', path);
  if (from) p.set('from', from);
  return `#/view/${encodeURIComponent(folderId)}?${p.toString()}`;
}
function searchHash({ q = '', folder = '', path = '' } = {}) {
  const p = new URLSearchParams();
  if (q) p.set('q', q);
  if (folder) {
    p.set('folder', folder);
    if (path) p.set('path', path);
  }
  const qs = p.toString();
  return `#/search${qs ? '?' + qs : ''}`;
}
function fileUrl(folderId, path, download = false) {
  const p = new URLSearchParams({ folder: folderId, path });
  if (download) p.set('download', '1');
  return `/api/file?${p.toString()}`;
}
function thumbUrl(folderId, path, size = 'grid') {
  return `/api/thumb?${new URLSearchParams({ folder: folderId, path, size }).toString()}`;
}
function zipUrl(folderId, path = '') {
  const p = new URLSearchParams({ folder: folderId });
  if (path) p.set('path', path);
  return `/api/zip?${p.toString()}`;
}
function bookUrl(folderId, path = '') {
  const p = new URLSearchParams({ folder: folderId });
  if (path) p.set('path', path);
  return `/api/ebook?${p.toString()}`;
}

function parseRoute() {
  const raw = location.hash.replace(/^#\/?/, '');
  const qi = raw.indexOf('?');
  const routePart = qi >= 0 ? raw.slice(0, qi) : raw;
  const query = new URLSearchParams(qi >= 0 ? raw.slice(qi + 1) : '');
  const segs = routePart.split('/').filter(Boolean).map((s) => {
    try { return decodeURIComponent(s); } catch (e) { return s; }
  });
  return { name: segs[0] || 'home', segs, query };
}

/* ---------- API 与状态 ---------- */

function applyAuth(data) {
  state.auth.required = !!data.auth_required;
  state.auth.authed = !!data.authed;
  state.auth.mode = data.auth_mode || 'none';
  if (Array.isArray(data.folders)) state.folders = data.folders;
  if ('allow_root' in data) state.allowRoot = !!data.allow_root;
  if ('default_dest' in data) state.defaultDest = data.default_dest || '';
  if (Array.isArray(data.upload_targets)) state.uploadTargets = data.upload_targets;
}

function folderNameById(folderId) {
  if (folderId === '@root') return '电脑磁盘';
  const folder = state.folders.find((f) => f.id === folderId);
  return (folder && folder.name) || '文件夹';
}

async function api(url, opts = {}) {
  const res = await fetch(url, { credentials: 'same-origin', ...opts });
  let data = null;
  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) data = await res.json().catch(() => null);
  if (res.status === 401 && data && data.error === 'auth_required') {
    state.auth.authed = false;
    const h = location.hash;
    state.pendingHash = h && !h.startsWith('#/login') ? h : (state.pendingHash || '#/');
    renderLogin();
    const err = new Error(data.message || '需要输入访问码');
    err.code = 'auth_required';
    throw err;
  }
  if (!res.ok) {
    const err = new Error((data && data.message) || `请求失败（${res.status}）`);
    err.status = res.status;
    err.code = data && data.error;
    err.data = data;
    throw err;
  }
  return data;
}

function toast(message) {
  if (!toastEl) return;
  toastEl.textContent = message;
  toastEl.classList.add('show');
  clearTimeout(state._toastTimer);
  state._toastTimer = setTimeout(() => toastEl.classList.remove('show'), 2200);
}

async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (e) { /* 走下面的退路 */ }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    ta.style.top = '0';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    ta.setSelectionRange(0, text.length);
    const ok = document.execCommand('copy');
    ta.remove();
    return ok;
  } catch (e) {
    return false;
  }
}

/* ---------- 首页 ---------- */

function skeletonCards(n = 3) {
  return Array.from({ length: n }, () => '<div class="skeleton skel-card"></div>').join('');
}
function skeletonRows(n = 6) {
  return `<div class="file-list">${Array.from({ length: n }, () => '<div class="skeleton skel-row"></div>').join('')}</div>`;
}

function folderCardsHtml(folders, loading = false) {
  if (loading && !folders.length) return skeletonCards(3);
  if (!folders.length) {
    if (state.allowRoot) {
      return `<div class="share-empty">
        <p>还没有添加共享文件夹。常看的目录可以加到这里做快捷入口，也可以直接点上面的「电脑磁盘」浏览。</p>
        <button class="ghost-btn" id="empty-refresh" type="button">${icon('refresh', 'ic-sm')}<span>刷新看看</span></button>
      </div>`;
    }
    return `<div class="empty">
      <div class="empty-icon">${icon('folder-open')}</div>
      <h3>还没有共享文件夹</h3>
      <p>在电脑端「文件站」里添加文件夹，或者打开整机浏览后回到这里刷新。</p>
      <div class="empty-actions"><button class="ghost-btn" id="empty-refresh" type="button">${icon('refresh', 'ic-sm')}<span>刷新看看</span></button></div>
    </div>`;
  }
  return folders.map((f, i) => {
    const tone = i % 4;
    const num = String(i + 1).padStart(2, '0');
    if (!f.exists) {
      return `<div class="folder-card missing tone-${tone}">
        <span class="folder-index">${num}</span>
        <span class="folder-icon">${icon('folder')}</span>
        <span class="folder-info"><span class="folder-name">${esc(f.name)}</span><span class="folder-meta">暂时找不到这个文件夹</span></span>
        <span class="folder-go"></span>
      </div>`;
    }
    const meta = `${f.count != null ? `${f.count} 项` : '文件夹'}${f.mtime ? ` · ${formatTime(f.mtime)} 更新` : ''}`;
    const badge = f.writable ? '<span class="folder-badge">可上传</span>' : '';
    return `<a class="folder-card tone-${tone}" href="${browseHash(f.id)}">
      <span class="folder-index">${num}</span>
      <span class="folder-icon">${icon('folder')}</span>
      <span class="folder-info"><span class="folder-name">${esc(f.name)}</span><span class="folder-sub"><span class="folder-meta">${esc(meta)}</span>${badge}</span></span>
      <span class="folder-go">${icon('chevron-right')}</span>
    </a>`;
  }).join('');
}

function driveCardHtml() {
  if (!state.allowRoot) return '';
  return `<a class="drive-card" href="${browseHash('@root')}">
    <span class="drive-icon">${icon('drive')}</span>
    <span class="drive-info"><span class="drive-name">电脑磁盘</span><span class="drive-meta">整台电脑的文件都能看，可以新建文件夹</span></span>
    <span class="drive-go">${icon('chevron-right')}</span>
  </a>`;
}

function homeShellHtml(loading) {
  return `<header class="topbar">
    <div class="brand">
      <span class="brand-mark">${icon('folder')}</span>
      <div class="brand-lockup"><div class="brand-name">文件站</div><div class="brand-sub">${ACCESS_MODE === 'lan' ? '局域网直连 · 手机与电脑互传' : '公网访问 · HTTPS 加密'}</div></div>
    </div>
    <div class="top-actions">
      <span class="conn ${ACCESS_MODE}" title="${esc(ACCESS_TITLE)}"><span class="conn-dot"></span>${ACCESS_LABEL}</span>
      <button class="icon-btn" id="home-refresh" type="button" aria-label="刷新" title="刷新">${icon('refresh')}</button>
      ${state.auth.required ? `<button class="icon-btn" id="home-logout" type="button" aria-label="退出访问" title="退出访问">${icon('unlock')}</button>` : ''}
    </div>
  </header>
  <main class="page">
    <section class="intro">
      <p class="eyebrow">${ACCESS_MODE === 'lan' ? '局域网互传' : '公网互传'}</p>
      <h1>手机与电脑互传</h1>
      <p class="intro-note">把手机里的照片、视频和文件传到电脑，也能在手机上浏览和下载电脑里的文件。</p>
    </section>
    <button class="transfer-cta" id="upload-open" type="button">
      <span class="transfer-icon">${icon('upload')}</span>
      <span class="transfer-text"><strong>上传到电脑</strong><small>照片、视频或文件，直接传到电脑文件夹</small></span>
      <span class="transfer-go">${icon('chevron-right')}</span>
    </button>
    <a class="search-entry" href="#/search">${icon('search')}<span>搜索文件或文件夹</span></a>
    <section class="home-section" id="drive-section"${state.allowRoot ? '' : ' hidden'}>
      <div class="section-head"><h2 class="section-title">电脑磁盘</h2><span class="section-count">整机浏览</span></div>
      <div id="drive-slot">${driveCardHtml()}</div>
    </section>
    <section class="home-section">
      <div class="section-head"><h2 class="section-title">共享文件夹</h2><span class="section-count" id="folder-count">${state.folders.length ? `共 ${state.folders.length} 个` : ''}</span></div>
      <div class="folder-grid" id="folder-cards">${folderCardsHtml(state.folders, loading)}</div>
    </section>
    <div class="tips-card">${icon('info')}<div>${ACCESS_MODE === 'lan'
      ? '手机和电脑连在同一个 Wi-Fi 下最省心。共享文件夹和可上传权限在电脑端的「文件站」里设置，手机这边刷新就会同步。'
      : '当前通过公网访问，在外面也能用，注意保管访问码。共享文件夹和可上传权限在电脑端的「文件站」里设置。'}</div></div>
  </main>`;
}

function patchHome() {
  const section = $('#drive-section');
  const slot = $('#drive-slot');
  const cards = $('#folder-cards');
  const count = $('#folder-count');
  if (section) section.hidden = !state.allowRoot;
  if (slot) slot.innerHTML = driveCardHtml();
  if (cards) cards.innerHTML = folderCardsHtml(state.folders, false);
  if (count) count.textContent = state.folders.length ? `共 ${state.folders.length} 个` : '';
}

async function refreshHome(showToast = true) {
  const btn = $('#home-refresh');
  if (btn) btn.disabled = true;
  try {
    const data = await api('/api/state');
    applyAuth(data);
    patchHome();
    if (showToast) toast('已刷新');
  } catch (e) {
    if (e.code !== 'auth_required' && showToast) toast(e.message || '刷新失败');
  } finally {
    if (btn) btn.disabled = false;
  }
}

function bindHome() {
  const refreshBtn = $('#home-refresh');
  if (refreshBtn) refreshBtn.addEventListener('click', () => refreshHome(true));
  const logoutBtn = $('#home-logout');
  if (logoutBtn) logoutBtn.addEventListener('click', doLogout);
  const uploadBtn = $('#upload-open');
  if (uploadBtn) uploadBtn.addEventListener('click', () => openUploadSheet());
  const cards = $('#folder-cards');
  if (cards) cards.addEventListener('click', (e) => {
    const target = e.target instanceof Element ? e.target.closest('#empty-refresh') : null;
    if (target) refreshHome(true);
  });
}

async function renderHome() {
  const seq = ++state.renderSeq;
  clearTimeout(state.searchTimer);
  if (state.searchAbort) { state.searchAbort.abort(); state.searchAbort = null; }
  document.body.classList.remove('viewer-open');
  const hadFolders = state.folders.length > 0;
  appEl.innerHTML = homeShellHtml(!hadFolders);
  bindHome();
  if (!hadFolders) {
    try {
      const data = await api('/api/state');
      if (seq !== state.renderSeq) return;
      applyAuth(data);
      patchHome();
    } catch (e) {
      if (seq !== state.renderSeq || e.code === 'auth_required') return;
      const cards = $('#folder-cards');
      if (cards) cards.innerHTML = `<div class="error-card"><h3>没能读取文件夹</h3><p>${esc(e.message || '请稍后重试')}</p><button class="ghost-btn" id="home-retry" type="button">重试</button></div>`;
      const retry = $('#home-retry');
      if (retry) retry.addEventListener('click', () => renderHome());
    }
  } else {
    api('/api/state').then((data) => {
      if (seq !== state.renderSeq) return;
      applyAuth(data);
      patchHome();
    }).catch(() => {});
  }
}

/* ---------- 目录浏览 ---------- */

function crumbsHtml(folderId, crumbs) {
  return crumbs.map((c, i) => {
    const last = i === crumbs.length - 1;
    const sep = i > 0 ? `<span class="crumb-sep">${icon('chevron-right')}</span>` : '';
    const node = last
      ? `<span class="crumb current" aria-current="page">${esc(c.name)}</span>`
      : `<a class="crumb" href="${browseHash(folderId, c.path)}">${esc(c.name)}</a>`;
    return sep + node;
  }).join('');
}

function toolbarHtml(count, loading = false) {
  if (loading) return '<div class="toolbar"><span class="skeleton skel-line" style="width:52px"></span><span class="skeleton skel-line" style="width:112px"></span></div>';
  const options = [['name', '按名称'], ['time', '按时间'], ['size', '按大小'], ['kind', '按类型']];
  return `<div class="toolbar">
    <span class="result-count" id="result-count">${count} 项</span>
    <div class="toolbar-right">
      <label class="select-wrap" aria-label="排序方式">
        <select class="sort-select" id="sort-select">${options.map(([value, label]) => `<option value="${value}"${state.sort === value ? ' selected' : ''}>${label}</option>`).join('')}</select>
        ${icon('chevron-down')}
      </label>
      <button class="layout-btn" id="layout-toggle" type="button" aria-label="${state.layout === 'list' ? '切换为网格视图' : '切换为列表视图'}" title="切换视图">${icon(state.layout === 'list' ? 'grid' : 'list')}</button>
    </div>
  </div>`;
}

function bookBannerHtml(folderId, relPath, book) {
  if (!book || !book.count || book.count < 2 || !book.first_path) return '';
  return `<section class="book-banner" aria-label="电子书">
    <span class="book-mark">${icon('text')}</span>
    <div class="book-copy">
      <strong>${esc(book.title || '这个文件夹')} · ${book.count} 章</strong>
      <span>按章节顺序读会自动接下一章，也可以直接转成 EPUB 电子书。</span>
    </div>
    <div class="book-actions">
      <a class="ghost-btn book-btn-ghost" href="${viewHash(folderId, book.first_path, relPath)}">开始阅读</a>
      <a class="primary-btn book-btn-main" href="${esc(bookUrl(folderId, relPath))}" download>转成电子书</a>
    </div>
  </section>`;
}

function browseShellHtml({ folderId, folderName, relPath, data, loading }) {
  const parts = String(relPath || '').split('/').filter(Boolean);
  const parent = parts.slice(0, -1).join('/');
  const backHref = relPath ? browseHash(folderId, parent) : '#/';
  const searchHref = searchHash({ folder: folderId, path: relPath || '' });
  const crumbs = data ? data.breadcrumbs : [{ name: folderName, path: '' }, ...parts.map((part, i) => ({ name: part, path: parts.slice(0, i + 1).join('/') }))];
  let extraActions = '';
  if (data) {
    if (data.upload_hint) {
      extraActions += `<button class="icon-btn upload-label-btn" id="browse-upload" type="button" aria-label="上传到此文件夹" title="上传到此文件夹">${icon('upload')}<span>上传</span></button>`;
    }
    if (data.can_mkdir) {
      extraActions += `<button class="icon-btn" id="browse-mkdir" type="button" aria-label="新建文件夹" title="新建文件夹">${icon('folder-plus')}</button>`;
    }
    if (data.can_zip !== false && !isTouchShell()) {
      extraActions += `<button class="icon-btn" id="browse-zip" type="button" aria-label="打包下载当前文件夹" title="打包下载当前文件夹">${icon('archive')}</button>`;
    }
  }
  return `<header class="subbar">
    <a class="icon-btn" href="${backHref}" aria-label="返回上一级" title="返回上一级">${icon('arrow-left')}</a>
    <div class="subbar-title"><span class="subbar-dot"></span><span class="subbar-name">${esc(folderName)}</span></div>
    <a class="icon-btn" href="${searchHref}" aria-label="在当前文件夹搜索" title="搜索">${icon('search')}</a>
    ${extraActions}
    <button class="icon-btn" id="browse-refresh" type="button" aria-label="刷新" title="刷新">${icon('refresh')}</button>
  </header>
  <nav class="crumbs" id="crumbs" aria-label="路径">${crumbsHtml(folderId, crumbs)}</nav>
  ${data ? bookBannerHtml(folderId, data.path, data.book) : ''}
  ${toolbarHtml(data ? data.entries.length : 0, loading)}
  <div class="file-area" id="file-area">${loading ? skeletonRows(6) : ''}</div>`;
}

function bindBrowseStatic(folderId, relPath) {
  const btn = $('#browse-refresh');
  if (btn) btn.addEventListener('click', () => renderBrowse(folderId, relPath));
}

function isTouchShell() {
  return window.matchMedia('(pointer: coarse)').matches || (window.innerWidth <= 760 && navigator.maxTouchPoints > 0);
}

function triggerBrowserDownload(url) {
  const a = document.createElement('a');
  a.href = url;
  a.download = '';
  a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function ensureZipDialog() {
  if (zipDialog.el) return zipDialog.el;
  const wrap = document.createElement('div');
  wrap.className = 'modal-backdrop';
  wrap.id = 'zip-backdrop';
  wrap.hidden = true;
  wrap.innerHTML = `<section class="modal-card" role="dialog" aria-modal="true" aria-labelledby="zip-title">
    <h3 id="zip-title">打包下载</h3>
    <p class="modal-desc" id="zip-desc"></p>
    <div class="modal-actions">
      <button class="ghost-btn" id="zip-cancel" type="button">取消</button>
      <button class="primary-btn" id="zip-copy" type="button">${icon('copy', 'ic-sm')}<span>复制下载链接</span></button>
    </div>
  </section>`;
  document.body.appendChild(wrap);
  zipDialog.el = wrap;
  $('#zip-cancel').addEventListener('click', closeZipDialog);
  wrap.addEventListener('click', (e) => { if (e.target === wrap) closeZipDialog(); });
  $('#zip-copy').addEventListener('click', async () => {
    if (!zipDialog.url) return;
    const ok = await copyText(zipDialog.url);
    closeZipDialog();
    toast(ok ? '下载链接已复制，粘贴到浏览器即可下载' : '复制失败，请稍后再试');
  });
  return wrap;
}

function openZipDialog(folderId, relPath, data) {
  const el = ensureZipDialog();
  const label = data && data.path ? baseName(data.path) : folderNameById(folderId);
  zipDialog.url = new URL(zipUrl(folderId, relPath || ''), location.href).href;
  zipDialog.title = label;
  const titleEl = $('#zip-title');
  const descEl = $('#zip-desc');
  if (titleEl) titleEl.textContent = `打包下载「${label}」`;
  if (descEl) descEl.textContent = '手机上直接打开压缩包会进入系统预览页，常常没有返回按钮。建议复制下载链接，粘贴到手机浏览器或电脑端下载。';
  el.hidden = false;
  syncSheetLock();
}

function closeZipDialog() {
  if (zipDialog.el) zipDialog.el.hidden = true;
  syncSheetLock();
}

function sortEntries(entries, mode) {
  if (mode === 'name' && state.lastList && state.lastList.book) return [...entries];
  const order = { folder: 0, image: 1, video: 2, audio: 3, pdf: 4, text: 5, doc: 6, archive: 7, other: 8 };
  const byName = (a, b) => a.name.localeCompare(b.name, 'zh-CN', { numeric: true, sensitivity: 'base' });
  return [...entries].sort((a, b) => {
    if (a.is_dir !== b.is_dir) return a.is_dir ? -1 : 1;
    let diff = 0;
    if (mode === 'time') diff = (b.mtime || 0) - (a.mtime || 0);
    else if (mode === 'size') diff = (b.size || 0) - (a.size || 0);
    else if (mode === 'kind') diff = (order[a.kind] ?? 9) - (order[b.kind] ?? 9);
    return diff !== 0 ? diff : byName(a, b);
  });
}

function thumbHtml(folderId, item) {
  if (item.is_dir) return `<span class="thumb k-folder">${icon('folder')}</span>`;
  if (item.kind === 'image') {
    return `<span class="thumb k-image"><img class="thumb-img" loading="lazy" decoding="async" src="${esc(thumbUrl(folderId, item.path, 'grid'))}" alt="" data-fallback="image"></span>`;
  }
  return `<span class="thumb k-${item.kind}">${icon(kindIcon(item.kind))}</span>`;
}

function itemHref(folderId, fromPath, item) {
  return item.is_dir ? browseHash(folderId, item.path) : viewHash(folderId, item.path, fromPath);
}

function rowHtml(folderId, fromPath, item) {
  const href = itemHref(folderId, fromPath, item);
  const meta = item.is_dir ? '文件夹' : `${formatSize(item.size)} · ${typeLabel(item)} · ${formatTime(item.mtime)}`;
  const side = item.is_dir
    ? `<span class="row-go">${icon('chevron-right')}</span>`
    : `<a class="row-dl" href="${esc(fileUrl(folderId, item.path, true))}" download="${esc(item.name)}" aria-label="下载 ${esc(item.name)}" title="下载">${icon('download')}</a>`;
  return `<div class="row-wrap">
    <a class="row-main" href="${href}">
      ${thumbHtml(folderId, item)}
      <span class="row-text"><span class="row-name">${esc(item.name)}</span><span class="row-meta">${esc(meta)}</span></span>
      ${item.is_dir ? side : ''}
    </a>
    ${item.is_dir ? '' : side}
  </div>`;
}

function tileHtml(folderId, fromPath, item) {
  const href = itemHref(folderId, fromPath, item);
  const meta = item.is_dir ? '文件夹' : `${formatSize(item.size)} · ${typeLabel(item)}`;
  let media = '';
  if (item.is_dir) {
    media = `<span class="tile-media k-folder">${icon('folder')}</span>`;
  } else if (item.kind === 'image') {
    media = `<span class="tile-media k-image"><img class="thumb-img" loading="lazy" decoding="async" src="${esc(thumbUrl(folderId, item.path, 'grid'))}" alt="" data-fallback="image"></span>`;
  } else {
    media = `<span class="tile-media k-${item.kind}">${icon(kindIcon(item.kind))}${item.kind === 'video' ? `<span class="tile-play">${icon('play')}</span>` : ''}</span>`;
  }
  const dl = item.is_dir ? '' : `<a class="tile-dl" href="${esc(fileUrl(folderId, item.path, true))}" download="${esc(item.name)}" aria-label="下载 ${esc(item.name)}" title="下载">${icon('download')}</a>`;
  return `<div class="tile-wrap">
    <a class="tile" href="${href}">
      ${media}
      <span class="tile-info"><span class="tile-name">${esc(item.name)}</span><span class="tile-meta">${esc(meta)}</span></span>
    </a>
    ${dl}
  </div>`;
}

function emptyFolderHtml(data) {
  const acts = [];
  if (data && data.upload_hint) {
    acts.push(`<button class="primary-btn" id="empty-upload" type="button">${icon('upload', 'ic-sm')}<span>上传文件到这里</span></button>`);
  }
  if (data && data.can_mkdir) {
    acts.push(`<button class="ghost-btn" id="empty-mkdir" type="button">${icon('folder-plus', 'ic-sm')}<span>新建文件夹</span></button>`);
  }
  if (!acts.length) {
    acts.push(`<a class="ghost-btn" href="#/">${icon('arrow-left', 'ic-sm')}<span>回到首页</span></a>`);
  }
  return `<div class="empty">
    <div class="empty-icon">${icon('folder-open')}</div>
    <h3>这个文件夹是空的</h3>
    <p>${acts.length && (data.upload_hint || data.can_mkdir) ? '可以直接往这里传文件，或者新建一个文件夹整理一下。' : '换一个文件夹看看，或者回到首页搜索其他文件。'}</p>
    <div class="empty-actions">${acts.join('')}</div>
  </div>`;
}

function renderEntries() {
  const data = state.lastList;
  const area = $('#file-area');
  if (!data || !area) return;
  const folderId = data.folder.id;
  const fromPath = data.path;
  const entries = sortEntries(data.entries, state.sort);
  state.currentEntries = entries;
  const count = $('#result-count');
  if (count) count.textContent = `${entries.length} 项`;
  const layoutBtn = $('#layout-toggle');
  if (layoutBtn) {
    layoutBtn.innerHTML = icon(state.layout === 'list' ? 'grid' : 'list');
    layoutBtn.setAttribute('aria-label', state.layout === 'list' ? '切换为网格视图' : '切换为列表视图');
  }
  if (!entries.length) {
    area.innerHTML = emptyFolderHtml(data);
  } else if (state.layout === 'grid') {
    area.innerHTML = `<div class="file-grid">${entries.map((item) => tileHtml(folderId, fromPath, item)).join('')}</div>`;
  } else {
    area.innerHTML = `<div class="file-list">${entries.map((item) => rowHtml(folderId, fromPath, item)).join('')}</div>`;
  }
}

function bindBrowse(folderId, relPath, data) {
  bindBrowseStatic(folderId, relPath);
  const sortSelect = $('#sort-select');
  if (sortSelect) sortSelect.addEventListener('change', () => {
    state.sort = sortSelect.value;
    store.set('fstation_sort', state.sort);
    renderEntries();
  });
  const layoutBtn = $('#layout-toggle');
  if (layoutBtn) layoutBtn.addEventListener('click', () => {
    state.layout = state.layout === 'list' ? 'grid' : 'list';
    store.set('fstation_layout', state.layout);
    renderEntries();
  });
  const uploadBtn = $('#browse-upload');
  if (uploadBtn) uploadBtn.addEventListener('click', () => {
    const hint = data && data.upload_hint;
    openUploadSheet(hint ? { target: hint.target, path: hint.path || '' } : {});
  });
  const zipBtn = $('#browse-zip');
  if (zipBtn) zipBtn.addEventListener('click', () => {
    if (isTouchShell()) openZipDialog(folderId, relPath || '', data);
    else triggerBrowserDownload(zipUrl(folderId, relPath || ''));
  });
  const mkdirBtn = $('#browse-mkdir');
  if (mkdirBtn) mkdirBtn.addEventListener('click', () => openMkdirDialog(folderId, relPath));
  const area = $('#file-area');
  if (area) area.addEventListener('click', (e) => {
    if (!(e.target instanceof Element)) return;
    if (e.target.closest('#empty-upload')) {
      const hint = data && data.upload_hint;
      openUploadSheet(hint ? { target: hint.target, path: hint.path || '' } : {});
    } else if (e.target.closest('#empty-mkdir')) {
      openMkdirDialog(folderId, relPath);
    }
  });
}

async function renderBrowse(folderId, relPath) {
  const seq = ++state.renderSeq;
  clearTimeout(state.searchTimer);
  if (state.searchAbort) { state.searchAbort.abort(); state.searchAbort = null; }
  document.body.classList.remove('viewer-open');
  state.lastList = null;
  const safeRel = String(relPath || '').replace(/^\/+|\/+$/g, '');
  appEl.innerHTML = browseShellHtml({ folderId, folderName: folderNameById(folderId), relPath: safeRel, data: null, loading: true });
  bindBrowseStatic(folderId, safeRel);
  const params = new URLSearchParams({ folder: folderId });
  if (safeRel) params.set('path', safeRel);
  try {
    const data = await api('/api/list?' + params.toString());
    if (seq !== state.renderSeq) return;
    state.lastList = data;
    appEl.innerHTML = browseShellHtml({ folderId, folderName: data.folder.name, relPath: data.path, data, loading: false });
    bindBrowse(folderId, data.path, data);
    renderEntries();
    const crumbs = $('#crumbs');
    if (crumbs) crumbs.scrollLeft = crumbs.scrollWidth;
  } catch (e) {
    if (seq !== state.renderSeq || e.code === 'auth_required') return;
    const backHref = safeRel ? browseHash(folderId, parentDir(safeRel)) : '#/';
    appEl.innerHTML = `<header class="subbar">
      <a class="icon-btn" href="${backHref}" aria-label="返回" title="返回">${icon('arrow-left')}</a>
      <div class="subbar-title"><span class="subbar-dot"></span><span class="subbar-name">${esc(folderNameById(folderId))}</span></div>
    </header>
    <main class="file-area">
      <div class="error-card">
        <h3>这个文件夹打不开</h3>
        <p>${esc(e.message || '请稍后再试')}</p>
        <button class="ghost-btn" id="browse-retry" type="button">重试</button>
      </div>
    </main>`;
    const retry = $('#browse-retry');
    if (retry) retry.addEventListener('click', () => renderBrowse(folderId, safeRel));
  }
}

/* ---------- 搜索 ---------- */

function searchHintHtml() {
  return `<div class="empty">
    <div class="empty-icon">${icon('search')}</div>
    <h3>找文件</h3>
    <p>输入文件名里的几个字，这里会列出匹配的文件和文件夹。</p>
  </div>`;
}

function searchShellHtml({ q, folderId, path, scopeName }) {
  const hasScope = !!folderId;
  const backHref = hasScope ? browseHash(folderId, path) : '#/';
  const chips = [];
  const scopeIcon = folderId === '@root' ? 'drive' : 'folder';
  if (hasScope) chips.push(`<span class="scope-chip active">${icon(scopeIcon, 'ic-sm')}${esc(scopeName || '当前文件夹')}</span>`);
  chips.push(hasScope
    ? `<a class="scope-chip" href="${searchHash({ q })}">${icon('search', 'ic-sm')}全部共享</a>`
    : `<span class="scope-chip active">${icon('search', 'ic-sm')}全部共享</span>`);
  const placeholder = hasScope ? `在「${esc(scopeName || '当前文件夹')}」里搜索` : '搜索所有共享文件';
  return `<header class="subbar">
    <a class="icon-btn" href="${backHref}" aria-label="返回" title="返回">${icon('arrow-left')}</a>
    <form class="search-form" id="search-form" role="search" autocomplete="off">
      ${icon('search')}
      <input class="search-input" id="search-input" type="search" inputmode="search" enterkeyhint="search" placeholder="${placeholder}" value="${esc(q)}" maxlength="80" aria-label="搜索关键词">
      <button class="clear-btn" id="search-clear" type="button" aria-label="清空搜索" ${q ? '' : 'hidden'}>${icon('x')}</button>
    </form>
  </header>
  <div class="scope-row">${chips.join('')}</div>
  <div class="search-summary" id="search-summary"></div>
  <main class="search-results" id="search-results"></main>`;
}

function searchRowHtml(item, query) {
  const href = item.is_dir ? browseHash(item.folder_id, item.path) : viewHash(item.folder_id, item.path, item.parent);
  const where = `${item.folder_name}${item.parent ? ` / ${item.parent}` : ''}`;
  const meta = item.is_dir ? `文件夹 · ${where}` : `${formatSize(item.size)} · ${typeLabel(item)} · ${where} · ${formatTime(item.mtime)}`;
  const side = item.is_dir
    ? `<span class="row-go">${icon('chevron-right')}</span>`
    : `<a class="row-dl" href="${esc(fileUrl(item.folder_id, item.path, true))}" download="${esc(item.name)}" aria-label="下载 ${esc(item.name)}" title="下载">${icon('download')}</a>`;
  return `<div class="row-wrap">
    <a class="row-main" href="${href}">
      ${thumbHtml(item.folder_id, item)}
      <span class="row-text"><span class="row-name">${highlight(item.name, query)}</span><span class="row-meta">${esc(meta)}</span></span>
      ${item.is_dir ? side : ''}
    </a>
    ${item.is_dir ? '' : side}
  </div>`;
}

function renderSearchResults(data, query, folderId, path) {
  const summary = $('#search-summary');
  const results = $('#search-results');
  if (!summary || !results) return;
  if (!data.results.length) {
    summary.textContent = '0 个结果';
    results.innerHTML = `<div class="empty">
      <div class="empty-icon">${icon('search')}</div>
      <h3>没有找到「${esc(query)}」</h3>
      <p>${folderId ? (folderId === '@root' ? '可以回到上一级文件夹再搜，或者换个更短的关键词。' : '可以切到「全部共享」再搜一次，或者换个更短的关键词。') : '换个关键词试试，或者只输入文件名里的一两个字。'}</p>
    </div>`;
    return;
  }
  summary.textContent = `找到 ${data.results.length} 个结果${data.truncated ? '，只显示前 300 个' : ''}`;
  results.innerHTML = `<div class="file-list">${data.results.map((item) => searchRowHtml(item, query)).join('')}</div>`;
}

async function runSearch(rawQuery, folderId, path) {
  const query = String(rawQuery || '').trim();
  const summary = $('#search-summary');
  const results = $('#search-results');
  if (!summary || !results) return;
  if (state.searchAbort) { state.searchAbort.abort(); state.searchAbort = null; }
  const seq = ++state.searchSeq;
  if (!query) {
    summary.textContent = '';
    results.innerHTML = searchHintHtml();
    return;
  }
  summary.textContent = '正在搜索…';
  results.innerHTML = skeletonRows(4);
  const controller = new AbortController();
  state.searchAbort = controller;
  const params = new URLSearchParams({ q: query });
  if (folderId) {
    params.set('folder', folderId);
    if (path) params.set('path', path);
  }
  try {
    const data = await api('/api/search?' + params.toString(), { signal: controller.signal });
    if (seq !== state.searchSeq) return;
    renderSearchResults(data, query, folderId, path);
  } catch (e) {
    if (e.name === 'AbortError' || seq !== state.searchSeq || e.code === 'auth_required') return;
    summary.textContent = '';
    results.innerHTML = `<div class="error-card"><h3>搜索没有完成</h3><p>${esc(e.message || '请稍后再试')}</p><button class="ghost-btn" id="search-retry" type="button">重试</button></div>`;
    const retry = $('#search-retry');
    if (retry) retry.addEventListener('click', () => runSearch(query, folderId, path));
  }
}

function renderSearchRoute(queryParams) {
  const seq = ++state.renderSeq;
  document.body.classList.remove('viewer-open');
  const q = queryParams.get('q') || '';
  const folderId = queryParams.get('folder') || '';
  const path = queryParams.get('path') || '';
  const scopeName = folderId ? folderNameById(folderId) : '';
  appEl.innerHTML = searchShellHtml({ q, folderId, path, scopeName });
  const input = $('#search-input');
  const clear = $('#search-clear');
  const form = $('#search-form');
  const updateHash = (value) => history.replaceState(null, '', searchHash({ q: value.trim(), folder: folderId, path }));
  if (input) {
    input.addEventListener('input', () => {
      if (clear) clear.hidden = !input.value;
      updateHash(input.value);
      clearTimeout(state.searchTimer);
      const value = input.value;
      state.searchTimer = setTimeout(() => {
        if (seq !== state.renderSeq) return;
        runSearch(value, folderId, path);
      }, 280);
    });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        clearTimeout(state.searchTimer);
        input.blur();
        updateHash(input.value);
        runSearch(input.value, folderId, path);
      }
    });
  }
  if (form) form.addEventListener('submit', (e) => {
    e.preventDefault();
    clearTimeout(state.searchTimer);
    if (input) {
      input.blur();
      updateHash(input.value);
      runSearch(input.value, folderId, path);
    }
  });
  if (clear) clear.addEventListener('click', () => {
    if (!input) return;
    input.value = '';
    clear.hidden = true;
    clearTimeout(state.searchTimer);
    updateHash('');
    input.focus();
    runSearch('', folderId, path);
  });
  if (q.trim()) {
    runSearch(q, folderId, path);
  } else {
    const summary = $('#search-summary');
    const results = $('#search-results');
    if (summary) summary.textContent = '';
    if (results) results.innerHTML = searchHintHtml();
    if (input) setTimeout(() => { try { input.focus({ preventScroll: true }); } catch (e) { input.focus(); } }, 80);
  }
}

/* ---------- 查看器 ---------- */

function viewerHtml({ folderId, filePath, fileName, kind, from, backHash, light }) {
  const download = fileUrl(folderId, filePath, true);
  const raw = fileUrl(folderId, filePath, false);
  const back = `<a class="icon-btn viewer-back" href="${backHash}" aria-label="返回文件夹" title="返回文件夹">${icon('arrow-left')}<span>返回</span></a>`;
  const dlBtn = `<a class="icon-btn viewer-download" href="${esc(download)}" download="${esc(fileName)}" aria-label="下载" title="下载">${icon('download')}</a>`;
  const mediaNav = `<button class="nav-btn prev" id="media-prev" type="button" aria-label="上一个" hidden>${icon('arrow-left')}</button>
        <button class="nav-btn next" id="media-next" type="button" aria-label="下一个" hidden>${icon('chevron-right')}</button>`;
  let body = '';
  if (kind === 'image') {
    body = `<div class="viewer-body">
      <div class="viewer-stage media-stage image-stage" id="media-stage">
        <img id="viewer-img" src="${esc(thumbUrl(folderId, filePath, 'view'))}" alt="${esc(fileName)}" decoding="async" draggable="false">
        ${mediaNav}
      </div>
      <div class="viewer-foot" id="viewer-foot"></div>
    </div>`;
  } else if (kind === 'video') {
    body = `<div class="viewer-body">
      <div class="viewer-stage media-stage video-stage" id="media-stage">
        <video id="viewer-video" controls playsinline webkit-playsinline x5-playsinline preload="metadata" src="${raw}"></video>
        ${mediaNav}
      </div>
      <div class="viewer-foot" id="viewer-foot"></div>
    </div>`;
  } else if (kind === 'audio') {
    body = `<div class="viewer-body">
      <div class="viewer-stage">
        <div class="audio-card">
          <div class="audio-art">${icon('music')}</div>
          <div class="audio-name">${esc(fileName)}</div>
          <audio id="viewer-audio" controls preload="metadata" src="${raw}"></audio>
        </div>
      </div>
      <div class="viewer-foot" id="viewer-foot"><span>${esc(typeLabel(fileName))} 音频</span><span>下载请点右上角</span></div>
    </div>`;
  } else if (kind === 'pdf') {
    body = `<div class="viewer-body">
      <div class="viewer-stage pdf-stage"><iframe class="pdf-frame" src="${raw}#view=FitH" title="${esc(fileName)}"></iframe></div>
      <div class="viewer-foot"><span>PDF 文档</span><span>显示不出来时，点右上角下载查看</span></div>
    </div>`;
  } else if (kind === 'text') {
    body = `<div class="viewer-body">
      <div class="viewer-stage text-stage">
        <div class="text-card" id="text-card">
          <div class="text-tools">
            <div class="text-tools-main">
              <span class="chapter-progress" id="chapter-progress" hidden></span>
              <button class="tool-btn chapter-btn" id="btn-prev-chapter" type="button" hidden>上一章</button>
              <button class="tool-btn chapter-btn" id="btn-next-chapter" type="button" hidden>下一章</button>
            </div>
            <div class="text-tools-side">
              <button class="tool-btn${state.textWrap ? ' active' : ''}" id="btn-wrap" type="button">自动换行</button>
              <button class="tool-btn" id="btn-copy" type="button">${icon('copy', 'ic-sm')}<span>复制</span></button>
            </div>
          </div>
          <div class="text-view${state.textWrap ? ' wrap' : ''}" id="text-view" tabindex="0"><div class="text-placeholder">正在读取…</div></div>
          <div class="text-note" id="text-note"></div>
        </div>
      </div>
    </div>`;
  } else {
    body = `<div class="viewer-body viewer-scroll">
      <div class="viewer-stage">
        <div class="unsupported-card">
          <div class="unsupported-icon k-${kind}">${icon(kindIcon(kind))}</div>
          <h2>${esc(fileName)}</h2>
          <p class="unsupported-type">${esc(typeLabel(fileName))} 文件 · 当前浏览器不能直接预览这个类型</p>
          <div class="unsupported-actions">
            <a class="primary-btn" href="${esc(download)}" download="${esc(fileName)}">${icon('download')}<span>下载文件</span></a>
            <a class="ghost-btn" href="${backHash}">${icon('arrow-left')}<span>返回文件夹</span></a>
          </div>
          <p class="unsupported-hint">下载后可以用手机里对应的应用打开；想回文件列表时，点这里或左上角「返回」都可以。</p>
        </div>
      </div>
    </div>`;
  }
  return `<div class="viewer${light ? ' light' : ''}" data-kind="${kind}">
    <header class="viewer-bar">
      ${back}
      <div class="viewer-title">${esc(fileName)}</div>
      ${dlBtn}
    </header>
    ${body}
  </div>`;
}

function bindViewerBasics() {
  const wrapBtn = $('#btn-wrap');
  const pre = $('#text-view');
  if (wrapBtn && pre) {
    wrapBtn.addEventListener('click', () => {
      state.textWrap = !state.textWrap;
      store.set('fstation_wrap', state.textWrap ? '1' : '0');
      pre.classList.toggle('wrap', state.textWrap);
      wrapBtn.classList.toggle('active', state.textWrap);
    });
  }
  const copyBtn = $('#btn-copy');
  if (copyBtn) {
    copyBtn.addEventListener('click', async () => {
      if (!state.viewer.text) { toast('还没有可复制的内容'); return; }
      const ok = await copyText(state.viewer.text);
      toast(ok ? (state.viewer.chapters ? '已复制当前已加载的章节' : '已复制全文') : '复制失败，请长按文本手动选择');
    });
  }
}

/* ---------- 文本阅读：章节连续阅读 / 电子书 ---------- */

function chapterLabel(name) {
  return String(name || '').replace(/\.[^.]+$/, '');
}

function cleanChapterContent(raw, title) {
  const lines = String(raw || '').replace(/\r\n?/g, '\n').split('\n');
  let idx = 0;
  while (idx < lines.length && !lines[idx].trim()) idx += 1;
  if (idx < lines.length) {
    const first = lines[idx].trim();
    const headingLike = first === title || (/^第\s*[0-9零〇一二两三四五六七八九十百千万]+\s*[章节回集卷部篇话]/.test(first) && first.length <= 40);
    if (headingLike) idx += 1;
  }
  return lines.slice(idx).join('\n').replace(/^\s*\n+/, '');
}

function chapterSectionHtml(index, chapter, data, showHeading) {
  const title = chapter ? chapterLabel(chapter.name) : '';
  const content = showHeading ? cleanChapterContent(data.content || '', title) : (data.content || '');
  return `<section class="chapter-section${showHeading ? '' : ' plain-section'}" id="chapter-${index}" data-chapter-index="${index}">
    ${showHeading ? `<h2 class="chapter-heading">${esc(title)}</h2>` : ''}
    <div class="chapter-body">${esc(content)}</div>
    ${data.truncated ? '<div class="chapter-cut">本章文件较大，只显示前 160 KB；完整内容可以点右上角下载原文件。</div>' : ''}
  </section>`;
}

function updateChapterChrome() {
  const v = state.viewer;
  const progress = $('#chapter-progress');
  const prev = $('#btn-prev-chapter');
  const next = $('#btn-next-chapter');
  if (!v.chapters) {
    if (progress) progress.hidden = true;
    if (prev) prev.hidden = true;
    if (next) next.hidden = true;
    return;
  }
  const focus = v.focusIndex >= 0 ? v.focusIndex : v.chapterIndex;
  const total = v.chapters.length;
  if (progress) {
    progress.hidden = false;
    progress.textContent = `第 ${focus + 1} / ${total} 章`;
  }
  if (prev) {
    prev.hidden = focus <= 0;
    prev.disabled = focus <= 0;
  }
  if (next) {
    next.hidden = focus >= total - 1;
    next.disabled = focus >= total - 1;
  }
}

function updateTextFooter() {
  const v = state.viewer;
  const view = $('#text-view');
  const note = $('#text-note');
  const oldEnd = $('#chapter-end');
  if (oldEnd) oldEnd.remove();
  if (!v.chapters) return;
  const total = v.chapters.length;
  if (note) {
    const loaded = Math.max(0, v.loadedIndex - v.chapterIndex + 1);
    const bits = [`已加载 ${loaded} / ${total} 章`];
    if (v.encoding && v.encoding !== 'utf-8') bits.push(`按 ${v.encoding} 读取`);
    if (v.loadedIndex < total - 1) bits.push('看到末尾自动接下一章');
    note.textContent = bits.join(' · ');
  }
  if (!view) return;
  const end = document.createElement('div');
  end.className = 'chapter-end';
  end.id = 'chapter-end';
  if (v.chapterError) {
    end.innerHTML = `<span>下一章没接上：${esc(v.chapterError)}</span><button class="tool-btn" id="chapter-retry" type="button">重试</button>`;
  } else if (v.chapterLoading) {
    end.textContent = '正在接下一章…';
  } else if (v.loadedIndex < total - 1) {
    end.textContent = `本章完 · 继续向下看会自动接「${chapterLabel(v.chapters[v.loadedIndex + 1].name)}」`;
  } else {
    end.textContent = `已到全书最后一章（共 ${total} 章）`;
  }
  view.appendChild(end);
  const retry = $('#chapter-retry');
  if (retry) {
    retry.addEventListener('click', () => {
      v.chapterError = '';
      updateTextFooter();
      appendNextChapter(state.renderSeq, { scrollTo: true });
    });
  }
}

function updateFocusFromScroll() {
  const v = state.viewer;
  const view = $('#text-view');
  if (!v.chapters || !view) return;
  let focus = v.chapterIndex;
  const probe = view.scrollTop + 64;
  const sections = $$('.chapter-section', view);
  for (const sec of sections) {
    const idx = Number(sec.dataset.chapterIndex);
    if (!Number.isFinite(idx)) continue;
    if (sec.offsetTop <= probe) focus = idx;
    else break;
  }
  if (focus >= 0 && focus !== v.focusIndex) {
    v.focusIndex = focus;
    updateChapterChrome();
  }
}

function scrollToChapter(index) {
  const view = $('#text-view');
  const sec = $('#chapter-' + index);
  if (!view || !sec) return;
  view.scrollTo({ top: Math.max(0, sec.offsetTop - 8), behavior: 'smooth' });
}

function checkTextBottom(seq) {
  const v = state.viewer;
  const view = $('#text-view');
  if (!v.chapters || !view || v.chapterLoading || v.chapterError) return;
  if (v.loadedIndex >= v.chapters.length - 1) return;
  if (view.scrollTop + view.clientHeight >= view.scrollHeight - 140) {
    appendNextChapter(seq);
  }
}

async function appendNextChapter(seq, opts = {}) {
  const v = state.viewer;
  if (!v.chapters || v.chapterLoading) return false;
  const nextIdx = v.loadedIndex + 1;
  if (nextIdx >= v.chapters.length) return false;
  const chapter = v.chapters[nextIdx];
  const view = $('#text-view');
  if (!view) return false;
  v.chapterLoading = true;
  v.chapterError = '';
  const oldEnd = $('#chapter-end');
  if (oldEnd) oldEnd.remove();
  updateTextFooter();
  try {
    const params = new URLSearchParams({ folder: v.folderId, path: chapter.path });
    const data = await api('/api/text?' + params.toString());
    if (seq !== state.renderSeq) return false;
    const holder = document.createElement('div');
    holder.innerHTML = chapterSectionHtml(nextIdx, chapter, data, true);
    const section = holder.firstElementChild;
    if (section) view.appendChild(section);
    v.loadedIndex = nextIdx;
    const clean = cleanChapterContent(data.content || '', chapterLabel(chapter.name));
    v.text += (v.text ? '\n\n' : '') + `${chapterLabel(chapter.name)}\n\n${clean}`;
    updateChapterChrome();
    if (opts && opts.scrollTo) scrollToChapter(nextIdx);
    setTimeout(() => { if (seq === state.renderSeq) checkTextBottom(seq); }, 60);
    return true;
  } catch (e) {
    if (seq !== state.renderSeq || e.code === 'auth_required') return false;
    v.chapterError = e.message || '网络错误';
    return false;
  } finally {
    if (seq === state.renderSeq) {
      v.chapterLoading = false;
      updateTextFooter();
    }
  }
}

function goPrevChapter(seq) {
  const v = state.viewer;
  if (!v.chapters) return;
  const focus = v.focusIndex >= 0 ? v.focusIndex : v.chapterIndex;
  const target = focus - 1;
  if (target < 0) return;
  if ($('#chapter-' + target)) {
    scrollToChapter(target);
    return;
  }
  const chapter = v.chapters[target];
  if (!chapter) return;
  location.hash = viewHash(v.folderId, chapter.path, v.fromPath || parentDir(chapter.path));
}

async function goNextChapter(seq) {
  const v = state.viewer;
  if (!v.chapters) return;
  const focus = v.focusIndex >= 0 ? v.focusIndex : v.chapterIndex;
  const target = focus + 1;
  if (target >= v.chapters.length) return;
  if ($('#chapter-' + target)) {
    scrollToChapter(target);
    return;
  }
  if (target === v.loadedIndex + 1) {
    await appendNextChapter(seq, { scrollTo: true });
  }
}

async function initTextViewer(seq, folderId, filePath) {
  const view = $('#text-view');
  const note = $('#text-note');
  try {
    const params = new URLSearchParams({ folder: folderId, path: filePath });
    const ext = fileExtClient(baseName(filePath));
    const tasks = [api('/api/text?' + params.toString())];
    if (ext === 'txt') {
      tasks.push(api('/api/book?' + params.toString()).catch(() => null));
    }
    const [data, book] = await Promise.all(tasks);
    if (seq !== state.renderSeq) return;
    const v = state.viewer;
    v.encoding = data.encoding || 'utf-8';
    v.text = data.content || '';
    if (!view) return;

    const usable = book && book.eligible && Array.isArray(book.chapters) && book.chapters.length >= 2;
    if (usable) {
      let idx = Number.isInteger(book.current) ? book.current : -1;
      if (idx < 0 || !book.chapters[idx] || book.chapters[idx].path !== filePath) {
        idx = book.chapters.findIndex((chapter) => chapter.path === filePath);
      }
      if (idx >= 0) {
        v.chapters = book.chapters;
        v.chapterIndex = idx;
        v.loadedIndex = idx;
        v.focusIndex = idx;
        v.bookTitle = book.title || '';
        v.text = cleanChapterContent(data.content || '', chapterLabel(book.chapters[idx].name));
        view.innerHTML = chapterSectionHtml(idx, book.chapters[idx], data, true);
        const wrapBtn = $('#btn-wrap');
        if (wrapBtn) wrapBtn.hidden = true;
        updateChapterChrome();
        updateTextFooter();

        const prevBtn = $('#btn-prev-chapter');
        const nextBtn = $('#btn-next-chapter');
        if (prevBtn) prevBtn.addEventListener('click', () => goPrevChapter(seq));
        if (nextBtn) nextBtn.addEventListener('click', () => goNextChapter(seq));
        let raf = 0;
        view.addEventListener('scroll', () => {
          if (raf) return;
          raf = requestAnimationFrame(() => {
            raf = 0;
            if (seq !== state.renderSeq) return;
            updateFocusFromScroll();
            checkTextBottom(seq);
          });
        }, { passive: true });
        view.scrollTop = 0;
        setTimeout(() => { if (seq === state.renderSeq) checkTextBottom(seq); }, 120);
        return;
      }
    }

    view.innerHTML = `<div class="chapter-section plain-section"><div class="chapter-body">${esc(data.content || '')}</div></div>`;
    if (note) {
      const bits = [];
      if (data.encoding && data.encoding !== 'utf-8') bits.push(`按 ${data.encoding} 读取`);
      bits.push(formatSize(data.size));
      if (data.truncated) bits.push('只显示前 160 KB，完整内容请下载查看');
      note.textContent = bits.join(' · ');
    }
  } catch (e) {
    if (seq !== state.renderSeq || e.code === 'auth_required') return;
    if (view) view.innerHTML = `<div class="text-placeholder">读取失败：${esc(e.message || '请稍后再试')}</div>`;
    if (note) note.textContent = '';
  }
}

/* ---------- 图片 / 视频：同类文件列表与左右滑动切换 ---------- */

function updateMediaNav() {
  const v = state.viewer;
  const prev = $('#media-prev');
  const next = $('#media-next');
  const multi = v.items.length > 1 && v.index >= 0;
  if (prev) prev.hidden = !multi;
  if (next) next.hidden = !multi;
  const foot = $('#viewer-foot');
  if (foot) {
    const bits = [];
    if (multi) bits.push(`${v.index + 1} / ${v.items.length}`);
    const cur = v.index >= 0 ? v.items[v.index] : null;
    if (cur) {
      bits.push(formatSize(cur.size));
      bits.push(formatTime(cur.mtime));
    }
    if (multi) bits.push('左右滑动切换');
    foot.textContent = bits.join(' · ');
  }
}

function goMedia(step) {
  const v = state.viewer;
  if (!v.items || v.items.length < 2 || v.index < 0) return;
  const media = document.querySelector('#viewer-video, #viewer-audio');
  if (media && typeof media.pause === 'function') {
    try { media.pause(); } catch (e) { /* 忽略 */ }
  }
  const n = v.items.length;
  const nextIndex = (v.index + step + n) % n;
  const next = v.items[nextIndex];
  location.hash = viewHash(v.folderId, next.path, v.fromPath);
}

async function loadMediaSiblings(seq, folderId, filePath, from, kind) {
  try {
    const params = new URLSearchParams({ folder: folderId, path: from || '' });
    const data = await api('/api/list?' + params.toString());
    if (seq !== state.renderSeq) return;
    const items = data.entries
      .filter((item) => !item.is_dir && item.kind === kind)
      .sort((a, b) => a.name.localeCompare(b.name, 'zh-CN', { numeric: true, sensitivity: 'base' }));
    const index = items.findIndex((item) => item.path === filePath);
    if (index < 0) {
      state.viewer.items = [];
      state.viewer.index = -1;
    } else {
      state.viewer.items = items;
      state.viewer.index = index;
    }
    updateMediaNav();
  } catch (e) {
    /* 没有同级列表也能看当前这个，不打断查看 */
  }
}

function setupMediaViewer({ folderId, filePath, fileName, kind, seq }) {
  const stage = $('#media-stage');
  const prev = $('#media-prev');
  const next = $('#media-next');
  if (prev) prev.addEventListener('click', () => goMedia(-1));
  if (next) next.addEventListener('click', () => goMedia(1));
  if (!stage) return;

  if (kind === 'image') {
    const img = $('#viewer-img');
    if (img) {
      img.addEventListener('error', () => {
        if (seq !== state.renderSeq) return;
        stage.innerHTML = `<div class="viewer-error">${icon('image')}<p>这张图片无法直接显示，可能是格式不受支持。</p><div class="viewer-error-actions"><a class="ghost-btn" href="${esc(fileUrl(folderId, filePath, true))}" download="${esc(fileName)}">${icon('download')}<span>下载原图</span></a><a class="ghost-btn" href="${state.viewer.backHash}">${icon('arrow-left')}<span>返回文件夹</span></a></div></div>`;
      });
    }
  }

  let tracking = false;
  let sx = 0;
  let sy = 0;
  let started = 0;
  stage.addEventListener('touchstart', (e) => {
    if (e.touches.length !== 1) { tracking = false; return; }
    const touch = e.touches[0];
    if (kind === 'video') {
      const video = $('#viewer-video');
      if (video) {
        const rect = video.getBoundingClientRect();
        // 视频底部是进度条和播放控制，别把拖进度误当成翻下一个
        if (touch.clientY > rect.bottom - 78 && touch.clientX >= rect.left && touch.clientX <= rect.right) {
          tracking = false;
          return;
        }
      }
    }
    tracking = true;
    sx = touch.clientX;
    sy = touch.clientY;
    started = Date.now();
  }, { passive: true });
  stage.addEventListener('touchend', (e) => {
    if (!tracking || e.changedTouches.length !== 1) return;
    tracking = false;
    const touch = e.changedTouches[0];
    const dx = touch.clientX - sx;
    const dy = touch.clientY - sy;
    if (Date.now() - started > 950) return;
    if (Math.abs(dx) >= 56 && Math.abs(dx) > Math.abs(dy) * 1.35) {
      goMedia(dx < 0 ? 1 : -1);
    }
  }, { passive: true });
  stage.addEventListener('touchcancel', () => { tracking = false; }, { passive: true });
}

function renderViewer(folderId, filePath, fromPath) {
  const seq = ++state.renderSeq;
  clearTimeout(state.searchTimer);
  if (state.searchAbort) { state.searchAbort.abort(); state.searchAbort = null; }
  document.body.classList.add('viewer-open');
  const fileName = baseName(filePath);
  const kind = kindForName(fileName);
  const parent = parentDir(filePath);
  const from = fromPath || parent;
  const backHash = browseHash(folderId, from);
  const light = ['text', 'pdf', 'doc', 'archive', 'other'].includes(kind);
  state.viewer = {
    kind, items: [], index: -1, folderId, filePath, fileName, fromPath: from, backHash, text: '',
    chapters: null, chapterIndex: -1, loadedIndex: -1, focusIndex: -1, chapterLoading: false, chapterError: '', bookTitle: '', encoding: 'utf-8',
  };
  appEl.innerHTML = viewerHtml({ folderId, filePath, fileName, kind, from, backHash, light });
  bindViewerBasics();
  if (kind === 'text') {
    initTextViewer(seq, folderId, filePath);
  } else if (kind === 'image' || kind === 'video') {
    setupMediaViewer({ folderId, filePath, fileName, kind, seq });
    loadMediaSiblings(seq, folderId, filePath, from, kind);
    if (kind === 'video') {
      const video = $('#viewer-video');
      if (video) video.addEventListener('error', () => {
        if (seq !== state.renderSeq) return;
        const stage = video.closest('.viewer-stage');
        if (!stage) return;
        stage.innerHTML = `<div class="viewer-error">${icon('video')}<p>浏览器没能播放这个视频，可能是编码格式不受支持。<br>下载到手机后用本地播放器打开试试。</p><div class="viewer-error-actions"><a class="ghost-btn" href="${esc(fileUrl(folderId, filePath, true))}" download="${esc(fileName)}">${icon('download')}<span>下载视频</span></a><a class="ghost-btn" href="${state.viewer.backHash}">${icon('arrow-left')}<span>返回文件夹</span></a></div></div>`;
      });
    }
  } else if (kind === 'audio') {
    const audio = $('#viewer-audio');
    if (audio) audio.addEventListener('error', () => toast('这个音频格式浏览器没能播放，下载后试试'));
  }
  window.scrollTo(0, 0);
}

/* ---------- 上传弹层与新建文件夹 ---------- */

const uploadSheet = {
  el: null,
  target: '',
  path: '',
  baseTarget: '',
  basePath: '',
  atCurrent: false,
  targets: [],
  queue: [],
  running: false,
};

const mkdirDialog = { el: null, folderId: '@root', path: '', submitting: false };
const zipDialog = { el: null, url: '', title: '' };

function syncSheetLock() {
  const uploadOpen = !!(uploadSheet.el && !uploadSheet.el.hidden);
  const mkdirOpen = !!(mkdirDialog.el && !mkdirDialog.el.hidden);
  const zipOpen = !!(zipDialog.el && !zipDialog.el.hidden);
  document.body.classList.toggle('sheet-open', uploadOpen || mkdirOpen || zipOpen);
}

function uploadTargetLabel(t) {
  if (!t) return '';
  return `${t.name}${t.is_default ? '（默认位置）' : '（共享文件夹）'}`;
}

function currentFolderShortName() {
  return baseName(uploadSheet.basePath) || uploadSheet.basePath;
}

function renderUploadTargetNote() {
  const note = $('#upload-target-note');
  if (!note) return;
  const t = uploadSheet.targets.find((x) => x.id === uploadSheet.target);
  if (!t) {
    note.textContent = '';
    return;
  }
  let text = '';
  if (uploadSheet.atCurrent && uploadSheet.path) {
    text = `将保存到当前文件夹：${t.name} / ${uploadSheet.path}`;
  } else {
    text = t.is_default ? `保存到电脑的「${t.name}」` : `保存到共享文件夹「${t.name}」`;
  }
  if (t.exists === false) text += ' · 目标文件夹暂时不存在';
  note.textContent = text;
}

function populateUploadTargets() {
  const sel = $('#upload-target');
  if (!sel) return;
  const currentOption = uploadSheet.basePath
    ? `<option value="__current__">当前文件夹：${esc(currentFolderShortName())}</option>`
    : '';
  sel.innerHTML = currentOption + uploadSheet.targets.map((t) => `<option value="${esc(t.id)}">${esc(uploadTargetLabel(t))}</option>`).join('');
  if (!uploadSheet.targets.some((t) => t.id === uploadSheet.target)) {
    uploadSheet.target = uploadSheet.targets.length ? uploadSheet.targets[0].id : '';
    uploadSheet.atCurrent = false;
  }
  sel.value = uploadSheet.atCurrent && uploadSheet.basePath ? '__current__' : uploadSheet.target;
  sel.disabled = uploadSheet.running;
  renderUploadTargetNote();
}

function uploadQueueItemHtml(item, idx) {
  const pct = item.status === 'waiting' ? 0
    : item.size <= 0 ? 100
      : Math.max(0, Math.min(100, Math.round((item.received / item.size) * 100)));
  let meta = '';
  if (item.status === 'waiting') meta = '排队中';
  else if (item.status === 'uploading') meta = `${formatSize(item.received)} / ${formatSize(item.size)} · ${pct}%`;
  else if (item.status === 'done') meta = `已保存${item.savedName ? ` · ${item.savedName}` : ''}`;
  else if (item.status === 'duplicate') meta = `电脑里已有相同文件${item.savedName ? ` · ${item.savedName}` : ''}`;
  else if (item.status === 'error') meta = item.error || '上传失败';
  const retry = item.status === 'error'
    ? `<button class="queue-retry" type="button" data-upload-retry="${idx}">重试</button>` : '';
  return `<div class="queue-item status-${item.status}">
    <div class="queue-top">
      <span class="queue-name">${esc(item.name)}</span>
      <span class="queue-size">${formatSize(item.size)}</span>
    </div>
    <div class="queue-bar"><span style="width:${pct}%"></span></div>
    <div class="queue-foot"><span class="queue-meta">${esc(meta)}</span>${retry}</div>
  </div>`;
}

function renderUploadQueue() {
  const box = $('#upload-queue');
  if (!box) return;
  if (!uploadSheet.queue.length) {
    box.innerHTML = `<div class="queue-empty">${icon('upload')}<p>还没有选择文件。上面的按钮一次可以选多张照片或几个文件。</p></div>`;
    return;
  }
  box.innerHTML = uploadSheet.queue.map((item, idx) => uploadQueueItemHtml(item, idx)).join('');
}

function ensureUploadSheet() {
  if (uploadSheet.el) return uploadSheet.el;
  const wrap = document.createElement('div');
  wrap.className = 'sheet-backdrop';
  wrap.id = 'upload-sheet-backdrop';
  wrap.hidden = true;
  wrap.innerHTML = `<section class="sheet" role="dialog" aria-modal="true" aria-labelledby="upload-sheet-title">
    <div class="sheet-grab"></div>
    <div class="sheet-head">
      <div><p class="eyebrow">手机 → 电脑</p><h2 id="upload-sheet-title">上传到电脑</h2></div>
      <button class="icon-btn" id="upload-close" type="button" aria-label="关闭" title="关闭">${icon('x')}</button>
    </div>
    <div class="sheet-body">
      <label class="sheet-label" for="upload-target">保存到</label>
      <span class="select-wrap sheet-select-wrap">
        <select class="sheet-select" id="upload-target"></select>
        ${icon('chevron-down')}
      </span>
      <p class="sheet-hint" id="upload-target-note"></p>
      <label class="file-pick" for="upload-file">
        <span class="file-pick-icon">${icon('upload')}</span>
        <span class="file-pick-text"><strong>选择照片、视频或文件</strong><small>可以一次选多个，大文件会自动分片上传；上传时请保持页面在前台</small></span>
      </label>
      <input id="upload-file" type="file" multiple hidden>
      <div class="upload-queue" id="upload-queue"></div>
    </div>
  </section>`;
  document.body.appendChild(wrap);
  uploadSheet.el = wrap;
  $('#upload-close').addEventListener('click', closeUploadSheet);
  wrap.addEventListener('click', (e) => {
    if (e.target === wrap) closeUploadSheet();
  });
  $('#upload-target').addEventListener('change', (e) => {
    const value = e.target.value;
    if (value === '__current__') {
      uploadSheet.target = uploadSheet.baseTarget;
      uploadSheet.path = uploadSheet.basePath;
      uploadSheet.atCurrent = true;
    } else {
      uploadSheet.target = value;
      uploadSheet.path = '';
      uploadSheet.atCurrent = false;
    }
    const titleEl = $('#upload-sheet-title');
    if (titleEl) titleEl.textContent = uploadSheet.atCurrent ? '上传到当前文件夹' : '上传到电脑';
    renderUploadTargetNote();
  });
  $('#upload-file').addEventListener('change', (e) => {
    const files = Array.from(e.target.files || []);
    e.target.value = '';
    if (!files.length) return;
    for (const file of files) {
      uploadSheet.queue.push({
        id: `u${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
        file,
        name: file.name || '未命名文件',
        size: file.size || 0,
        status: 'waiting',
        received: 0,
        error: '',
        savedName: '',
        savedPath: '',
      });
    }
    renderUploadQueue();
    processUploadQueue();
  });
  $('#upload-queue').addEventListener('click', (e) => {
    if (!(e.target instanceof Element)) return;
    const btn = e.target.closest('[data-upload-retry]');
    if (!btn) return;
    const idx = Number(btn.getAttribute('data-upload-retry'));
    const item = uploadSheet.queue[idx];
    if (!item || item.status !== 'error') return;
    item.status = 'waiting';
    item.error = '';
    item.received = 0;
    renderUploadQueue();
    processUploadQueue();
  });
  return wrap;
}

async function openUploadSheet(prefill = {}) {
  const el = ensureUploadSheet();
  if (uploadSheet.running) {
    el.hidden = false;
    syncSheetLock();
    populateUploadTargets();
    renderUploadQueue();
    return;
  }
  try {
    const data = await api('/api/upload/targets');
    state.uploadTargets = Array.isArray(data.targets) ? data.targets : [];
  } catch (e) {
    if (e.code === 'auth_required') return;
    if (!state.uploadTargets.length) {
      toast(e.message || '读取上传位置失败');
      return;
    }
  }
  uploadSheet.targets = state.uploadTargets;
  if (!uploadSheet.targets.length) {
    toast('电脑上还没有可上传的位置');
    return;
  }
  const wanted = prefill.target && uploadSheet.targets.some((t) => t.id === prefill.target)
    ? prefill.target
    : uploadSheet.targets[0].id;
  uploadSheet.target = wanted;
  uploadSheet.baseTarget = wanted;
  uploadSheet.basePath = prefill.path || '';
  uploadSheet.path = prefill.path || '';
  uploadSheet.atCurrent = !!uploadSheet.basePath;
  const title = $('#upload-sheet-title');
  if (title) title.textContent = uploadSheet.atCurrent ? '上传到当前文件夹' : '上传到电脑';
  el.hidden = false;
  syncSheetLock();
  populateUploadTargets();
  renderUploadQueue();
}

function closeUploadSheet() {
  if (uploadSheet.el) uploadSheet.el.hidden = true;
  syncSheetLock();
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function apiTimed(url, opts = {}, timeoutMs = 30000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await api(url, { ...opts, signal: controller.signal });
  } catch (err) {
    if (err && err.name === 'AbortError') {
      const timeout = new Error('请求超时，正在重试');
      timeout.code = 'timeout';
      timeout.retryable = true;
      throw timeout;
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

async function uploadOne(item, target, targetPath) {
  item.status = 'uploading';
  item.received = 0;
  item.error = '';
  renderUploadQueue();
  let uploadId = '';
  try {
    const init = await apiTimed('/api/upload/init', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        filename: item.name,
        size: item.size,
        last_modified: item.file.lastModified || 0,
        target,
        path: targetPath || '',
      }),
    }, 30000);
    uploadId = init.upload_id;
    const chunkSize = Number(init.chunk_size) || 4 * 1024 * 1024;
    let offset = 0;
    let retries = 0;
    let realigns = 0;
    while (offset < item.size) {
      const end = Math.min(offset + chunkSize, item.size);
      try {
        const res = await apiTimed(`/api/upload/chunk?id=${encodeURIComponent(uploadId)}&offset=${offset}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/octet-stream' },
          body: item.file.slice(offset, end),
        }, 90000);
        const next = Number(res.received);
        offset = Number.isFinite(next) && next > offset ? next : end;
        retries = 0;
        item.received = offset;
        renderUploadQueue();
      } catch (err) {
        if (err.code === 'auth_required') throw err;
        if (err.code === 'offset_mismatch' && err.data && Number.isFinite(Number(err.data.received))) {
          const nextOffset = Math.max(0, Number(err.data.received));
          realigns += 1;
          if (nextOffset === offset || realigns > 6) throw err;
          offset = nextOffset;
          item.received = offset;
          retries = 0;
          renderUploadQueue();
          continue;
        }
        retries += 1;
        const retryable = !!err.retryable || !err.status || err.status >= 500 || err.status === 408 || err.status === 429;
        if (retries > 3 || !retryable) throw err;
        item.error = err.retryable ? '网络卡住了，正在重试…' : '';
        renderUploadQueue();
        await sleep(600 * retries);
      }
    }
    const done = await apiTimed('/api/upload/complete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: uploadId }),
    }, 180000);
    item.received = item.size;
    item.status = done.status === 'duplicate' ? 'duplicate' : 'done';
    item.savedName = done.saved_name || item.name;
    item.savedPath = done.saved_path || '';
    renderUploadQueue();
  } catch (err) {
    if (err.code === 'auth_required') {
      item.status = 'error';
      item.error = '访问码失效，请重新登录';
      renderUploadQueue();
      throw err;
    }
    item.status = 'error';
    item.error = err.message || '上传失败';
    renderUploadQueue();
  }
}

async function refreshAfterUpload() {
  try {
    const data = await api('/api/state');
    applyAuth(data);
    const route = parseRoute();
    if (route.name === 'f' && route.segs[1]) {
      await renderBrowse(route.segs[1], route.query.get('p') || '');
    } else if (route.name === 'home' || route.name === '') {
      patchHome();
    }
  } catch (e) { /* 上传已经完成，刷新失败不打扰 */ }
}

async function processUploadQueue() {
  if (uploadSheet.running) return;
  uploadSheet.running = true;
  const sel = $('#upload-target');
  if (sel) sel.disabled = true;
  const processed = [];
  let needLogin = false;
  const runTarget = uploadSheet.target;
  const runPath = uploadSheet.path || '';
  try {
    for (const item of uploadSheet.queue) {
      if (item.status !== 'waiting') continue;
      try {
        await uploadOne(item, runTarget, runPath);
      } catch (err) {
        if (err && err.code === 'auth_required') { needLogin = true; break; }
      }
      processed.push(item);
    }
  } finally {
    uploadSheet.running = false;
    const selAfter = $('#upload-target');
    if (selAfter) selAfter.disabled = false;
  }
  if (needLogin) {
    closeUploadSheet();
    return;
  }
  if (!processed.length) return;
  const okCount = processed.filter((i) => i.status === 'done').length;
  const dupCount = processed.filter((i) => i.status === 'duplicate').length;
  const errCount = processed.filter((i) => i.status === 'error').length;
  const targetInfo = uploadSheet.targets.find((t) => t.id === runTarget);
  const destLabel = runPath ? baseName(runPath) : (targetInfo ? targetInfo.name : '电脑');
  const parts = [];
  if (okCount) parts.push(`已上传 ${okCount} 个到「${destLabel}」`);
  if (dupCount) parts.push(`${dupCount} 个电脑里已有`);
  if (errCount) parts.push(`${errCount} 个失败`);
  if (parts.length) toast(parts.join('，'));
  await refreshAfterUpload();
  if (!errCount && (okCount || dupCount)) {
    closeUploadSheet();
    uploadSheet.queue = [];
    renderUploadQueue();
  }
}

function ensureMkdirDialog() {
  if (mkdirDialog.el) return mkdirDialog.el;
  const wrap = document.createElement('div');
  wrap.className = 'modal-backdrop';
  wrap.id = 'mkdir-backdrop';
  wrap.hidden = true;
  wrap.innerHTML = `<form class="modal-card" id="mkdir-form" autocomplete="off">
    <h3>新建文件夹</h3>
    <p class="modal-desc">会在当前电脑文件夹里创建，只允许在这里新建，不会改动其他位置。</p>
    <input class="modal-input" id="mkdir-name" type="text" maxlength="60" placeholder="文件夹名" aria-label="文件夹名">
    <p class="form-error" id="mkdir-error" role="alert"></p>
    <div class="modal-actions">
      <button class="ghost-btn" id="mkdir-cancel" type="button">取消</button>
      <button class="primary-btn" id="mkdir-submit" type="submit">创建</button>
    </div>
  </form>`;
  document.body.appendChild(wrap);
  mkdirDialog.el = wrap;
  const input = $('#mkdir-name');
  const errEl = $('#mkdir-error');
  $('#mkdir-cancel').addEventListener('click', closeMkdirDialog);
  wrap.addEventListener('click', (e) => {
    if (e.target === wrap) closeMkdirDialog();
  });
  input.addEventListener('input', () => { errEl.textContent = ''; });
  $('#mkdir-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (mkdirDialog.submitting) return;
    const name = input.value.trim();
    if (!name) {
      errEl.textContent = '请输入文件夹名';
      input.focus();
      return;
    }
    if (/[\\/:*?"<>|]/.test(name)) {
      errEl.textContent = '文件夹名不能包含 \\ / : * ? " < > |';
      input.focus();
      return;
    }
    const folderId = mkdirDialog.folderId;
    const path = mkdirDialog.path;
    const btn = $('#mkdir-submit');
    mkdirDialog.submitting = true;
    if (btn) btn.disabled = true;
    try {
      await api('/api/mkdir', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ folder: folderId, path, name }),
      });
      closeMkdirDialog();
      toast('已新建文件夹');
      await renderBrowse(folderId, path);
    } catch (err) {
      if (err.code === 'auth_required') {
        closeMkdirDialog();
        return;
      }
      errEl.textContent = err.message || '新建失败，请稍后再试';
    } finally {
      mkdirDialog.submitting = false;
      if (btn) btn.disabled = false;
    }
  });
  return wrap;
}

function openMkdirDialog(folderId, path) {
  const el = ensureMkdirDialog();
  mkdirDialog.folderId = folderId || '@root';
  mkdirDialog.path = path || '';
  const input = $('#mkdir-name');
  const errEl = $('#mkdir-error');
  if (input) input.value = '';
  if (errEl) errEl.textContent = '';
  el.hidden = false;
  syncSheetLock();
  setTimeout(() => { if (input) { try { input.focus({ preventScroll: true }); } catch (e) { input.focus(); } } }, 80);
}

function closeMkdirDialog() {
  if (mkdirDialog.el) mkdirDialog.el.hidden = true;
  syncSheetLock();
}

/* ---------- 登录 ---------- */

function loginHtml() {
  const isPin = state.auth.mode === 'pin';
  return `<main class="login-page">
    <div class="login-card" id="login-card">
      <div class="login-logo">${icon('folder')}</div>
      <p class="eyebrow">文件站</p>
      <div class="mode-pill ${ACCESS_MODE}">${icon(ACCESS_MODE === 'lan' ? 'wifi' : 'lock')}<span>${ACCESS_MODE === 'lan' ? '局域网访问' : '公网访问 · HTTPS 加密'}</span></div>
      <h1 class="login-title">输入访问码</h1>
      <p class="login-desc">访问码显示在电脑端的「文件站」窗口里。${isPin ? '' : ''}</p>
      <form class="login-form" id="login-form" autocomplete="off">
        <input class="code-input" id="login-code" type="text" inputmode="${isPin ? 'numeric' : 'text'}" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" maxlength="12" placeholder="访问码" aria-label="访问码">
        <button class="login-submit" id="login-submit" type="submit">进入文件站</button>
        <p class="form-error" id="login-error" role="alert"></p>
      </form>
    </div>
    <p class="login-foot">${ACCESS_MODE === 'lan' ? '当前为局域网访问 · 只在家里 / 办公 Wi-Fi 内可用' : '当前为公网访问 · 通过 Cloudflare HTTPS 加密连接'}</p>
  </main>`;
}

function shake(el) {
  if (!el) return;
  el.classList.remove('shake');
  void el.offsetWidth;
  el.classList.add('shake');
  setTimeout(() => el.classList.remove('shake'), 360);
}

function renderLogin() {
  document.body.classList.remove('viewer-open');
  appEl.innerHTML = loginHtml();
  const form = $('#login-form');
  const input = $('#login-code');
  const errorEl = $('#login-error');
  const btn = $('#login-submit');
  const card = $('#login-card');
  if (!form || !input || !btn) return;
  input.addEventListener('input', () => {
    input.value = input.value.replace(/\s+/g, '');
    if (errorEl) errorEl.textContent = '';
  });
  setTimeout(() => { try { input.focus({ preventScroll: true }); } catch (e) { input.focus(); } }, 160);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const code = input.value.trim();
    if (!code) {
      if (errorEl) errorEl.textContent = '请输入访问码';
      shake(card);
      return;
    }
    btn.disabled = true;
    btn.textContent = '正在验证…';
    try {
      const res = await fetch('/api/login', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (errorEl) errorEl.textContent = data.message || '访问码不对，再试一次';
        shake(card);
        input.select();
        return;
      }
      const st = await api('/api/state');
      applyAuth(st);
      const target = state.pendingHash && state.pendingHash !== '#/login' && !state.pendingHash.startsWith('#/login') ? state.pendingHash : '#/';
      state.pendingHash = null;
      if (location.hash === target) {
        await renderRoute();
      } else if (!location.hash && target === '#/') {
        history.replaceState(null, '', '#/');
        await renderRoute();
      } else {
        location.hash = target;
      }
    } catch (err) {
      if (errorEl) errorEl.textContent = err.message || '连接不上电脑端，请确认文件站还在运行';
      shake(card);
    } finally {
      btn.disabled = false;
      btn.textContent = '进入文件站';
    }
  });
}

async function doLogout() {
  try { await fetch('/api/logout', { method: 'POST', credentials: 'same-origin' }); } catch (e) { /* 本地退出即可 */ }
  closeUploadSheet();
  closeMkdirDialog();
  closeZipDialog();
  uploadSheet.queue = [];
  renderUploadQueue();
  state.auth.authed = false;
  state.folders = [];
  state.allowRoot = false;
  state.uploadTargets = [];
  state.lastList = null;
  state.pendingHash = '#/';
  history.replaceState(null, '', '#/login');
  renderLogin();
  toast('已退出访问');
}

/* ---------- 路由入口与其他 ---------- */

async function renderRoute() {
  const route = parseRoute();
  document.body.classList.remove('viewer-open');
  if (!state.auth.authed) { renderLogin(); return; }
  if (route.name === 'f' && route.segs[1]) {
    await renderBrowse(route.segs[1], route.query.get('p') || '');
    return;
  }
  if (route.name === 'view' && route.segs[1]) {
    renderViewer(route.segs[1], route.query.get('p') || '', route.query.get('from') || '');
    return;
  }
  if (route.name === 'search') {
    renderSearchRoute(route.query);
    return;
  }
  if (route.name === 'login') history.replaceState(null, '', '#/');
  await renderHome();
}

function onHashChange() {
  clearTimeout(state.searchTimer);
  if (state.searchAbort) { state.searchAbort.abort(); state.searchAbort = null; }
  if (!state.auth.authed) { renderLogin(); return; }
  renderRoute();
  window.scrollTo(0, 0);
}

function onGlobalKey(e) {
  if (e.key === 'Escape') {
    if (zipDialog.el && !zipDialog.el.hidden) { closeZipDialog(); return; }
    if (mkdirDialog.el && !mkdirDialog.el.hidden) { closeMkdirDialog(); return; }
    if (uploadSheet.el && !uploadSheet.el.hidden) { closeUploadSheet(); return; }
  }
  const route = parseRoute();
  if (route.name !== 'view') return;
  if (e.key === 'ArrowLeft') {
    if (state.viewer.items.length > 1) { e.preventDefault(); goMedia(-1); }
  } else if (e.key === 'ArrowRight') {
    if (state.viewer.items.length > 1) { e.preventDefault(); goMedia(1); }
  } else if (e.key === 'Escape') {
    const back = state.viewer.backHash || '#/';
    location.hash = back;
  }
}

function onResourceError(e) {
  const img = e.target;
  if (!(img instanceof HTMLImageElement)) return;
  if (img.id === 'viewer-img') return;
  if (!img.classList.contains('thumb-img') || !img.dataset.fallback) return;
  const span = document.createElement('span');
  span.className = 'thumb-fallback';
  span.innerHTML = icon(img.dataset.fallback);
  if (img.parentElement) img.replaceWith(span);
}

function renderFatal(message) {
  appEl.innerHTML = `<main class="login-page">
    <div class="login-card">
      <div class="login-logo">${icon('folder')}</div>
      <h1 class="login-title">连不上文件站</h1>
      <p class="login-desc">${esc(message || (ACCESS_MODE === 'lan'
        ? '请确认电脑端的文件站还在运行，并且手机和电脑在同一个 Wi-Fi 下。'
        : '请确认电脑端的文件站和外网入口还在运行，检查手机网络后再试一次。'))}</p>
      <button class="primary-btn" id="fatal-retry" type="button">重新加载</button>
    </div>
  </main>`;
  const retry = $('#fatal-retry');
  if (retry) retry.addEventListener('click', () => location.reload());
}

async function init() {
  window.addEventListener('hashchange', onHashChange);
  window.addEventListener('keydown', onGlobalKey);
  document.addEventListener('error', onResourceError, true);
  try {
    const data = await api('/api/state');
    applyAuth(data);
    if (!state.auth.authed) {
      const h = location.hash;
      state.pendingHash = h && !h.startsWith('#/login') ? h : '#/';
      if (location.hash && !location.hash.startsWith('#/login')) {
        // 保留深链，登录后回去
      } else {
        history.replaceState(null, '', '#/login');
      }
      renderLogin();
      return;
    }
    if (!location.hash || location.hash.startsWith('#/login')) history.replaceState(null, '', '#/');
    renderRoute();
  } catch (e) {
    renderFatal(e.message);
  }
}

init();