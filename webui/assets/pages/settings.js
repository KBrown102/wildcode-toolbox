/* 设置页：外观 / 更新 / 常规 */
(function () {
  const { $, esc, toast, rpc, confirm } = window.WT;

  const FALLBACK_THEMES = {
    rock: { label: '岩灰', base: '#121316', panel: '#17181c', accent: '#8a95a6' },
    sea: { label: '暮海', base: '#0d1219', panel: '#121821', accent: '#6f93cd' },
    pine: { label: '松风', base: '#0e1413', panel: '#131a18', accent: '#68a089' },
    sand: { label: '砂野', base: '#141110', panel: '#1a1614', accent: '#bd875e' },
    paper: { label: '墨笺', base: '#161513', panel: '#1b1a17', accent: '#a9997a' },
  };
  let themePacks = Object.assign({}, FALLBACK_THEMES);
  let order = ['rock', 'sea', 'pine', 'sand', 'paper'];
  const FITS = [
    ['cover', '铺满', '填满窗口，多出来的裁掉'],
    ['contain', '完整', '整张都显示，可能留边'],
    ['tile', '平铺', '按原尺寸重复铺满'],
    ['center', '居中', '原尺寸居中，四周露出底色'],
  ];

  let conf = null;
  let polling = null;
  let downloaded = '';
  let lastVersion = '';
  let bgKind = '';

  function isPageBg(path) {
    return /\.html?$/i.test(String(path || '').split('?')[0].toLowerCase());
  }

  function isVideoBg(path) {
    return /\.(mp4|webm)$/i.test(String(path || '').split('?')[0].toLowerCase());
  }

  function kindOf(path) {
    if (isPageBg(path)) return 'page';
    if (isVideoBg(path)) return 'video';
    return path ? 'image' : '';
  }

  function renderFit(current, kind) {
    const box = $('#set-fit');
    const pageMode = kind === 'page';
    const video = kind === 'video';
    box.innerHTML = FITS.map(([id, label, hint]) => {
      const on = id === current;
      const off = pageMode || (video && (id === 'tile' || id === 'center'));
      const tip = video && (id === 'tile' || id === 'center') ? '视频不适用这一档' : hint;
      return `<button class="btn sm${on ? '' : ' ghost'}" data-fit="${id}" title="${tip}"
        ${off ? 'disabled' : ''}>${label}</button>`;
    }).join('') + (pageMode
      ? '<span class="note">HTML 背景按页面自己铺满，这几档只对图片生效</span>'
      : video ? '<span class="note">视频只有「铺满」「完整」两档</span>' : '');
    box.querySelectorAll('[data-fit]').forEach(node => {
      node.addEventListener('click', () => pickFit(node.dataset.fit));
    });
  }

  async function pickFit(fit) {
    try {
      const result = await rpc('settings_set', 'bgFit', fit);
      if (!result.ok) { toast(result.reason || '保存失败', true); return; }
      conf.bgFit = fit;
      $('#photo').classList.remove('fit-cover', 'fit-contain', 'fit-tile', 'fit-center');
      $('#photo').classList.add('fit-' + fit);
      $('#photo-video').classList.remove('fit-cover', 'fit-contain');
      $('#photo-video').classList.add(fit === 'contain' ? 'fit-contain' : 'fit-cover');
      renderFit(fit, bgKind);
      toast('背景改为「' + (FITS.find(item => item[0] === fit) || [, fit])[1] + '」');
    } catch (err) { toast(String(err.message || err), true); }
  }

  function paintTheme(themeId, accent) {
    if (window.WT && window.WT.applyLook) {
      window.WT.applyLook(themeId, accent);
      return;
    }
    const spec = themePacks[themeId] || themePacks.rock || FALLBACK_THEMES.rock;
    const root = document.documentElement;
    root.style.setProperty('--accent', accent || spec.accent);
    root.style.setProperty('--base', spec.base);
    root.style.setProperty('--panel', spec.panel || spec.base);
    root.style.setProperty('--accent-deep', accent || spec.accent);
  }

  function renderThemes(packId) {
    const box = $('#set-themes');
    box.innerHTML = order.map(id => {
      const spec = themePacks[id];
      if (!spec) return '';
      const on = id === packId;
      return `<button class="theme-card${on ? ' on' : ''}" type="button" data-theme="${id}"
        aria-pressed="${on}" title="${esc(spec.label)}">
        <img src="/theme/${id}/bg.jpg" alt="${esc(spec.label)}主题" loading="lazy">
        <span class="theme-card-label">${esc(spec.label)}</span>
        <span class="theme-card-check" aria-hidden="true">✓</span>
      </button>`;
    }).join('');
    box.querySelectorAll('[data-theme]').forEach(node => {
      node.addEventListener('click', () => pickTheme(node.dataset.theme));
    });
  }

  function syncAccentNote() {
    const note = $('#set-accent-note');
    if (!note) return;
    note.textContent = conf && conf.accent
      ? '已自定义强调色，可点色块继续调整'
      : '当前跟随主题预设，点色块可自定';
  }

  async function pickTheme(themeId) {
    try {
      const result = await rpc('apply_theme_pack', themeId);
      if (!result.ok) { toast(result.reason || '保存失败', true); return; }
      conf.theme = result.theme || themeId;
      conf.themePack = result.themePack || themeId;
      conf.accent = result.accent || '';
      conf.bgFit = result.bgFit || conf.bgFit || 'cover';
      conf.bgDim = result.bgDim;
      bgKind = result.bgKind || bgKind;
      const pack = themePacks[conf.themePack] || FALLBACK_THEMES[conf.themePack] || {};
      paintTheme(conf.themePack, conf.accent);
      document.documentElement.style.setProperty('--dim', (Number(conf.bgDim) / 100).toFixed(2));
      $('#set-dim').value = conf.bgDim;
      $('#set-dim-val').textContent = conf.bgDim + '%';
      refreshPhoto(result.bgUrl, conf.bgFit, window.WT.video ? window.WT.video.state() : null);
      renderThemes(conf.themePack);
      renderFit(conf.bgFit || 'cover', bgKind);
      $('#set-video-row').hidden = bgKind !== 'video';
      $('#set-accent').value = conf.accent || pack.accent || '';
      syncAccentNote();
      $('#set-bg-path').textContent = '内置主题背景：' + (pack.label || conf.themePack);
      toast('主题已切换为「' + (pack.label || conf.themePack) + '」');
    } catch (err) { toast(String(err.message || err), true); }
  }

  function bgPathLabel(data) {
    const raw = data.bgImage || '';
    if (!raw) return '未设置（用深色底）';
    if (raw.startsWith('theme://')) {
      const rawId = raw.slice(8);
      const aliases = { deep: 'sea', graphite: 'rock', clay: 'sand' };
      const pid = aliases[rawId] || rawId;
      const spec = themePacks[pid];
      return spec ? '内置主题背景：' + spec.label : '内置主题背景';
    }
    return raw;
  }

  function paintData(data) {
    if (Array.isArray(data.themes) && data.themes.length) {
      themePacks = Object.fromEntries(data.themes.map(p => [p.id, p]));
      order = data.themes.map(p => p.id);
    }
    const activePack = data.themePack || data.theme || 'rock';
    conf = data;
    conf.themePack = activePack;
    paintTheme(activePack, data.accent);
    renderThemes(activePack);

    $('#set-accent').value = data.accent || (themePacks[activePack] || {}).accent || '';
    syncAccentNote();
    $('#set-bg-path').textContent = bgPathLabel(data);
    $('#set-dim').value = data.bgDim;
    $('#set-dim-val').textContent = data.bgDim + '%';
    document.documentElement.style.setProperty('--dim', (data.bgDim / 100).toFixed(2));
    bgKind = data.bgKind || kindOf(data.bgImage);
    refreshPhoto(data.bgUrl, data.bgFit, {
      muted: data.bgMuted === undefined ? true : !!data.bgMuted,
      volume: data.bgVolume === undefined ? 40 : Number(data.bgVolume),
      paused: !!data.bgPaused,
    });
    renderFit(data.bgFit || 'cover', bgKind);
    $('#set-video-row').hidden = bgKind !== 'video';
    renderVideoRow(window.WT.video ? window.WT.video.state() : null);

    $('#set-version').textContent = `v${data.version} · ${data.portable ? '便携版' : '安装版'}`;
    $('#set-cur-version').textContent = `${data.version} · ${data.portable ? '便携版' : '安装版'} · 更新源 ${data.updateRepo || '（空）'}`;
    $('#set-last').textContent = '上次检查：' + data.updateLast;
    $('#set-auto').textContent = data.updateAuto ? '已开启' : '已关闭';
    $('#set-auto').classList.toggle('primary', data.updateAuto);
    $('#set-auto').classList.toggle('ghost', !data.updateAuto);
    $('#set-interval').value = data.updateInterval;

    $('#set-autostart').textContent = data.autostart ? '已开启' : '已关闭';
    $('#set-autostart').classList.toggle('primary', data.autostart);
    $('#set-autostart').classList.toggle('ghost', !data.autostart);

    $('#set-cache').textContent = data.cacheDir;
    $('#set-config-dir').textContent = data.configDir;

    renderCloseGroup(data.closeAction);
  }

  function renderCloseGroup(current) {
    const items = [
      ['tray', '收进托盘继续后台运行', '组件、加速都还在工作'],
      ['quit', '直接退出程序', '组件一起停'],
      ['ask', '每次问我', '弹窗选择'],
    ];
    $('#set-close-group').innerHTML = items.map(([value, label, hint]) => `
      <label style="display:flex;align-items:center;gap:7px;font-size:12.5px;cursor:pointer">
        <input type="radio" name="closeAction" value="${value}" ${value === current ? 'checked' : ''}>
        <span>${label}</span>
        <span class="note">${hint}</span>
      </label>`).join('');
    $('#set-close-group').querySelectorAll('input').forEach(node => {
      node.addEventListener('change', async () => {
        const result = await rpc('settings_set', 'closeAction', node.value);
        if (!result.ok) { toast(result.reason || '保存失败', true); return; }
        conf.closeAction = node.value;
        toast('关闭行为已保存');
      });
    });
  }

  async function load() {
    try {
      const data = await rpc('settings_get');
      paintData(data);
      const update = await rpc('update_state').catch(() => null);
      if (update) paintUpdate(update);
    } catch (err) {
      toast('读取设置失败：' + (err.message || err), true);
    }
  }

  function refreshPhoto(url, fit, media) {
    window.WT.applyBackground(url, fit || (conf && conf.bgFit), media);
  }

  function renderVideoRow(prefs) {
    const row = $('#set-video-row');
    if (!row || row.hidden) return;
    const state = prefs || (window.WT.video && window.WT.video.state()) || { muted: true, volume: 40, paused: false };
    $('#set-vid-play').textContent = state.paused ? '播放' : '暂停';
    $('#set-vid-mute').textContent = state.muted ? '取消静音' : '静音';
    $('#set-vid-vol').value = state.volume;
    $('#set-vid-vol-val').textContent = state.volume + '%';
  }

  function bindVideoRow() {
    const api = window.WT.video;
    if (!api) return;
    $('#set-vid-play').addEventListener('click', () => api.set({ paused: !api.state().paused }));
    $('#set-vid-mute').addEventListener('click', () => api.set({ muted: !api.state().muted }));
    $('#set-vid-vol').addEventListener('input', event => {
      const volume = Number(event.target.value);
      api.set({ volume });
      $('#set-vid-vol-val').textContent = volume + '%';
    });
    api.on((prefs, shown) => { if (shown) renderVideoRow(prefs); });
  }

  async function pickBackground() {
    try {
      const result = await rpc('bg_pick');
      if (!result.ok) { toast(result.reason || '选择失败', true); return; }
      if (!result.path) return;
      bgKind = kindOf(result.path);
      $('#set-bg-path').textContent = result.path;
      conf.bgImage = result.path;
      $('#set-video-row').hidden = bgKind !== 'video';
      refreshPhoto(result.bgUrl, conf.bgFit,
                   bgKind === 'video' ? window.WT.video.state() : null);
      renderFit(conf.bgFit || 'cover', bgKind);
      renderVideoRow(window.WT.video.state());
      toast(bgKind === 'page' ? '背景页面已换上（页面里的脚本在沙箱里跑，碰不到配置）'
            : bgKind === 'video' ? '背景视频已换上（默认静音，右下角小条能调）'
            : '背景图已换');
    } catch (err) { toast(String(err.message || err), true); }
  }

  async function clearBackground() {
    try {
      const result = await rpc('bg_clear');
      if (!result.ok) { toast('清除失败', true); return; }
      bgKind = '';
      $('#set-bg-path').textContent = '未设置（用深色底）';
      $('#set-video-row').hidden = true;
      conf.bgImage = '';
      refreshPhoto('', conf.bgFit);
      renderFit(conf.bgFit || 'cover', '');
      toast('背景已清除');
    } catch (err) { toast(String(err.message || err), true); }
  }

  function bindAppearance() {
    $('#set-accent').addEventListener('change', async event => {
      const value = event.target.value;
      const result = await rpc('settings_set', 'accent', value);
      if (!result.ok) { toast(result.reason || '保存失败', true); return; }
      conf.accent = value;
      syncAccentNote();
      paintTheme(conf.themePack, value);
      toast('主色已改为 ' + value);
    });
    $('#set-accent-reset').addEventListener('click', async () => {
      const result = await rpc('settings_set', 'accent', '');
      if (!result.ok) { toast(result.reason || '保存失败', true); return; }
      conf.accent = '';
      paintTheme(conf.themePack, '');
      $('#set-accent').value = (themePacks[conf.themePack] || {}).accent || '';
      syncAccentNote();
      toast('主色已恢复跟随主题');
    });

    const dim = $('#set-dim');
    dim.addEventListener('input', () => {
      $('#set-dim-val').textContent = dim.value + '%';
      document.documentElement.style.setProperty('--dim', (Number(dim.value) / 100).toFixed(2));
    });
    dim.addEventListener('change', async () => {
      const result = await rpc('settings_set', 'bgDim', Number(dim.value));
      if (!result.ok) { toast(result.reason || '保存失败', true); return; }
      conf.bgDim = Number(dim.value);
    });

    $('#set-bg-pick').addEventListener('click', pickBackground);
    $('#set-bg-clear').addEventListener('click', clearBackground);
    bindVideoRow();
  }

  function bindFamily() {
    const links = {
      'set-family-wallpaper': 'https://wallpaper.wildcode.cn',
      'set-family-organizer': 'https://organizer.wildcode.cn',
      'set-family-leadradar': 'https://leadradar.wildcode.cn',
      'set-family-home': 'https://wildcode.cn',
      'set-family-github': 'https://github.com/KBrown102/wildcode-toolbox',
    };
    Object.keys(links).forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener('click', () => rpc('open_url', links[id]));
    });
  }

  function bindUpdate() {
    $('#set-site').addEventListener('click', () => {
      rpc('open_url', 'https://toolbox.wildcode.cn');
    });

    $('#set-release').addEventListener('click', () => {
      if (!conf.updateRepo) { toast('内置更新源是空的，没有发布页', true); return; }
      rpc('open_url', 'https://github.com/' + conf.updateRepo + '/releases');
    });

    $('#set-auto').addEventListener('click', async () => {
      const next = !conf.updateAuto;
      let saved;
      try {
        saved = await rpc('settings_set', 'updateAuto', next);
      } catch (err) {
        saved = { ok: false, reason: String(err.message || err) };
      }
      if (!saved.ok) { toast(saved.reason || '保存失败', true); return; }
      conf.updateAuto = next;
      $('#set-auto').textContent = next ? '已开启' : '已关闭';
      $('#set-auto').classList.toggle('primary', next);
      $('#set-auto').classList.toggle('ghost', !next);
      toast('自动检查已' + (next ? '开启' : '关闭'));
    });

    $('#set-interval-save').addEventListener('click', async () => {
      const hours = Number($('#set-interval').value);
      let saved;
      try {
        saved = await rpc('settings_set', 'updateInterval', hours);
      } catch (err) {
        saved = { ok: false, reason: String(err.message || err) };
      }
      if (!saved.ok) { toast(saved.reason || '间隔要是 1-720 的整数', true); return; }
      conf.updateInterval = hours;
      toast(`检查间隔已设为 ${hours} 小时`);
    });

    $('#set-check').addEventListener('click', checkNow);
    $('#set-skip').addEventListener('click', skipVersion);
    $('#set-download').addEventListener('click', downloadAndInstall);
  }

  function paintUpdate(state) {
    if (!state) return;
    lastVersion = state.version || '';
    $('#set-headline').textContent = state.headline || '还没检查';
    $('#set-detail').textContent = state.detail || '';
    $('#set-notes').textContent = state.notes || '';
    $('#set-last').textContent = '上次检查：' + (state.last || '—');
    $('#set-download').disabled = !state.downloadable;
    $('#set-skip').disabled = !state.skippable;
    if (state.downloadable) $('#set-dl-status').textContent = '点「下载并安装」会自动下载、校验，再调起安装程序。';
  }

  async function checkNow() {
    const button = $('#set-check');
    button.disabled = true;
    $('#set-headline').textContent = '正在查 GitHub …';
    $('#set-detail').textContent = '';
    $('#set-dl-status').textContent = '';
    $('#set-download').disabled = true;
    $('#set-skip').disabled = true;
    try {
      const state = await rpc('update_check');
      paintUpdate(state);
    } catch (err) {
      $('#set-headline').textContent = '检查失败';
      $('#set-detail').textContent = String(err.message || err);
    } finally {
      button.disabled = false;
    }
  }

  async function skipVersion() {
    if (!lastVersion) { toast('先检查一次再跳过', true); return; }
    try {
      await rpc('update_skip', lastVersion);
      $('#set-skip').disabled = true;
      $('#set-download').disabled = true;
      $('#set-dl-status').textContent = `已跳过 ${lastVersion}，自动检查不再提示。`;
      toast('已跳过 ' + lastVersion);
    } catch (err) { toast(String(err.message || err), true); }
  }

  async function downloadAndInstall() {
    try {
      const started = await rpc('update_download');
      if (!started.ok) { toast(started.reason || '下载没起来', true); return; }
      $('#set-download').disabled = true;
      $('#set-skip').disabled = true;
      if (polling) clearInterval(polling);
      polling = setInterval(tickDownload, 400);
    } catch (err) { toast(String(err.message || err), true); }
  }

  async function tickDownload() {
    try {
      const p = await rpc('update_progress');
      const percent = Math.max(0, Math.min(100, p.percent || 0));
      $('#set-dl-bar').style.width = percent + '%';
      $('#set-dl-status').textContent = p.busy
        ? `正在下载 ${percent}%（${(p.done / 1048576).toFixed(1)} / ${(p.total / 1048576).toFixed(1)} MB）· ${p.rate.toFixed(0)} KB/s`
        : (p.path ? '已下载并校验：' + p.path.split('\\').pop() : '下载失败：' + (p.error || '未知'));
      if (!p.busy) {
        clearInterval(polling);
        polling = null;
        if (p.path) {
          downloaded = p.path;
          const ok = await confirm({
            title: '安装',
            body: '安装包已下载好，点「是」启动安装程序，本程序会先退出。',
            ok: '启动安装',
          });
          if (ok) {
            const result = await rpc('update_install');
            if (!result.ok) { toast(result.reason || '启动安装包失败', true); $('#set-download').disabled = false; }
          } else {
            $('#set-download').disabled = false;
          }
        } else {
          $('#set-download').disabled = false;
        }
      }
    } catch (err) {
      clearInterval(polling);
      polling = null;
      toast(String(err.message || err), true);
    }
  }

  function bindGeneral() {
    $('#set-autostart').addEventListener('click', async () => {
      const next = !conf.autostart;
      try {
        const result = await rpc('autostart_set', next);
        if (!result.ok) { toast(result.reason || '设置失败', true); return; }
        conf.autostart = result.enabled;
        $('#set-autostart').textContent = result.enabled ? '已开启' : '已关闭';
        $('#set-autostart').classList.toggle('primary', result.enabled);
        $('#set-autostart').classList.toggle('ghost', !result.enabled);
        toast('开机自启已' + (result.enabled ? '开启' : '关闭'));
      } catch (err) { toast(String(err.message || err), true); }
    });

    $('#set-cache-pick').addEventListener('click', async () => {
      try {
        const result = await rpc('pick_dir');
        if (!result.ok) { toast(result.reason || '选择失败', true); return; }
        if (!result.path) return;
        $('#set-cache').textContent = result.path;
        toast('缓存目录已改为：' + result.path);
      } catch (err) { toast(String(err.message || err), true); }
    });

    $('#set-cache-reset').addEventListener('click', async () => {
      const result = await rpc('settings_set', 'cacheDir', '');
      if (!result.ok) { toast(result.reason || '保存失败', true); return; }
      const data = await rpc('settings_get').catch(() => null);
      if (data) $('#set-cache').textContent = data.cacheDir;
      toast('缓存目录已恢复默认');
    });

    $('#set-cache-open').addEventListener('click', () => {
      rpc('cache_dir_open').catch(err => toast(String(err.message || err), true));
    });

    $('#set-restart').addEventListener('click', async () => {
      const ok = await confirm({
        title: '重启程序',
        body: '会启动一个新窗口然后关掉当前这个。组件会短暂中断。',
        ok: '重启',
      });
      if (!ok) return;
      rpc('restart_app').catch(() => {});
    });
  }

  function mount() {
    bindAppearance();
    bindUpdate();
    bindFamily();
    bindGeneral();
  }

  mount();
  window.PAGES.settings = {
    onShow() { load(); },
    refresh() { return load(); },
  };
})();
