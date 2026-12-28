/* 文件搜索组件：类 Everything 的本机文件名搜索界面。
 *
 * 数据走 /rpc/plugin_action("file_search", "search_*", {...})；
 * 索引在后台线程里建，建的时候底部状态行走进度，建完自动保存到本机配置目录。
 */
(function () {
  const { $, esc, rpc, toast, menu, fmtBytes, confirm } = window.WT;

  const IMAGE_EXTS = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'ico', 'svg', 'avif', 'jfif'];
  const MEDIA_EXTS = ['mp4', 'webm', 'm4v', 'mov', 'mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'opus'];
  const ARCHIVE_EXTS = ['zip', 'tar', 'gz', 'tgz', '7z', 'rar', 'xz', 'bz2', 'cab', 'iso'];
  const APP_EXTS = ['exe', 'lnk', 'msi', 'url', 'bat', 'cmd', 'ps1'];

  const ICON = {
    folder: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"><path d="M1.7 4.3h4.1l1.2 1.6h7.3v6.4a1 1 0 0 1-1 1H2.7a1 1 0 0 1-1-1z"/></svg>',
    file: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"><path d="M3.9 1.8h4.9l3.3 3.3v9H3.9z"/><path d="M8.8 1.8v3.3h3.3"/></svg>',
    image: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"><rect x="2" y="3.2" width="12" height="9.6" rx="1.4"/><circle cx="5.8" cy="6.6" r="1.1"/><path d="M2.6 11.6l3.1-3 2.4 2.3 2-1.9 3.3 3.1"/></svg>',
    media: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25"><circle cx="8" cy="8" r="6.1"/><path d="M6.6 5.4l4.2 2.6-4.2 2.6z" fill="currentColor" stroke="none"/></svg>',
    archive: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"><rect x="2.6" y="2.4" width="10.8" height="11.2" rx="1.3"/><path d="M8 2.4v3.2M6.8 5.6h2.4M6.8 8h2.4M8 8v3.2"/></svg>',
    app: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"><rect x="2.2" y="2.6" width="11.6" height="10.8" rx="1.6"/><path d="M2.2 6h11.6M5.4 10.2h2"/></svg>',
    search: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="7" cy="7" r="4.1"/><path d="M10.2 10.2L13.4 13.4" stroke-linecap="round"/></svg>',
    gear: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"><circle cx="8" cy="8" r="2.2"/><path d="M8 1.9v1.7M8 12.4v1.7M1.9 8h1.7M12.4 8h1.7M3.7 3.7l1.2 1.2M11.1 11.1l1.2 1.2M12.3 3.7l-1.2 1.2M4.9 11.1l-1.2 1.2"/></svg>',
    up: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 12.5V4M4.2 7.6L8 3.8l3.8 3.8"/></svg>',
    down: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3.5V12M4.2 8.4L8 12.2l3.8-3.8"/></svg>',
    close: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8"/></svg>',
  };

  const state = {
    values: {},
    drives: [],
    kind: 'all',
    ext: '',
    scope: '',
    sortBy: 'name',
    sortDesc: false,
    showHidden: false,
    query: '',
    results: [],
    selected: -1,
    highlights: [],
    total: 0,
    truncated: false,
    ms: 0,
    searched: false,
    index: null,
    searching: false,
    seq: 0,
    drawerOpen: false,
  };

  let searchTimer = null;
  let pollTimer = null;
  let saveTimer = null;
  let bound = false;
  let wasBuilding = false;

  /* ------------------------------------------------------------ 小工具 */
  function call(action, payload) {
    return rpc('plugin_action', 'file_search', action, payload || {});
  }

  function fmtNum(value) {
    const n = Number(value || 0);
    return n.toLocaleString('zh-CN');
  }

  function fmtTime(ts) {
    const n = Number(ts || 0);
    if (!n) return '';
    const date = new Date(n * 1000);
    const now = new Date();
    const pad = value => String(value).padStart(2, '0');
    if (date.getFullYear() !== now.getFullYear()) {
      return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate());
    }
    return pad(date.getMonth() + 1) + '-' + pad(date.getDate()) + ' ' +
      pad(date.getHours()) + ':' + pad(date.getMinutes());
  }

  function fmtAgo(ts) {
    const n = Number(ts || 0);
    if (!n) return '还没索引过';
    const diff = Math.max(0, Math.floor(Date.now() / 1000 - n));
    if (diff < 60) return '刚刚更新';
    if (diff < 3600) return Math.floor(diff / 60) + ' 分钟前更新';
    if (diff < 86400) return Math.floor(diff / 3600) + ' 小时前更新';
    return fmtTime(n) + ' 更新';
  }

  function extOf(entry) {
    return (entry && entry.ext) || '';
  }

  function iconFor(entry) {
    if (entry.dir) return { key: 'folder', svg: ICON.folder };
    const ext = extOf(entry);
    if (IMAGE_EXTS.includes(ext)) return { key: 'image', svg: ICON.image };
    if (MEDIA_EXTS.includes(ext)) return { key: 'media', svg: ICON.media };
    if (ARCHIVE_EXTS.includes(ext)) return { key: 'archive', svg: ICON.archive };
    if (APP_EXTS.includes(ext)) return { key: 'app', svg: ICON.app };
    return { key: 'text', svg: ICON.file };
  }

  function escapeRegExp(text) {
    return String(text).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  /* 把命中的词包成 <mark>，其余部分照常转义 */
  function marked(text, words) {
    const raw = String(text || '');
    const list = (words || []).filter(item => item && item.length).slice().sort((a, b) => b.length - a.length);
    if (!list.length) return esc(raw);
    let regex;
    try {
      regex = new RegExp(list.map(escapeRegExp).join('|'), 'ig');
    } catch (err) {
      return esc(raw);
    }
    let out = '';
    let last = 0;
    raw.replace(regex, (match, offset) => {
      out += esc(raw.slice(last, offset)) + '<mark>' + esc(match) + '</mark>';
      last = offset + match.length;
      return match;
    });
    out += esc(raw.slice(last));
    return out;
  }

  function currentRow(index) {
    return state.results[index] || null;
  }

  function closeMenu() {
    document.querySelectorAll('.ctx-menu').forEach(node => node.remove());
  }

  /* ------------------------------------------------------------ 骨架 */
  function buildShell() {
    $('#fs').innerHTML = `
      <div class="fs-top">
        <div class="fs-searchbar">
          <span class="fs-search-ic">${ICON.search}</span>
          <input class="fs-input" id="fs-input" spellcheck="false" autocomplete="off"
            placeholder="搜文件名或路径，空格分隔多个词；支持 *.pdf、ext:pdf、path:目录">
          <button class="fs-x" id="fs-clear" title="清空（Esc）" hidden>${ICON.close}</button>
          <button class="fs-icbtn" id="fs-setbtn" title="索引设置">${ICON.gear}</button>
        </div>
        <div class="fs-filters">
          <div class="fs-seg" id="fs-kind">
            <button type="button" data-kind="all">全部</button>
            <button type="button" data-kind="file">文件</button>
            <button type="button" data-kind="dir">文件夹</button>
          </div>
          <input class="fs-ext" id="fs-ext" placeholder="扩展名" spellcheck="false" autocomplete="off" title="只留这个扩展名，比如 pdf">
          <select class="fs-select" id="fs-scope" title="搜索范围"></select>
          <select class="fs-select" id="fs-sort" title="排序方式">
            <option value="name">按名称</option>
            <option value="path">按路径</option>
            <option value="size">按大小</option>
            <option value="mtime">按修改时间</option>
          </select>
          <button class="fs-icbtn sq" id="fs-dir" title="切换正序 / 倒序"></button>
          <button class="fs-chip" id="fs-hidden" title="是否连同隐藏文件和系统文件一起搜">显示隐藏</button>
        </div>
      </div>
      <div class="fs-panel">
        <div class="fs-head">
          <span>名称</span><span class="fs-h-loc">所在位置</span><span data-sort="size">大小</span><span data-sort="mtime">修改时间</span>
        </div>
        <div class="fs-list" id="fs-list" tabindex="0"></div>
      </div>
      <div class="fs-foot">
        <span class="fs-stat" id="fs-stat">输入关键词开始搜索</span>
        <span class="fs-index" id="fs-index">正在读索引状态…</span>
      </div>
      <div class="fs-mask" id="fs-mask" hidden></div>
      <aside class="fs-drawer" id="fs-drawer" hidden>
        <div class="fs-drawer-head">
          <span>索引设置</span>
          <button class="fs-mini" id="fs-drawer-close">完成</button>
        </div>
        <div class="fs-drawer-body" id="fs-drawer-body"></div>
      </aside>`;

    $('#fs-input').addEventListener('input', event => {
      state.query = event.target.value;
      $('#fs-clear').hidden = !state.query;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(runSearch, 160);
    });
    $('#fs-input').addEventListener('keydown', event => {
      if (event.key === 'Enter') {
        clearTimeout(searchTimer);
        runSearch();
      } else if (event.key === 'Escape') {
        if (state.query) {
          event.stopPropagation();
          clearQuery();
        } else if (state.drawerOpen) {
          event.stopPropagation();
          toggleDrawer(false);
        }
      } else if (event.key === 'ArrowDown') {
        event.preventDefault();
        moveSelection(1);
      }
    });
    $('#fs-clear').addEventListener('click', () => {
      clearQuery();
      $('#fs-input').focus();
    });
    $('#fs-setbtn').addEventListener('click', () => toggleDrawer(!state.drawerOpen));
    $('#fs-kind').addEventListener('click', event => {
      const btn = event.target.closest('[data-kind]');
      if (!btn) return;
      state.kind = btn.dataset.kind;
      renderFilters();
      persist({ kind: state.kind });
      runSearch();
    });
    $('#fs-ext').addEventListener('input', event => {
      state.ext = event.target.value.trim().replace(/^\.+/, '');
      clearTimeout(searchTimer);
      searchTimer = setTimeout(runSearch, 220);
    });
    $('#fs-scope').addEventListener('change', event => {
      state.scope = event.target.value;
      runSearch();
    });
    $('#fs-sort').addEventListener('change', event => {
      state.sortBy = event.target.value;
      persist({ sortBy: state.sortBy });
      runSearch();
    });
    $('#fs-dir').addEventListener('click', () => {
      state.sortDesc = !state.sortDesc;
      renderFilters();
      persist({ sortDesc: state.sortDesc });
      runSearch();
    });
    $('#fs-hidden').addEventListener('click', () => {
      state.showHidden = !state.showHidden;
      renderFilters();
      persist({ includeHidden: state.showHidden });
      runSearch();
    });
    $('#fs-list').addEventListener('click', event => {
      const row = event.target.closest('.fs-row');
      if (!row) return;
      selectRow(Number(row.dataset.i), false);
    });
    $('#fs-list').addEventListener('dblclick', event => {
      const row = event.target.closest('.fs-row');
      if (!row) return;
      const item = currentRow(Number(row.dataset.i));
      if (item) openItem(item);
    });
    $('#fs-list').addEventListener('contextmenu', event => {
      const row = event.target.closest('.fs-row');
      if (!row) return;
      event.preventDefault();
      const index = Number(row.dataset.i);
      selectRow(index, false);
      const item = currentRow(index);
      if (!item) return;
      menu(event.clientX, event.clientY, [
        [item.dir ? '打开文件夹' : '打开', () => openItem(item)],
        ['在资源管理器中显示', () => revealItem(item)],
        ['复制路径', () => copyItem(item)],
      ]);
    });
    $('#fs-list').addEventListener('scroll', closeMenu);
    $('#fs-mask').addEventListener('click', () => toggleDrawer(false));
    $('#fs-drawer-close').addEventListener('click', () => toggleDrawer(false));
  }

  function clearQuery() {
    state.query = '';
    const input = $('#fs-input');
    if (input) input.value = '';
    const clear = $('#fs-clear');
    if (clear) clear.hidden = true;
    clearTimeout(searchTimer);
    runSearch();
  }

  /* ------------------------------------------------------------ 过滤器 */
  function renderFilters() {
    const list = document.querySelectorAll('#fs-kind [data-kind]');
    list.forEach(node => node.classList.toggle('on', node.dataset.kind === state.kind));
    const ext = $('#fs-ext');
    if (ext && document.activeElement !== ext) ext.value = state.ext;
    const scope = $('#fs-scope');
    if (scope) {
      const options = ['<option value="">全部固定盘</option>'];
      state.drives.forEach(drive => {
        const name = drive.letter + (drive.label ? ' ' + drive.label : '');
        options.push(`<option value="${esc(drive.path)}">${esc(name)}</option>`);
      });
      scope.innerHTML = options.join('');
      if (state.scope && !state.drives.some(drive => drive.path === state.scope)) state.scope = '';
      scope.value = state.scope;
    }
    const sort = $('#fs-sort');
    if (sort) sort.value = state.sortBy;
    const dir = $('#fs-dir');
    if (dir) {
      dir.innerHTML = state.sortDesc ? ICON.down : ICON.up;
      dir.title = state.sortDesc ? '当前倒序，点一下改成正序' : '当前正序，点一下改成倒序';
    }
    const hidden = $('#fs-hidden');
    if (hidden) hidden.classList.toggle('on', state.showHidden);
  }

  function persist(patch, delay) {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      call('search_save', patch).then(data => {
        if (data && data.search) applyIndexState(data.search);
      }).catch(() => {});
    }, delay == null ? 400 : delay);
  }

  /* ------------------------------------------------------------ 搜索与结果 */
  async function runSearch() {
    const raw = (state.query || '').trim();
    if (!raw) {
      state.results = [];
      state.selected = -1;
      state.searched = false;
      state.total = 0;
      renderList();
      $('#fs-stat').textContent = '输入关键词开始搜索';
      return;
    }
    state.seq += 1;
    const seq = state.seq;
    state.searching = true;
    let data;
    try {
      data = await call('search_query', {
        query: raw,
        kind: state.kind,
        ext: state.ext,
        scope: state.scope,
        sortBy: state.sortBy,
        sortDesc: state.sortDesc,
        showHidden: state.showHidden,
      });
    } catch (err) {
      if (seq !== state.seq) return;
      state.searching = false;
      toast('搜索失败：' + (err.message || err), true);
      return;
    }
    if (seq !== state.seq) return;
    state.searching = false;
    if (!data || !data.ok) {
      toast((data && data.reason) || '搜索失败', true);
      return;
    }
    state.results = data.results || [];
    state.highlights = data.highlights || [];
    state.total = data.total || 0;
    state.truncated = !!data.truncated;
    state.ms = data.ms || 0;
    state.searched = true;
    state.selected = state.results.length ? 0 : -1;
    renderList();
    let text = state.results.length
      ? `找到 ${fmtNum(state.total)} 条，显示前 ${state.results.length} 条 · ${state.ms} ms`
      : `没有匹配的结果 · ${state.ms} ms`;
    if (state.truncated) text += ' · 命中太多，只取了前 5000 条再排序';
    $('#fs-stat').textContent = text;
  }

  function renderList() {
    const box = $('#fs-list');
    if (!box) return;
    if (!state.searched) {
      box.innerHTML = `
        <div class="fs-empty">
          <div class="fs-empty-title">打几个字就开始翻</div>
          <div class="fs-tips">
            <span>空格分隔多个词，全部命中才出现</span>
            <span><code>*.pdf</code> 通配符，<code>ext:pdf</code> 只看扩展名，<code>path:downloads</code> 限定目录</span>
            <span>回车打开 · Ctrl+Enter 在资源管理器中显示 · 右键复制路径</span>
          </div>
        </div>`;
      return;
    }
    if (!state.results.length) {
      box.innerHTML = `<div class="fs-empty"><div class="fs-empty-title">没有匹配的结果</div>
        <div class="fs-tips"><span>换个短一点的词，或者检查一下索引范围里有没有这个盘</span></div></div>`;
      return;
    }
    const rows = state.results.map((item, index) => {
      const ic = iconFor(item);
      const size = item.dir ? '—' : fmtBytes(item.size);
      return `
        <div class="fs-row${index === state.selected ? ' on' : ''}" data-i="${index}">
          <span class="fs-name">
            <span class="fs-ic fs-ic-${ic.key}">${ic.svg}</span>
            <span class="fs-nm">${marked(item.name, state.highlights)}</span>
          </span>
          <span class="fs-loc">${marked(item.parent, state.highlights)}</span>
          <span class="fs-size">${esc(size)}</span>
          <span class="fs-time">${esc(fmtTime(item.mtime))}</span>
        </div>`;
    }).join('');
    box.innerHTML = rows;
  }

  function selectRow(index, scroll) {
    if (index < 0 || index >= state.results.length) return;
    state.selected = index;
    document.querySelectorAll('#fs-list .fs-row').forEach(row => {
      row.classList.toggle('on', Number(row.dataset.i) === index);
    });
    if (scroll !== false) {
      const row = document.querySelector(`#fs-list .fs-row[data-i="${index}"]`);
      if (row && row.scrollIntoView) row.scrollIntoView({ block: 'nearest' });
    }
  }

  function moveSelection(step) {
    if (!state.results.length) return;
    let next = state.selected + step;
    if (next < 0) next = 0;
    if (next >= state.results.length) next = state.results.length - 1;
    selectRow(next, true);
  }

  async function openItem(item) {
    try {
      const data = await call('search_open', { path: item.path });
      if (data && !data.ok) toast(data.reason || '打不开', true);
    } catch (err) {
      toast('打开失败：' + (err.message || err), true);
    }
  }

  async function revealItem(item) {
    try {
      const data = await call('search_reveal', { path: item.path });
      if (data && !data.ok) toast(data.reason || '定位失败', true);
    } catch (err) {
      toast('定位失败：' + (err.message || err), true);
    }
  }

  async function copyItem(item) {
    try {
      const data = await call('search_copy', { path: item.path });
      toast(data && data.ok ? '路径已复制' : (data && data.reason) || '复制失败', !(data && data.ok));
    } catch (err) {
      toast('复制失败：' + (err.message || err), true);
    }
  }

  /* ------------------------------------------------------------ 索引状态 */
  function applyIndexState(index) {
    if (!index) return;
    state.index = index;
    if (Array.isArray(index.drives)) state.drives = index.drives;
    const becameReady = wasBuilding && !index.building && index.ready;
    wasBuilding = !!index.building;
    renderIndexLine();
    if (state.drawerOpen) renderDrawer();
    if (becameReady && (state.query || '').trim()) runSearch();
    clearTimeout(pollTimer);
    if (index.building) {
      pollTimer = setTimeout(loadState, 800);
    }
  }

  function renderIndexLine() {
    const node = $('#fs-index');
    if (!node) return;
    const index = state.index;
    if (!index) return;
    const progress = index.progress || {};
    node.classList.remove('warn');
    if (index.building) {
      const drive = progress.drive || '固定盘';
      const entries = progress.entries != null ? progress.entries : index.entries;
      node.textContent = `正在扫描 ${drive} · 已索引 ${fmtNum(entries)} 项`;
      return;
    }
    if (index.lastError) {
      node.classList.add('warn');
      node.textContent = '索引出错：' + index.lastError;
      return;
    }
    if (!index.ready) {
      node.textContent = '索引还没开始';
      return;
    }
    if (!index.entries) {
      node.classList.add('warn');
      node.textContent = '索引是空的 · 打开设置检查一下搜索范围';
      return;
    }
    let text = `已索引 ${fmtNum(index.entries)} 项 · ${fmtAgo(index.updatedAt)}`;
    if (index.watchErrors && index.watchErrors.length) text += ' · 部分盘无法实时监听';
    node.textContent = text;
    node.title = (index.watchErrors || []).join('\n') || `缓存：${index.cachePath || ''}`;
  }

  async function loadState() {
    let data;
    try {
      data = await call('search_state', {});
    } catch (err) {
      return;
    }
    if (!data || !data.ok || !data.search) return;
    applyIndexState(data.search);
  }

  async function rebuildIndex() {
    const ok = await confirm({
      title: '重建索引',
      body: '会清空现有索引并重新扫描选中的固定盘。盘里文件多的话要等一会儿，期间照样能搜已经扫到的部分。',
      ok: '开始重建',
    });
    if (!ok) return;
    try {
      const data = await call('search_rebuild', {});
      if (data && data.ok) {
        toast(data.reason || '已开始重建索引');
        if (data.search) applyIndexState(data.search);
      } else {
        toast((data && data.reason) || '重建失败', true);
      }
    } catch (err) {
      toast('重建失败：' + (err.message || err), true);
    }
  }

  /* ------------------------------------------------------------ 设置抽屉 */
  function toggleDrawer(open) {
    state.drawerOpen = !!open;
    const drawer = $('#fs-drawer');
    const mask = $('#fs-mask');
    if (drawer) drawer.hidden = !state.drawerOpen;
    if (mask) mask.hidden = !state.drawerOpen;
    if (state.drawerOpen) renderDrawer();
  }

  async function saveSearch(patch, successText) {
    let data;
    try {
      data = await call('search_save', patch);
    } catch (err) {
      toast('保存失败：' + (err.message || err), true);
      return;
    }
    if (!data || !data.ok) {
      toast((data && data.reason) || '保存失败', true);
      return;
    }
    if (data.values) {
      state.values = data.values;
      state.drives = state.drives.map(drive => Object.assign({}, drive, {
        selected: (data.values.drives || []).some(item => item.toLowerCase() === drive.path.toLowerCase()),
      }));
    }
    if (data.search) applyIndexState(data.search);
    if (successText) toast(successText);
  }

  function renderDrawer() {
    const body = $('#fs-drawer-body');
    if (!body) return;
    const values = state.values || {};
    const index = state.index || {};
    const drives = state.drives || [];
    const excludes = values.excludeDirs || [];
    const driveRows = drives.map(drive => {
      const checked = values.drives && values.drives.length
        ? values.drives.some(item => item.toLowerCase() === drive.path.toLowerCase())
        : true;
      const usage = drive.total
        ? `${fmtBytes(drive.free)} 可用 / ${fmtBytes(drive.total)}`
        : '';
      return `
        <label class="fs-driverow">
          <input type="checkbox" data-drive="${esc(drive.path)}" ${checked ? 'checked' : ''}>
          <span class="fs-drivename">${esc(drive.letter)}${drive.label ? ' ' + esc(drive.label) : ''}</span>
          <span class="fs-drivemeta">${esc(usage)}</span>
        </label>`;
    }).join('') || '<div class="fs-drawer-empty">没找到固定盘</div>';
    const excludeRows = excludes.map((path, idx) => `
      <div class="fs-exrow">
        <span class="fs-expath" title="${esc(path)}">${esc(path)}</span>
        <button class="fs-mini ghost" data-ex="${idx}">移除</button>
      </div>`).join('') || '<div class="fs-drawer-empty">没有额外排除的目录</div>';
    const progress = index.progress || {};
    const infoLines = [];
    if (index.building) {
      infoLines.push(`正在扫描 ${progress.drive || '固定盘'}（第 ${(progress.done || 0) + 1} / ${progress.total || 1} 个盘）`);
    } else if (index.ready) {
      infoLines.push(`已索引 ${fmtNum(index.entries)} 项（文件 ${fmtNum(index.files)} · 文件夹 ${fmtNum(index.dirs)}）`);
      infoLines.push(`${fmtAgo(index.updatedAt)} · 实时监听 ${fmtNum(index.watchers)} 个盘`);
    } else {
      infoLines.push('索引还没开始');
    }
    if (index.cacheSize) infoLines.push(`缓存占用 ${fmtBytes(index.cacheSize)}`);
    (index.watchErrors || []).forEach(line => infoLines.push(line));
    if (index.lastError) infoLines.push('错误：' + index.lastError);
    body.innerHTML = `
      <div class="fs-dsection">
        <div class="fs-dtitle">要索引的盘</div>
        <div class="fs-dhint">默认只索引系统盘；勾选更多盘会按文件数量成倍占用内存，超过 300 万条会停下并提示缩小范围。新插的移动硬盘不会被自动扫。</div>
        <div class="fs-drives">${driveRows}</div>
      </div>
      <div class="fs-dsection">
        <div class="fs-dtitle">排除目录</div>
        <div class="fs-dhint">整棵子树不进索引。回收站、System Volume Information、Windows\\WinSxS 已经默认跳过。</div>
        <div class="fs-excludes">${excludeRows}</div>
        <button class="fs-mini" id="fs-ex-add">添加排除目录…</button>
      </div>
      <div class="fs-dsection">
        <div class="fs-dtitle">索引状态</div>
        <div class="fs-dinfo">${infoLines.map(line => `<div>${esc(line)}</div>`).join('')}</div>
        <div class="fs-dinfo dim" title="${esc(index.cachePath || '')}">缓存位置：${esc(index.cachePath || '—')}</div>
        <div class="fs-cache-actions">
          <button class="fs-mini" id="fs-cache-pick">更改目录…</button>
          <button class="fs-mini" id="fs-cache-reset">恢复默认</button>
          <button class="fs-mini" id="fs-cache-open">打开目录</button>
        </div>
        <button class="fs-mini" id="fs-rebuild">重建索引</button>
      </div>`;

    body.querySelectorAll('input[data-drive]').forEach(node => {
      node.addEventListener('change', () => {
        const picked = [];
        body.querySelectorAll('input[data-drive]').forEach(box => {
          if (box.checked) picked.push(box.dataset.drive);
        });
        if (!picked.length) {
          node.checked = true;
          toast('至少留一个盘', true);
          return;
        }
        const allOn = picked.length === drives.length;
        const value = picked;
        state.values.drives = value;
        drives.forEach(drive => {
          drive.selected = picked.includes(drive.path);
        });
        saveSearch({ drives: value }, allOn ? '搜索范围改成全部固定盘，正在重建索引' : '搜索范围已更新，正在重建索引');
      });
    });
    body.querySelectorAll('[data-ex]').forEach(node => {
      node.addEventListener('click', () => {
        const idx = Number(node.dataset.ex);
        const next = excludes.slice();
        next.splice(idx, 1);
        state.values.excludeDirs = next;
        saveSearch({ excludeDirs: next }, '已移除排除目录，正在重建索引');
      });
    });
    const addBtn = $('#fs-ex-add');
    if (addBtn) {
      addBtn.addEventListener('click', async () => {
        let picked;
        try {
          picked = await call('search_pick', {});
        } catch (err) {
          toast('选择目录失败：' + (err.message || err), true);
          return;
        }
        if (!picked || !picked.ok) return;
        const path = picked.path || '';
        if (!path) return;
        if (excludes.some(item => item.toLowerCase() === path.toLowerCase())) {
          toast('这个目录已经在排除列表里了');
          return;
        }
        const next = excludes.concat([path]);
        state.values.excludeDirs = next;
        saveSearch({ excludeDirs: next }, '已添加排除目录，正在重建索引');
      });
    }
    const cachePick = $('#fs-cache-pick');
    if (cachePick) {
      cachePick.addEventListener('click', async () => {
        try {
          const data = await call('search_cache_pick', {});
          if (!data || !data.ok) {
            toast((data && data.reason) || '更改缓存目录失败', true);
            return;
          }
          if (data.canceled) return;
          if (data.search) applyIndexState(data.search);
          toast(data.message || '缓存目录已更新');
        } catch (err) {
          toast('更改缓存目录失败：' + (err.message || err), true);
        }
      });
    }
    const cacheReset = $('#fs-cache-reset');
    if (cacheReset) {
      cacheReset.addEventListener('click', async () => {
        try {
          const data = await call('search_cache_reset', {});
          if (!data || !data.ok) {
            toast((data && data.reason) || '恢复默认失败', true);
            return;
          }
          if (data.search) applyIndexState(data.search);
          toast(data.message || '已恢复默认缓存目录');
        } catch (err) {
          toast('恢复默认失败：' + (err.message || err), true);
        }
      });
    }
    const cacheOpen = $('#fs-cache-open');
    if (cacheOpen) {
      cacheOpen.addEventListener('click', async () => {
        try {
          const data = await call('search_cache_open', {});
          if (data && !data.ok) toast(data.reason || '打开失败', true);
        } catch (err) {
          toast('打开失败：' + (err.message || err), true);
        }
      });
    }
    const rebuildBtn = $('#fs-rebuild');
    if (rebuildBtn) rebuildBtn.addEventListener('click', rebuildIndex);
  }

  /* ------------------------------------------------------------ 键盘与全局监听 */
  function typingInInput(event) {
    const target = event.target;
    if (!target) return false;
    if (target.id === 'fs-input' || target.id === 'fs-ext') return true;
    return /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName);
  }

  function onGlobalKey(event) {
    if (!$('#fs') || !$('#widget-detail') || $('#widget-detail').hidden) return;
    if (typingInInput(event)) return;
    if (event.key === 'ArrowDown') { event.preventDefault(); moveSelection(1); return; }
    if (event.key === 'ArrowUp') { event.preventDefault(); moveSelection(-1); return; }
    if (event.key === 'Enter') {
      const item = currentRow(state.selected);
      if (!item) return;
      event.preventDefault();
      if (event.ctrlKey) revealItem(item);
      else openItem(item);
      return;
    }
    if (event.key === 'F3' || ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'f')) {
      event.preventDefault();
      const input = $('#fs-input');
      if (input) { input.focus(); input.select(); }
    }
  }

  function bindOnce() {
    if (bound) return;
    bound = true;
    document.addEventListener('keydown', onGlobalKey);
  }

  /* ------------------------------------------------------------ 入口 */
  async function open(data) {
    bindOnce();
    clearTimeout(pollTimer);
    clearTimeout(searchTimer);
    clearTimeout(saveTimer);
    const values = data.values || {};
    state.values = {
      drives: values.drives || [],
      excludeDirs: values.excludeDirs || [],
      includeHidden: !!values.includeHidden,
    };
    state.kind = values.kind || 'all';
    state.ext = '';
    state.scope = '';
    state.sortBy = values.sortBy || 'name';
    state.sortDesc = !!values.sortDesc;
    state.showHidden = !!values.includeHidden;
    state.query = '';
    state.results = [];
    state.selected = -1;
    state.searched = false;
    state.index = null;
    state.searching = false;
    state.seq += 1;
    state.drawerOpen = false;
    wasBuilding = false;

    buildShell();
    const initial = data.search || {};
    if (Array.isArray(initial.drives)) state.drives = initial.drives;
    renderFilters();
    if (initial.ok) applyIndexState(initial);
    else renderIndexLine();
    const input = $('#fs-input');
    if (input) setTimeout(() => input.focus(), 60);
    loadState();
  }

  async function refresh() {
    await loadState();
    if ((state.query || '').trim()) await runSearch();
  }

  window.WTSearch = { open, refresh };
})();