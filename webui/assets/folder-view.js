/* 文件夹组件：多标签翻本机目录，常用位置与书签钉在左边，右边现看文件内容。
 *
 * 数据全走 /rpc/plugin_action("folder", "folder_*", {...})；
 * 图片 / PDF / 音视频由外壳的 /folder_raw 按原文件流出来（URL 里带一次性令牌）。
 * 这一版只读：不删、不移、不改名，只多一个「新建文件夹」。
 */
(function () {
  const { $, esc, rpc, toast, menu, fmtBytes } = window.WT;

  const IMAGE_EXTS = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'ico', 'svg', 'avif', 'jfif'];
  const MEDIA_EXTS = ['mp4', 'webm', 'm4v', 'mov', 'mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'opus'];
  const ARCHIVE_EXTS = ['zip', 'tar', 'gz', 'tgz', '7z', 'rar', 'xz', 'bz2', 'cab', 'iso'];
  const TEXT_EXTS = ['txt', 'md', 'markdown', 'log', 'csv', 'tsv', 'json', 'jsonc', 'yml', 'yaml',
    'xml', 'ini', 'conf', 'cfg', 'toml', 'properties', 'py', 'pyw', 'js', 'mjs', 'cjs', 'ts',
    'jsx', 'tsx', 'vue', 'svelte', 'html', 'htm', 'css', 'scss', 'less', 'sass', 'bat', 'cmd',
    'ps1', 'psm1', 'sh', 'bash', 'c', 'h', 'cpp', 'hpp', 'cs', 'java', 'kt', 'go', 'rs', 'php',
    'rb', 'sql', 'lua', 'swift', 'dart', 'reg', 'nsi', 'iss', 'ahk', 'vbs', 'gradle', 'cmake'];

  const ICON = {
    folder: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"><path d="M1.7 4.3h4.1l1.2 1.6h7.3v6.4a1 1 0 0 1-1 1H2.7a1 1 0 0 1-1-1z"/></svg>',
    file: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"><path d="M3.9 1.8h4.9l3.3 3.3v9H3.9z"/><path d="M8.8 1.8v3.3h3.3"/></svg>',
    image: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"><rect x="2" y="3.2" width="12" height="9.6" rx="1.4"/><circle cx="5.8" cy="6.6" r="1.1"/><path d="M2.6 11.6l3.1-3 2.4 2.3 2-1.9 3.3 3.1"/></svg>',
    media: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25"><circle cx="8" cy="8" r="6.1"/><path d="M6.6 5.4l4.2 2.6-4.2 2.6z" fill="currentColor" stroke="none"/></svg>',
    archive: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"><rect x="2.6" y="2.4" width="10.8" height="11.2" rx="1.3"/><path d="M8 2.4v3.2M6.8 5.6h2.4M6.8 8h2.4M8 8v3.2"/></svg>',
    app: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"><rect x="2.2" y="2.6" width="11.6" height="10.8" rx="1.6"/><path d="M2.2 6h11.6M5.4 10.2h2"/></svg>',
    back: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M10 3.5L5.5 8l4.5 4.5"/></svg>',
    fwd: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3.5L10.5 8 6 12.5"/></svg>',
    up: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 12.5V4M4 7.5L8 3.5l4 4"/></svg>',
    search: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="7" cy="7" r="4.1"/><path d="M10.2 10.2L13.4 13.4" stroke-linecap="round"/></svg>',
    panel: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="2" y="3" width="12" height="10" rx="1.4"/><path d="M10 3v10"/></svg>',
    refresh: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><path d="M13 8a5 5 0 1 1-1.6-3.7"/><path d="M13 2.6V5.2h-2.6"/></svg>',
  };

  const state = {
    data: null,
    token: '',
    drives: [],
    places: [],
    bookmarks: [],
    tabs: [],
    active: 0,
    entries: [],
    filter: '',
    selected: '',
    sortBy: 'name',
    sortDesc: false,
    previewOpen: true,
    showHidden: false,
    listPath: '',
    truncated: false,
    total: 0,
    totalSize: 0,
    previewSeq: 0,
    previewPath: '',
  };

  let mounted = false;
  let saveTimer = null;

  /* ------------------------------------------------------------ 小工具 */
  function call(action, payload) {
    return rpc('plugin_action', 'folder', action, payload || {});
  }

  function baseName(path) {
    if (!path) return '';
    const clean = String(path).replace(/[\\/]+$/, '');
    const parts = clean.split(/[\\/]/);
    return parts[parts.length - 1] || clean;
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

  function extOf(entry) {
    return (entry && entry.ext) || '';
  }

  function iconFor(entry) {
    if (entry.dir) return { key: 'folder', svg: ICON.folder };
    const ext = extOf(entry);
    if (IMAGE_EXTS.includes(ext)) return { key: 'image', svg: ICON.image };
    if (MEDIA_EXTS.includes(ext)) return { key: 'media', svg: ICON.media };
    if (ARCHIVE_EXTS.includes(ext)) return { key: 'archive', svg: ICON.archive };
    if (ext === 'exe' || ext === 'lnk' || ext === 'msi' || ext === 'url') {
      return { key: 'app', svg: ICON.app };
    }
    if (TEXT_EXTS.includes(ext)) return { key: 'text', svg: ICON.file };
    return { key: 'file', svg: ICON.file };
  }

  function tab() {
    return state.tabs[state.active] || null;
  }

  function save(delay) {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      call('folder_save', {
        bookmarks: state.bookmarks,
        tabs: state.tabs.map(item => item.path),
        activeTab: state.active,
        previewOpen: state.previewOpen,
        sortBy: state.sortBy,
        sortDesc: state.sortDesc,
        showHidden: state.showHidden,
      }).catch(() => { /* 现场没存上不影响这一轮浏览 */ });
    }, delay == null ? 500 : delay);
  }

  function savePlaces() {
    call('folder_save', {
      places: state.places.map(item => ({ name: item.name, path: item.path })),
    }).catch(() => {});
  }

  /* ------------------------------------------------------------ 骨架 */
  function buildShell() {
    $('#fm').innerHTML = `
      <aside class="fm-side">
        <div class="fm-side-body" id="fm-side-body"></div>
        <div class="fm-side-foot">
          <button class="fm-mini-btn" id="fm-addplace" title="把任意文件夹钉到左边">添加位置</button>
        </div>
      </aside>

      <section class="fm-main">
        <div class="fm-tabs" id="fm-tabs"></div>
        <div class="fm-bar">
          <button class="fm-ico" data-nav="back" title="后退（Alt+←）">${ICON.back}</button>
          <button class="fm-ico" data-nav="fwd" title="前进（Alt+→）">${ICON.fwd}</button>
          <button class="fm-ico" data-nav="up" title="上一级（Backspace）">${ICON.up}</button>
          <div class="fm-path" id="fm-path"></div>
          <label class="fm-search-wrap" title="只在当前文件夹里筛">
            ${ICON.search}
            <input class="fm-search" id="fm-search" placeholder="筛选" spellcheck="false">
          </label>
          <button class="fm-ico" id="fm-pv-toggle" title="预览栏">${ICON.panel}</button>
        </div>
        <div class="fm-newbox" id="fm-newbox" hidden>
          <input class="fm-input" id="fm-newinput" placeholder="新文件夹的名字，回车确认" spellcheck="false">
          <button class="fm-mini-btn" id="fm-newok">建</button>
          <button class="fm-mini-btn ghost" id="fm-newcancel">取消</button>
        </div>
        <div class="fm-head">
          <span></span>
          <span class="fm-sort" data-sort="name">名称</span>
          <span class="fm-sort" data-sort="mtime">修改时间</span>
          <span class="fm-sort" data-sort="size">大小</span>
        </div>
        <div class="fm-list" id="fm-list" tabindex="0"></div>
        <div class="fm-foot" id="fm-foot"></div>
      </section>

      <aside class="fm-preview" id="fm-pv">
        <div class="fm-pv-head">
          <span class="fm-pv-title" id="fm-pv-name">预览</span>
          <button class="fm-mini-btn" id="fm-pv-open" disabled>系统打开</button>
        </div>
        <div class="fm-pv-body" id="fm-pv-body">
          <div class="fm-empty">点列表里的文件，这里直接看内容<br>双击文件夹进去，双击文件交给系统打开</div>
        </div>
      </aside>`;

    $('#fm').classList.toggle('no-pv', !state.previewOpen);
    $('#fm-pv-toggle').classList.toggle('on', state.previewOpen);

    $('#fm-tabs').addEventListener('click', onTabsClick);
    $('#fm-side-body').addEventListener('click', onSideClick);
    $('#fm-side-body').addEventListener('contextmenu', onSideMenu);
    $('#fm-path').addEventListener('click', onPathClick);
    $('#fm-path').addEventListener('dblclick', () => editPath(true));
    $('#fm-list').addEventListener('click', onListClick);
    $('#fm-list').addEventListener('dblclick', onListDouble);
    $('#fm-list').addEventListener('contextmenu', onListMenu);
    $('#fm-list').addEventListener('scroll', () => closeMenu());
    $('#fm-search').addEventListener('input', event => {
      state.filter = event.target.value.trim();
      renderList();
    });
    $('#fm-search').addEventListener('keydown', event => {
      if (event.key === 'Escape') { event.target.value = ''; state.filter = ''; renderList(); }
    });
    document.querySelectorAll('#fm .fm-sort').forEach(node => {
      node.addEventListener('click', () => {
        const key = node.dataset.sort;
        if (state.sortBy === key) state.sortDesc = !state.sortDesc;
        else { state.sortBy = key; state.sortDesc = false; }
        navigate(state.listPath, { push: false });
      });
    });
    document.querySelectorAll('#fm [data-nav]').forEach(node => {
      node.addEventListener('click', () => go(node.dataset.nav));
    });
    $('#fm-pv-toggle').addEventListener('click', () => {
      state.previewOpen = !state.previewOpen;
      $('#fm').classList.toggle('no-pv', !state.previewOpen);
      $('#fm-pv-toggle').classList.toggle('on', state.previewOpen);
      save(0);
    });
    $('#fm-pv-open').addEventListener('click', () => {
      if (state.previewPath) openEntry({ path: state.previewPath, dir: false });
    });
    $('#fm-addplace').addEventListener('click', addPlace);
    /* 窗口变窄后路径条只会重新截断，尾巴得再贴回右边一次 */
    window.addEventListener('resize', () => {
      const box = $('#fm-crumbs');
      if (box) box.scrollLeft = box.scrollWidth;
    });
    $('#fm-newok').addEventListener('click', createFolder);
    $('#fm-newcancel').addEventListener('click', () => { $('#fm-newbox').hidden = true; });
    $('#fm-newinput').addEventListener('keydown', event => {
      if (event.key === 'Enter') createFolder();
      if (event.key === 'Escape') $('#fm-newbox').hidden = true;
    });
    mounted = true;
  }

  function closeMenu() {
    document.querySelectorAll('.ctx-menu').forEach(node => node.remove());
  }

  /* ------------------------------------------------------------ 入口 */
  async function mount(data) {
    state.data = data;
    state.token = data.token || '';
    const folder = data.folder || {};
    const values = data.values || {};
    state.drives = folder.drives || [];
    state.places = folder.places || [];
    state.bookmarks = values.bookmarks || [];
    state.sortBy = values.sortBy || 'name';
    state.sortDesc = !!values.sortDesc;
    state.previewOpen = values.previewOpen !== false;
    state.showHidden = !!values.showHidden;

    const home = folder.home || (state.drives[0] && state.drives[0].path) || 'C:\\';
    const saved = (values.tabs || []).filter(Boolean);
    state.tabs = (saved.length ? saved : [home]).map(path => ({
      path, hist: [path], hi: 0,
    }));
    state.active = Math.min(Math.max(0, Number(values.activeTab) || 0), state.tabs.length - 1);

    // 每次进来都重建骨架：详情页会把 #wd-body 整个换掉，旧监听器跟着消失
    buildShell();
    renderSide();
    renderTabs();
    updatePreviewButton();

    const ok = await navigate(state.tabs[state.active].path, { push: false });
    if (!ok && state.tabs[state.active].path !== home) {
      state.tabs[state.active].path = home;
      state.tabs[state.active].hist = [home];
      state.tabs[state.active].hi = 0;
      await navigate(home, { push: false });
    }
  }

  /* ------------------------------------------------------------ 左侧 */
  function renderSide() {
    const current = state.listPath.toLowerCase();
    const row = (kind, path, name, meta, icon) => `
      <button class="fm-side-row${path.toLowerCase() === current ? ' on' : ''}"
              data-kind="${kind}" data-path="${esc(path)}" title="${esc(meta ? path + ' · ' + meta : path)}">
        <span class="fm-side-ic">${icon}</span>
        <span class="fm-side-name">${esc(name)}</span>
        <span class="fm-side-meta">${esc(meta || '')}</span>
      </button>`;

    const drives = state.drives.map(item => row(
      'drive', item.path, item.name,
      item.ready ? fmtBytes(item.free) + ' 可用' : item.kind,
      ICON.folder));
    const places = state.places.map(item => row('place', item.path, item.name, '', ICON.folder));
    const books = state.bookmarks.length
      ? state.bookmarks.map((item, index) => `
        <button class="fm-side-row" data-kind="bookmark" data-index="${index}"
                data-path="${esc(item.path)}" title="${esc(item.path)}">
          <span class="fm-side-ic">${ICON.folder}</span>
          <span class="fm-side-name">${esc(item.name)}</span>
        </button>`).join('')
      : '<div class="fm-hint">右键目录收进书签</div>';

    $('#fm-side-body').innerHTML = `
      <div class="fm-group">
        <div class="fm-glabel">此电脑</div>
        ${drives.join('')}
      </div>
      <div class="fm-group">
        <div class="fm-glabel">常用位置</div>
        ${places.join('')}
      </div>
      <div class="fm-group">
        <div class="fm-glabel">书签 <span class="fm-gcount">${state.bookmarks.length}</span></div>
        ${books}
      </div>`;
  }

  function onSideClick(event) {
    const node = event.target.closest('.fm-side-row');
    if (!node) return;
    navigate(node.dataset.path);
  }

  function onSideMenu(event) {
    const node = event.target.closest('.fm-side-row');
    if (!node) return;
    event.preventDefault();
    if (node.dataset.kind !== 'bookmark') {
      menu(event.clientX, event.clientY, [
        ['打开', () => navigate(node.dataset.path)],
        ['复制路径', () => copyPath(node.dataset.path)],
      ]);
      return;
    }
    const index = Number(node.dataset.index);
    menu(event.clientX, event.clientY, [
      ['打开', () => navigate(node.dataset.path)],
      ['复制路径', () => copyPath(node.dataset.path)],
      ['移出书签', () => removeBookmark(index)],
    ]);
  }

  /* ------------------------------------------------------------ 标签 */
  function renderTabs() {
    const tabs = state.tabs.map((item, index) => `
      <div class="fm-tab${index === state.active ? ' on' : ''}" data-tab="${index}"
           title="${esc(item.path)}">
        <span class="fm-tab-name">${esc(baseName(item.path) || item.path)}</span>
        ${state.tabs.length > 1
          ? `<span class="fm-tab-x" data-close="${index}" title="关掉这个标签">×</span>` : ''}
      </div>`).join('');
    $('#fm-tabs').innerHTML = tabs +
      `<button class="fm-tab-new" id="fm-tab-new" title="新标签（Ctrl+T）">＋</button>`;
  }

  function onTabsClick(event) {
    const close = event.target.closest('[data-close]');
    if (close) {
      event.stopPropagation();
      closeTab(Number(close.dataset.close));
      return;
    }
    const fresh = event.target.closest('#fm-tab-new');
    if (fresh) { newTab(); return; }
    const node = event.target.closest('.fm-tab');
    if (!node) return;
    const index = Number(node.dataset.tab);
    if (index === state.active) return;
    state.active = index;
    renderTabs();
    renderSide();
    navigate(tab().path, { push: false });
  }

  function newTab() {
    const path = state.listPath || (state.places[0] && state.places[0].path) || 'C:\\';
    state.tabs.push({ path, hist: [path], hi: 0 });
    state.active = state.tabs.length - 1;
    renderTabs();
    navigate(path, { push: false });
    save(0);
  }

  function closeTab(index) {
    if (state.tabs.length <= 1) return;
    state.tabs.splice(index, 1);
    if (state.active >= state.tabs.length) state.active = state.tabs.length - 1;
    else if (index < state.active) state.active -= 1;
    renderTabs();
    navigate(tab().path, { push: false });
    save(0);
  }

  /* ------------------------------------------------------------ 路径栏 */
  function crumbs(path) {
    const parts = String(path).split(/[\\/]/).filter(Boolean);
    const out = [];
    let acc = '';
    parts.forEach((part, index) => {
      if (index === 0) acc = part + '\\';
      else acc = acc.replace(/[\\/]$/, '') + '\\' + part;
      out.push({ name: part, path: acc });
    });
    return out;
  }

  function renderPath() {
    const node = $('#fm-path');
    const path = state.listPath;
    if (!node || !path) return;
    const pieces = crumbs(path).map((item, index) => `
      <button class="fm-crumb" data-path="${esc(item.path)}">${esc(item.name)}</button>${index < crumbs(path).length - 1 ? '<span class="fm-sep">›</span>' : ''}`).join('');
    node.innerHTML = `<div class="fm-crumbs" id="fm-crumbs">${pieces}</div>` +
      `<input class="fm-path-input" id="fm-path-input" hidden spellcheck="false">`;
    /* 路径比栏宽时长的是尾巴，滚到最右，当前目录永远露在外面 */
    const crumbsBox = $('#fm-crumbs');
    if (crumbsBox) crumbsBox.scrollLeft = crumbsBox.scrollWidth;
    const input = $('#fm-path-input');
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter') {
        const value = input.value.trim();
        input.hidden = true;
        $('#fm-crumbs').hidden = false;
        if (value) navigate(value);
      }
      if (event.key === 'Escape') {
        input.hidden = true;
        $('#fm-crumbs').hidden = false;
      }
    });
  }

  function editPath(focus) {
    const input = $('#fm-path-input');
    const crumbsNode = $('#fm-crumbs');
    if (!input) return;
    input.value = state.listPath;
    input.hidden = false;
    if (crumbsNode) crumbsNode.hidden = true;
    if (focus !== false) { input.focus(); input.select(); }
  }

  function onPathClick(event) {
    const crumb = event.target.closest('.fm-crumb');
    if (crumb) { navigate(crumb.dataset.path); return; }
    if (event.target.id === 'fm-path') editPath(true);
  }

  /* ------------------------------------------------------------ 列表 */
  function shownEntries() {
    const needle = state.filter.toLowerCase();
    const list = needle
      ? state.entries.filter(item => item.name.toLowerCase().includes(needle))
      : state.entries;
    return list.slice(0, 800);
  }

  function renderList() {
    const node = $('#fm-list');
    if (!node) return;
    const list = shownEntries();
    if (!state.entries.length) {
      node.innerHTML = `<div class="fm-empty">这个文件夹是空的<br><span>右键这里可以新建文件夹</span></div>`;
      renderFoot(list.length);
      return;
    }
    if (!list.length) {
      node.innerHTML = `<div class="fm-empty">没有名字里带「${esc(state.filter)}」的东西</div>`;
      renderFoot(0);
      return;
    }
    node.innerHTML = list.map((item) => {
      const icon = iconFor(item);
      const on = item.path === state.selected;
      return `
        <div class="fm-row${on ? ' on' : ''}${item.dir ? ' is-dir' : ''}"
             data-path="${esc(item.path)}" title="${esc(item.path)}">
          <span class="fm-ic fm-ic-${icon.key}">${icon.svg}</span>
          <span class="fm-name">${esc(item.name)}${item.link ? '<i class="fm-tag">链接</i>' : ''}</span>
          <span class="fm-time">${fmtTime(item.mtime)}</span>
          <span class="fm-size">${item.dir ? '' : fmtBytes(item.size)}</span>
        </div>`;
    }).join('');
    renderFoot(list.length);
  }

  function renderFoot(shown) {
    const node = $('#fm-foot');
    if (!node) return;
    const bits = [];
    bits.push(`${state.total} 项`);
    const dirs = state.entries.filter(item => item.dir).length;
    if (dirs) bits.push(`${dirs} 个文件夹`);
    if (state.totalSize) bits.push(`文件共 ${fmtBytes(state.totalSize)}`);
    if (state.filter) bits.push(`筛出 ${shown} 项`);
    if (state.truncated) bits.push('只显示前 3000 项，用筛选缩小范围');
    if (state.showHidden) bits.push('显示隐藏项');
    node.innerHTML = `<span>${bits.join(' · ')}</span>
      <span class="fm-foot-path" title="${esc(state.listPath)}">${esc(state.listPath)}</span>`;
  }

  function entryByPath(path) {
    return state.entries.find(item => item.path === path) || null;
  }

  function onListClick(event) {
    const node = event.target.closest('.fm-row');
    if (!node) {
      state.selected = '';
      renderList();
      return;
    }
    state.selected = node.dataset.path;
    document.querySelectorAll('#fm-list .fm-row').forEach(row => {
      row.classList.toggle('on', row.dataset.path === state.selected);
    });
    const entry = entryByPath(state.selected);
    if (entry && !entry.dir) preview(entry.path);
    else if (entry) showDirHint(entry);
  }

  function onListDouble(event) {
    const node = event.target.closest('.fm-row');
    if (!node) return;
    const entry = entryByPath(node.dataset.path);
    if (!entry) return;
    if (entry.dir) navigate(entry.path);
    else openEntry(entry);
  }

  function onListMenu(event) {
    event.preventDefault();
    const node = event.target.closest('.fm-row');
    if (node) {
      state.selected = node.dataset.path;
      document.querySelectorAll('#fm-list .fm-row').forEach(row => {
        row.classList.toggle('on', row.dataset.path === state.selected);
      });
      const entry = entryByPath(state.selected);
      if (!entry) return;
      const items = [['打开', () => openEntry(entry)]];
      if (entry.dir) items.push(['在新标签页打开', () => { newTabTo(entry.path); }]);
      items.push(['在资源管理器中显示', () => reveal(entry.path)]);
      items.push(['复制路径', () => copyPath(entry.path)]);
      if (entry.dir) items.push(['收进书签', () => addBookmark(entry.path)]);
      menu(event.clientX, event.clientY, items);
      return;
    }
    menu(event.clientX, event.clientY, [
      ['新建文件夹', showNewBox],
      ['回到上一级', () => go('up')],
      ['刷新', () => navigate(state.listPath, { push: false })],
    ]);
  }

  function newTabTo(path) {
    state.tabs.push({ path, hist: [path], hi: 0 });
    state.active = state.tabs.length - 1;
    renderTabs();
    navigate(path, { push: false });
    save(0);
  }

  /* ------------------------------------------------------------ 动作 */
  async function openEntry(entry) {
    if (!entry) return;
    if (entry.dir) { navigate(entry.path); return; }
    const res = await call('folder_open', { path: entry.path });
    if (!res || !res.ok) {
      toast((res && res.reason) || '打不开这个文件', true);
      return;
    }
    toast('已交给默认程序');
  }

  async function reveal(path) {
    const res = await call('folder_reveal', { path });
    if (!res || !res.ok) toast((res && res.reason) || '定位失败', true);
  }

  async function copyPath(path) {
    const res = await call('folder_copy', { path });
    toast((res && res.reason) || '已复制路径', !res || !res.ok);
  }

  function showNewBox() {
    const box = $('#fm-newbox');
    if (!box) return;
    box.hidden = false;
    const input = $('#fm-newinput');
    input.value = '新建文件夹';
    input.focus();
    input.select();
  }

  async function createFolder() {
    const input = $('#fm-newinput');
    const name = (input.value || '').trim();
    if (!name) { input.focus(); return; }
    const res = await call('folder_mkdir', { path: state.listPath, name });
    if (!res || !res.ok) { toast((res && res.reason) || '建不了', true); return; }
    $('#fm-newbox').hidden = true;
    toast('已建好 ' + name);
    await navigate(state.listPath, { push: false });
    state.selected = res.path;
    document.querySelectorAll('#fm-list .fm-row').forEach(row => {
      row.classList.toggle('on', row.dataset.path === state.selected);
    });
  }

  async function addBookmark(path) {
    if (!path) return;
    if (state.bookmarks.some(item => item.path.toLowerCase() === path.toLowerCase())) {
      toast('这个文件夹已经在书签里');
      return;
    }
    state.bookmarks.push({ name: baseName(path) || path, path });
    renderSide();
    save(0);
    toast('已收进书签');
  }

  async function removeBookmark(index) {
    state.bookmarks.splice(index, 1);
    renderSide();
    save(0);
  }

  async function addPlace() {
    const res = await call('folder_pick');
    if (!res || !res.ok) { toast((res && res.reason) || '选不了文件夹', true); return; }
    const path = res.path || '';
    if (!path) return;
    if (state.places.some(item => item.path.toLowerCase() === path.toLowerCase())) {
      toast('左边已经有这个位置了');
      return;
    }
    state.places.push({ key: 'custom', name: baseName(path) || path, path });
    renderSide();
    savePlaces();
    toast('已钉到常用位置');
  }

  function go(direction) {
    const current = tab();
    if (!current) return;
    if (direction === 'up') {
      const parent = parentOf(state.listPath);
      if (parent) navigate(parent);
      return;
    }
    if (direction === 'back') {
      if (current.hi <= 0) { toast('已经到头了'); return; }
      current.hi -= 1;
      navigate(current.hist[current.hi], { push: false });
      return;
    }
    if (direction === 'fwd') {
      if (current.hi >= current.hist.length - 1) { toast('没有更后面的了'); return; }
      current.hi += 1;
      navigate(current.hist[current.hi], { push: false });
    }
  }

  function parentOf(path) {
    const clean = String(path || '').replace(/[\\/]+$/, '');
    if (/^[A-Za-z]:$/.test(clean)) return '';
    const index = Math.max(clean.lastIndexOf('\\'), clean.lastIndexOf('/'));
    if (index <= 0) return '';
    const parent = clean.slice(0, index);
    return /^[A-Za-z]:$/.test(parent) ? parent + '\\' : parent;
  }

  /* ------------------------------------------------------------ 导航 */
  async function navigate(path, opts) {
    opts = opts || {};
    if (!path) return false;
    if (!state.listPath) {
      const node = $('#fm-list');
      if (node) node.innerHTML = '<div class="fm-empty">正在读目录…</div>';
    }
    const res = await call('folder_list', {
      path,
      showHidden: state.showHidden,
      sortBy: state.sortBy,
      sortDesc: state.sortDesc,
    });
    if (!res || !res.ok) {
      renderListError(path, (res && res.reason) || '读不了这个文件夹');
      return false;
    }
    state.listPath = res.path;
    state.entries = res.entries || [];
    state.truncated = !!res.truncated;
    state.total = Number(res.total || state.entries.length);
    state.totalSize = Number(res.totalSize || 0);
    state.selected = '';
    const current = tab();
    if (current) {
      current.path = res.path;
      if (opts.push !== false) {
        current.hist = current.hist.slice(0, current.hi + 1);
        current.hist.push(res.path);
        current.hi = current.hist.length - 1;
      }
    }
    renderTabs();
    renderPath();
    renderList();
    renderSide();
    showEmptyPreview();
    save();
    return true;
  }

  function renderListError(path, reason) {
    state.entries = [];
    state.listPath = path || state.listPath;
    const node = $('#fm-list');
    if (node) {
      node.innerHTML = `<div class="fm-empty">${esc(reason)}<br>
        <span class="fm-empty-path">${esc(path)}</span><br>
        <button class="fm-mini-btn" id="fm-err-up">回到上一级</button></div>`;
      const up = $('#fm-err-up');
      if (up) up.addEventListener('click', () => go('up'));
    }
    renderPath();
    renderTabs();
  }

  /* ------------------------------------------------------------ 预览 */
  function updatePreviewButton() {
    const node = $('#fm-pv-toggle');
    if (node) node.classList.toggle('on', state.previewOpen);
  }

  function showEmptyPreview() {
    state.previewPath = '';
    const body = $('#fm-pv-body');
    if (body) body.className = 'fm-pv-body center';
    if (body) body.innerHTML = '<div class="fm-empty">点列表里的文件，这里直接看内容</div>';
    const name = $('#fm-pv-name');
    if (name) name.textContent = '预览';
    const open = $('#fm-pv-open');
    if (open) open.disabled = true;
  }

  function showDirHint(entry) {
    state.previewPath = '';
    const body = $('#fm-pv-body');
    if (!body) return;
    body.className = 'fm-pv-body center';
    body.innerHTML = `
      <div class="fm-dir-card">
        <span class="fm-dir-ic">${ICON.folder}</span>
        <div class="fm-dir-name">${esc(entry.name)}</div>
        <div class="fm-dir-meta">${esc(entry.path)}</div>
        <div class="fm-dir-hint">双击进去，或者右键在资源管理器里看</div>
      </div>`;
    const name = $('#fm-pv-name');
    if (name) name.textContent = entry.name;
    const open = $('#fm-pv-open');
    if (open) open.disabled = true;
  }

  async function preview(path) {
    const seq = ++state.previewSeq;
    state.previewPath = path;
    const nameNode = $('#fm-pv-name');
    if (nameNode) nameNode.textContent = baseName(path) || path;
    const openBtn = $('#fm-pv-open');
    if (openBtn) openBtn.disabled = false;
    const body = $('#fm-pv-body');
    if (body) body.className = 'fm-pv-body center';
    if (body) body.innerHTML = '<div class="fm-empty">正在读…</div>';

    const res = await call('folder_preview', { path });
    if (seq !== state.previewSeq) return;
    if (!res || !res.ok) {
      if (body) body.innerHTML = `<div class="fm-empty">${esc((res && res.reason) || '读不了这个文件')}</div>`;
      return;
    }
    if (!body) return;
    const info = res.info || {};
    if (nameNode) nameNode.textContent = info.name || baseName(path);

    if (res.kind === 'image') {
      body.className = 'fm-pv-body center';
      body.innerHTML = `<img class="fm-pv-img" src="${esc(res.url)}" alt="${esc(info.name || '')}">`;
      return;
    }
    if (res.kind === 'video') {
      body.className = 'fm-pv-body center';
      body.innerHTML = `<video class="fm-pv-video" src="${esc(res.url)}" controls preload="metadata"></video>`;
      return;
    }
    if (res.kind === 'audio') {
      body.className = 'fm-pv-body center';
      body.innerHTML = `<div class="fm-pv-audio">
        <span class="fm-pv-audio-ic">${ICON.media}</span>
        <div class="fm-pv-audio-name">${esc(info.name || '')}</div>
        <audio src="${esc(res.url)}" controls preload="metadata"></audio>
        <div class="fm-pv-meta">${esc(fmtBytes(info.size))}</div>
      </div>`;
      return;
    }
    if (res.kind === 'pdf') {
      body.className = 'fm-pv-body frame';
      body.innerHTML = `<iframe class="fm-pv-frame" src="${esc(res.url)}" title="PDF"></iframe>`;
      return;
    }
    if (res.kind === 'text') {
      body.className = 'fm-pv-body text';
      const tip = res.truncated ? ` · 只读了前 ${Math.round((res.limit || 0) / 1024)} KB` : '';
      body.innerHTML = `<div class="fm-pv-meta">${esc(res.encoding || '')} · ${res.lines || 0} 行${tip}</div>
        <pre class="fm-pv-text">${esc(res.text || '')}</pre>`;
      return;
    }
    if (res.kind === 'archive') {
      const rows = (res.entries || []).map(item => `
        <div class="fm-ar-row">
          <span class="fm-ar-name${item.dir ? ' is-dir' : ''}">${esc(item.name)}</span>
          <span class="fm-ar-size">${item.dir ? '' : fmtBytes(item.size)}</span>
        </div>`).join('');
      body.className = 'fm-pv-body text';
      body.innerHTML = `
        <div class="fm-pv-meta">${res.truncated ? '只列了前 400 条 · ' : ''}${esc(res.note || '')}</div>
        ${res.error ? `<div class="fm-empty">${esc(res.error)}</div>` : ''}
        <div class="fm-ar-list">${rows || '<div class="fm-empty">没有可列的条目</div>'}</div>`;
      return;
    }
    if (res.kind === 'icon') {
      body.className = 'fm-pv-body center';
      body.innerHTML = `<div class="fm-icon-card">
        ${res.icon ? `<img class="fm-pv-icon" src="${esc(res.icon)}" alt="">` : `<span class="fm-pv-icon-none">${ICON.app}</span>`}
        <div class="fm-pv-meta">${esc(info.name || '')} · ${esc(fmtBytes(info.size))}</div>
      </div>`;
      return;
    }
    if (res.kind === 'dir') {
      showDirHint({ name: info.name, path: info.path, dir: true });
      return;
    }
    body.className = 'fm-pv-body center';
    body.innerHTML = `<div class="fm-pv-binary">
      <span class="fm-pv-binary-ic">${ICON.file}</span>
      <div>${esc(info.name || '')}</div>
      <div class="fm-pv-meta">${esc(fmtBytes(info.size))} · ${esc((info.ext || '无扩展名').toUpperCase())}</div>
      <div class="fm-pv-meta">${esc(res.hint || '点右上角用系统打开')}</div>
    </div>`;
  }

  /* ------------------------------------------------------------ 键盘 */
  function typingInInput(event) {
    const tag = (event.target && event.target.tagName) || '';
    return tag === 'INPUT' || tag === 'TEXTAREA';
  }

  function onKey(event) {
    if (!mounted || !$('#fm') || !$('#widget-detail') || $('#widget-detail').hidden) return;
    const typing = typingInInput(event);
    if (event.ctrlKey && event.key.toLowerCase() === 'l') {
      event.preventDefault();
      editPath(true);
      return;
    }
    if (event.ctrlKey && event.key.toLowerCase() === 't') {
      event.preventDefault();
      newTab();
      return;
    }
    if (event.ctrlKey && event.key.toLowerCase() === 'w') {
      event.preventDefault();
      closeTab(state.active);
      return;
    }
    if (typing) return;
    if (event.key === 'Backspace') {
      event.preventDefault();
      go('up');
      return;
    }
    if (event.key === 'Enter') {
      const entry = entryByPath(state.selected);
      if (entry) { event.preventDefault(); onEnter(entry); }
      return;
    }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      moveSelection(event.key === 'ArrowDown' ? 1 : -1);
    }
  }

  function onEnter(entry) {
    if (entry.dir) navigate(entry.path);
    else openEntry(entry);
  }

  function moveSelection(step) {
    const list = shownEntries();
    if (!list.length) return;
    let index = list.findIndex(item => item.path === state.selected);
    index = index < 0 ? (step > 0 ? 0 : list.length - 1) : index + step;
    index = Math.max(0, Math.min(list.length - 1, index));
    state.selected = list[index].path;
    document.querySelectorAll('#fm-list .fm-row').forEach(row => {
      row.classList.toggle('on', row.dataset.path === state.selected);
    });
    const node = document.querySelector(`#fm-list .fm-row[data-path="${cssEscape(state.selected)}"]`);
    if (node) node.scrollIntoView({ block: 'nearest' });
    const entry = list[index];
    if (!entry.dir) preview(entry.path);
  }

  function cssEscape(value) {
    if (window.CSS && CSS.escape) return CSS.escape(value);
    return String(value).replace(/["\\]/g, '\\$&');
  }

  /* ------------------------------------------------------------ 出口 */
  window.WTFolder = {
    open: mount,
    reload() { return state.listPath ? navigate(state.listPath, { push: false }) : Promise.resolve(); },
  };
})();
