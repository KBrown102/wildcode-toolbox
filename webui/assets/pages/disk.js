/* 垃圾清理页：后台扫描 + 进度、分类、状态颜色 */
(function () {
  const { $, esc, fmtBytes, toast, rpc, confirm } = window.WT;

  const CATEGORIES = ['回收站', '临时文件', '系统更新缓存', '日志与转储', '浏览器缓存', '缩略图缓存'];

  let rows = [];
  let timer = null;
  let polling = false;
  let signature = '';

  function pushLog(text) {
    const box = $('#disk-log');
    box.textContent += (box.textContent ? '\n' : '') + text;
    box.scrollTop = box.scrollHeight;
  }

  /* ---------------------------------------------------------------- 进度条 */

  function showBar(on) {
    const bar = $('#disk-scanbar');
    bar.hidden = !on;
  }

  function paintBar(state) {
    const total = state.total || rows.length || 1;
    const done = state.done || 0;
    const ratio = Math.round(done / total * 100);
    $('#disk-fill').style.width = ratio + '%';
    const bar = $('#disk-scanbar');
    if (state.running) {
      bar.classList.remove('done');
      $('#disk-scantext').textContent =
        `正在扫描 ${done}/${total} 项 · 已累加 ${state.files || 0} 个文件 · ${fmtBytes(state.size || 0)} · ${state.elapsed || 0}s`;
    } else {
      bar.classList.add('done');
      $('#disk-scantext').textContent =
        `扫描完成 · 用时 ${state.elapsed || 0}s · ${state.files || 0} 个文件 · ${fmtBytes(state.size || 0)}`;
    }
  }

  /* ---------------------------------------------------------------- 渲染 */

  function groups() {
    const map = new Map();
    rows.forEach(row => {
      const key = row.category || '临时文件';
      if (!map.has(key)) map.set(key, []);
      map.get(key).push(row);
    });
    const keys = [...map.keys()].sort((left, right) => {
      const a = CATEGORIES.indexOf(left);
      const b = CATEGORIES.indexOf(right);
      return (a < 0 ? 99 : a) - (b < 0 ? 99 : b);
    });
    return keys.map(key => ({ key, rows: map.get(key) }));
  }

  function statusCell(row) {
    if (row.status === 'error') return '<span class="dot bad"></span>读不了';
    if (row.status === 'scanning') return '<span class="spin"></span>正在扫描';
    if (row.status === 'done') {
      return row.size > 0
        ? '<span class="dot warn"></span>有可清理项'
        : '<span class="dot ok"></span>已干净';
    }
    return '<span class="dot"></span>排队中';
  }

  function sizeCell(row) {
    if (row.status === 'waiting') return '—';
    if (!row.files && !row.size) return row.status === 'done' ? '0' : '…';
    return fmtBytes(row.size || 0);
  }

  function countCell(row) {
    if (row.status === 'waiting') return '—';
    return row.files || 0;
  }

  function groupHead(group) {
    const bad = group.rows.filter(row => row.status === 'done' && row.size > 0);
    const rest = group.rows.filter(row => row.status !== 'done');
    const sum = bad.reduce((total, row) => total + (row.size || 0), 0);
    let cls = '';
    let tail = '';
    if (rest.length) {
      const scanned = group.rows.filter(row => row.status === 'done' || row.status === 'error').length;
      const busy = group.rows.some(row => row.status === 'scanning');
      tail = busy ? `已扫 ${scanned} 项 · 正在扫` : `已扫 ${scanned} 项`;
    } else if (bad.length) {
      cls = 'warn';
      tail = `可清理 ${fmtBytes(sum)}`;
    } else {
      cls = 'ok';
      tail = '没有可清理的';
    }
    return `<tr class="group-row ${cls}"><td colspan="6">
      <span class="gname">${esc(group.key)}</span>
      <span class="gmeta">${group.rows.length} 项</span>
      <span class="gmeta">${tail}</span>
    </td></tr>`;
  }

  function render() {
    const box = $('#disk-table');
    if (!rows.length) {
      box.innerHTML = '<div class="notice" style="padding:28px">没有可清理的位置</div>';
      summary();
      return;
    }
    const body = groups().map(group => groupHead(group) + group.rows.map(row => {
      const pickable = row.status === 'done' && row.size > 0;
      return `<tr data-path="${esc(row.path)}" class="${row.checked ? 'on' : ''}">
        <td>${pickable
          ? `<span class="check${row.checked ? ' on' : ''}">✓</span>`
          : '<span class="check" style="opacity:.28"></span>'}</td>
        <td>
          <div>${esc(row.name)}${row.needAdmin ? ' <span class="tag warn">需管理员</span>' : ''}</div>
          <div class="path" style="font-size:11px">${esc(row.desc)}</div>
        </td>
        <td>${statusCell(row)}</td>
        <td class="num">${countCell(row)}</td>
        <td class="num">${sizeCell(row)}</td>
        <td class="path" title="${esc(row.path)}">${esc(row.path)}</td>
      </tr>`;
    }).join('')).join('');

    box.innerHTML = `<table class="table">
      <thead><tr>
        <th style="width:4.2%"></th><th style="width:22%">名称</th><th style="width:14%">状态</th>
        <th class="num" style="width:8%">文件数</th><th class="num" style="width:9%">占用</th>
        <th>路径</th>
      </tr></thead>
      <tbody>${body}</tbody>
    </table>`;
    summary();
  }

  function summary() {
    const checked = rows.filter(row => row.checked);
    const size = checked.reduce((sum, row) => sum + (row.size || 0), 0);
    const files = checked.reduce((sum, row) => sum + (row.files || 0), 0);
    $('#disk-count').textContent = checked.length
      ? `已选中 ${checked.length} 项 · ${files} 个文件 · ${fmtBytes(size)}`
      : '未选中';
  }

  function renderIfChanged() {
    const sign = rows.map(row => `${row.path}|${row.status}|${row.files}|${row.size}|${row.checked}`).join('~');
    if (sign === signature) return;
    signature = sign;
    render();
  }

  /* ---------------------------------------------------------------- 扫描 */

  async function load() {
    try {
      rows = (await rpc('disk_targets')).map(item => ({
        ...item,
        status: 'waiting',
        files: 0,
        size: 0,
        error: '',
        checked: false,
      }));
      signature = '';
      render();
      pushLog(`共发现 ${rows.length} 个可清理位置。`);
    } catch (err) {
      toast('读目标列表失败：' + (err.message || err), true);
    }
  }

  function applyState(state) {
    const items = state.items || [];
    items.forEach(item => {
      const row = rows.find(entry => entry.path === item.path);
      if (!row) return;
      row.status = item.status;
      row.files = item.files || 0;
      row.size = item.size || 0;
      row.error = item.error || '';
      if (row.status === 'done' && row.size > 0 && !row.touched) {
        // 回收站是不可恢复的个人数据，默认不勾选，必须手动选
        row.checked = row.kind !== 'recycle_bin';
        row.touched = true;
      }
    });
    paintBar(state);
    renderIfChanged();
    if (!state.running) finish(state);
  }

  function finish(state) {
    polling = false;
    if (timer) { clearTimeout(timer); timer = null; }
    $('#disk-scan').disabled = false;
    $('#disk-clean').disabled = false;
    const bad = rows.filter(row => row.status === 'done' && row.size > 0);
    const good = rows.filter(row => row.status === 'done' && row.size === 0);
    const sum = bad.reduce((total, row) => total + row.size, 0);
    const files = bad.reduce((total, row) => total + row.files, 0);
    $('#disk-count').textContent =
      `扫描完成 · 共 ${rows.length} 项 · ${bad.length} 项有可清理内容 · ${files} 个文件 · ${fmtBytes(sum)}`;
    $('#status-text').textContent = '垃圾扫描完成';
    pushLog(`扫描完成：${bad.length} 项有垃圾，${good.length} 项已经干净，合计 ${fmtBytes(sum)}。`);
    bad.forEach(row => pushLog(`  ${row.name}：${row.files} 个文件，${fmtBytes(row.size)}`));
    if (bad.length) pushLog('有可清理内容的项已默认勾选（回收站除外），检查一遍再点「清理选中项」。');
    if (bad.some(row => row.kind === 'recycle_bin')) {
      pushLog('回收站里也有内容，默认没有勾选；需要清空请手动勾选后一起清理。');
    }
  }

  async function startScan() {
    if (polling) return;
    polling = true;
    rows.forEach(row => {
      row.status = 'waiting';
      row.files = 0;
      row.size = 0;
      row.error = '';
      row.checked = false;
      row.touched = false;
    });
    signature = '';
    render();
    showBar(true);
    $('#disk-fill').style.width = '0%';
    $('#disk-scan').disabled = true;
    $('#disk-clean').disabled = true;
    $('#status-text').textContent = '正在扫描垃圾文件 …';
    pushLog('开始扫描 …');
    try {
      const first = await rpc('disk_scan_start');
      applyState(first);
      tick();
    } catch (err) {
      polling = false;
      $('#disk-scan').disabled = false;
      $('#disk-clean').disabled = false;
      showBar(false);
      pushLog('扫描失败：' + (err.message || err));
      toast('扫描失败', true);
    }
  }

  function tick() {
    if (!polling) return;
    timer = setTimeout(async () => {
      if (!polling) return;
      if ($('#page-disk').hidden) {          // 切走了就别占着轮询，回来点重新扫描
        polling = false;
        $('#disk-scan').disabled = false;
        $('#disk-clean').disabled = false;
        return;
      }
      try {
        const state = await rpc('disk_scan_state');
        applyState(state);
        if (state.running) tick();
      } catch (err) {
        polling = false;
        $('#disk-scan').disabled = false;
        $('#disk-clean').disabled = false;
        pushLog('读扫描进度失败：' + (err.message || err));
      }
    }, 300);
  }

  /* ---------------------------------------------------------------- 清理 */

  let cleaning = false;
  let cleanTimer = null;

  function showOverlay(run) {
    $('#disk-view-list').hidden = true;
    $('#disk-view-flow').hidden = false;
    $('#disk-run').hidden = !run;
    $('#disk-done').hidden = run;
  }

  function hideOverlay() {
    $('#disk-view-flow').hidden = true;
    $('#disk-view-list').hidden = false;
  }

  function groupItems(items) {
    const map = new Map();
    items.forEach(item => {
      const key = item.category || '临时文件';
      if (!map.has(key)) map.set(key, []);
      map.get(key).push(item);
    });
    return [...map.keys()].sort((a, b) => {
      const ia = CATEGORIES.indexOf(a), ib = CATEGORIES.indexOf(b);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    }).map(key => ({ key, rows: map.get(key) }));
  }

  function groupState(rows) {
    if (rows.some(r => r.status === 'error')) return 'bad';
    if (rows.some(r => r.status === 'cleaning')) return 'busy';
    if (rows.some(r => r.status === 'cancel')) return 'warn';
    if (rows.every(r => r.status === 'done')) return 'ok';
    return 'busy';
  }

  function itemRow(item) {
    let icon = '<span class="dot"></span>';
    let tail = '排队中';
    if (item.status === 'cleaning') {
      icon = '<span class="spin"></span>';
      tail = item.total ? `${item.done}/${item.total} 个项目` : '正在统计 …';
    } else if (item.status === 'done') {
      icon = '<span class="dot ok"></span>';
      tail = `${item.kind === 'recycle_bin' ? '清空' : '删除'} ${item.deleted} 个 · 释放 ${fmtBytes(item.freed || 0)}` +
        (item.failed ? ` · 跳过 ${item.failed}` : '');
    } else if (item.status === 'cancel') {
      icon = '<span class="dot warn"></span>';
      tail = `已取消（删了 ${item.deleted} 个）`;
    } else if (item.status === 'error') {
      icon = '<span class="dot bad"></span>';
      tail = '读不了：' + (item.error || '');
    }
    return `<div class="ovl-item">${icon}<span class="nm">${esc(item.name)}</span>
      <span class="tail">${esc(tail)}</span></div>`;
  }

  function paintRun(state) {
    const total = state.filesTotal || 0;
    const done = state.filesDone || 0;
    const ratio = total ? Math.round(done / total * 100)
      : Math.round((state.done || 0) / (state.total || 1) * 100);
    $('#disk-run-fill').style.width = Math.min(100, ratio) + '%';
    $('#disk-run-sub').textContent =
      `已清理 ${state.done}/${state.total} 项 · ${done} 个文件 · 释放 ${fmtBytes(state.freed || 0)} · ${state.elapsed || 0}s`;
    const groups = groupItems(state.items || []);
    $('#disk-run-list').innerHTML = groups.map(group => {
      const cls = groupState(group.rows);
      const freed = group.rows.reduce((sum, r) => sum + (r.freed || 0), 0);
      const scanned = group.rows.filter(r =>
        r.status === 'done' || r.status === 'cancel' || r.status === 'error').length;
      let meta;
      if (cls === 'busy') meta = `已扫 ${scanned}/${group.rows.length} 项 · 释放 ${fmtBytes(freed)}`;
      else if (cls === 'ok') meta = `已完成 · 释放 ${fmtBytes(freed)}`;
      else if (cls === 'warn') meta = `中断 ${group.rows.length} 项 · 释放 ${fmtBytes(freed)}`;
      else meta = '有失败项';
      const rows = group.rows.map(itemRow).join('');
      return `<div class="ovl-group">
        <div class="ovl-ghead ${cls}">
          <span class="garrow">▾</span>
          <span class="gname">${esc(group.key)}</span>
          <span class="gmeta">${meta}</span>
        </div>
        <div class="ovl-items">${rows}</div>
      </div>`;
    }).join('');
  }

  function paintDone(state) {
    showOverlay(false);
    const allItems = state.items || [];
    const onlyRecycle = allItems.length > 0 && allItems.every(item => item.kind === 'recycle_bin');
    const okItems = allItems.filter(item => item.status === 'done' && item.deleted > 0);

    const ball = $('#disk-done-ball');
    const checkSvg = '<svg viewBox="0 0 24 24" fill="none" stroke="#06120d" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg>';
    const warnSvg = '<svg viewBox="0 0 24 24" fill="none" stroke="#241a05" stroke-width="3" stroke-linecap="round"><path d="M12 6v7"/><circle cx="12" cy="17" r="1.4" fill="#241a05" stroke="none"/></svg>';
    ball.className = state.cancelled ? 'hero-ball warn' : 'hero-ball ok';
    ball.innerHTML = state.cancelled ? warnSvg : checkSvg;

    $('#disk-done-title').innerHTML = state.cancelled
      ? `已取消，删掉 <em class="num-hl warn">${state.deleted}</em> 个文件`
      : `完成 <em class="num-hl">${okItems.length}</em> 项清理，释放 <em class="num-hl">${fmtBytes(state.freed || 0)}</em>`;
    $('#disk-done-sub').textContent = state.cancelled
      ? `已处理 ${state.filesDone || 0} / 共 ${state.filesTotal || 0} 个${onlyRecycle ? '项目' : '文件'} · 用时 ${state.elapsed || 0} 秒`
      : `共处理 ${(state.deleted || 0) + (state.failed || 0)} 个${onlyRecycle ? '项目' : '文件'} · 跳过 ${state.failed || 0} 个 · 用时 ${state.elapsed || 0} 秒`;

    const blank = () => ({ clean: 0, cancel: 0, files: 0, freed: 0, skipped: 0 });
    const byCat = new Map();
    CATEGORIES.forEach(name => byCat.set(name, blank()));
    (state.items || []).forEach(item => {
      const key = item.category || '临时文件';
      if (!byCat.has(key)) byCat.set(key, blank());
      const cell = byCat.get(key);
      if (item.status === 'done' && item.deleted > 0) cell.clean += 1;
      if (item.status === 'cancel' && item.deleted > 0) cell.cancel += 1;
      cell.files += item.deleted || 0;
      cell.freed += item.freed || 0;
      cell.skipped += item.failed || 0;
    });
    const cards = [...byCat.entries()].filter(([, cell]) => cell.files || cell.clean || cell.cancel || cell.skipped);
    $('#disk-done-cards').innerHTML = (cards.length ? cards : [['临时文件', blank()]])
      .map(([name, cell]) => {
        const parts = [];
        if (cell.clean) parts.push(`清理 ${cell.clean} 项`);
        if (cell.cancel) parts.push(`中断 ${cell.cancel} 项`);
        parts.push(`释放 <em class="num-hl">${fmtBytes(cell.freed)}</em>`);
        if (cell.skipped) parts.push(`跳过 ${cell.skipped}`);
        const unit = name === '回收站' ? '个项目' : '个文件';
        return `
      <div class="ovl-card">
        <div class="t"><span class="dot ${cell.files ? 'warn' : 'ok'}"></span>${esc(name)}</div>
        <div class="v">${cell.files} ${unit}</div>
        <div class="u">${parts.join(' · ')}</div>
      </div>`;
      }).join('');
    const recycleLeft = (state.items || []).some(item => item.kind === 'recycle_bin' && item.failed);
    $('#disk-done-note').textContent = state.cancelled
      ? '清理已中断，删掉的文件不会回来；剩下的下次再清。'
      : (state.failed
        ? (recycleLeft
          ? `有 ${state.failed || 0} 个项目没能清理，回收站里剩余的项目可能正被占用，关掉相关程序后再试。`
          : `有 ${state.failed || 0} 个文件正被程序占用，跳过了。关掉相关程序再扫一遍就能清掉。`)
        : (onlyRecycle ? '没有跳过的项目。' : '没有跳过的文件。'));
  }

  async function clean() {
    const checked = rows.filter(row => row.checked);
    if (!checked.length) {
      toast('先勾选要清理的位置', true);
      return;
    }
    const size = checked.reduce((sum, row) => sum + (row.size || 0), 0);
    const files = checked.reduce((sum, row) => sum + (row.files || 0), 0);
    const hasRecycle = checked.some(row => row.kind === 'recycle_bin');
    const notes = [
      '1. 删除的是临时文件与缓存，属于不可恢复操作；',
      '2. 正在被程序占用的文件会自动跳过；',
      '3. 不会删除任何目录结构和个人资料。',
    ];
    if (hasRecycle) {
      notes.push('4. 已勾选回收站：回收站会被清空，里面的文件和文件夹将永久删除、无法恢复。');
    }
    const ok = await confirm({
      title: hasRecycle ? '确认清理（含回收站）' : '确认清理',
      body: `将清理以下 ${checked.length} 个位置中的 ${files} 个项目，预计释放 ${fmtBytes(size)}。\n\n` +
            '注意：\n' + notes.join('\n'),
      ok: hasRecycle ? '清空并清理' : '开始清理',
      danger: true,
    });
    if (!ok) return;

    cleaning = true;
    $('#disk-clean').disabled = true;
    $('#status-text').textContent = '正在清理 …';
    $('#disk-run-title').textContent = '正在清理，请稍候…';
    $('#disk-run-sub').textContent = '正在清理…';
    $('#disk-run-list').innerHTML = '';
    $('#disk-run-fill').style.width = '0%';
    $('#disk-run-cancel').disabled = false;
    showOverlay(true);
    pushLog('开始清理 …');
    try {
      const first = await rpc('disk_clean_start', checked.map(row => row.path));
      paintRun(first);
      cleanTick();
    } catch (err) {
      cleaning = false;
      hideOverlay();
      $('#disk-clean').disabled = false;
      pushLog('清理失败：' + (err.message || err));
      toast('清理失败', true);
    }
  }

  function cleanTick() {
    if (!cleaning) return;
    cleanTimer = setTimeout(async () => {
      if (!cleaning) return;
      try {
        const state = await rpc('disk_clean_state');
        paintRun(state);
        if (state.running) { cleanTick(); return; }
        cleaning = false;
        $('#disk-clean').disabled = false;
        paintDone(state);
        $('#status-text').textContent = '垃圾清理完成';
        pushLog(`清理完成：删除 ${state.deleted} 个文件，跳过 ${state.failed} 个，释放 ${fmtBytes(state.freed)}。`);
      } catch (err) {
        cleaning = false;
        hideOverlay();
        $('#disk-clean').disabled = false;
        pushLog('读清理进度失败：' + (err.message || err));
      }
    }, 300);
  }

  /* ---------------------------------------------------------------- 交互 */

  function mount() {
    $('#disk-scan').addEventListener('click', () => { startScan(); });
    $('#disk-run-list').addEventListener('click', event => {
      const head = event.target.closest('.ovl-ghead');
      if (!head) return;
      head.closest('.ovl-group').classList.toggle('folded');
    });
    $('#disk-clean').addEventListener('click', clean);
    $('#disk-run-cancel').addEventListener('click', async () => {
      $('#disk-run-cancel').disabled = true;
      $('#disk-run-title').textContent = '正在收尾 …';
      try { await rpc('disk_clean_cancel'); } catch (_) {}
    });
    $('#disk-done-ok').addEventListener('click', () => {
      hideOverlay();
      rows.forEach(row => { row.checked = false; row.touched = false; });
      startScan();
    });
    $('#disk-all').addEventListener('click', () => {
      rows.forEach(row => { if (row.status === 'done' && row.size > 0) { row.checked = true; row.touched = true; } });
      signature = '';
      render();
    });
    $('#disk-none').addEventListener('click', () => {
      rows.forEach(row => { row.checked = false; row.touched = true; });
      signature = '';
      render();
    });

    $('#disk-table').addEventListener('click', event => {
      const tr = event.target.closest('tr[data-path]');
      if (!tr) return;
      const row = rows.find(entry => entry.path === tr.dataset.path);
      if (!row || row.status !== 'done' || !row.size) return;
      if (!event.target.closest('td:first-child')) return;
      row.checked = !row.checked;
      row.touched = true;
      signature = '';
      render();
    });

    $('#disk-table').addEventListener('contextmenu', event => {
      const tr = event.target.closest('tr[data-path]');
      if (!tr) return;
      event.preventDefault();
      const item = rows.find(entry => entry.path === tr.dataset.path);
      if (!item) return;
      const menu = document.createElement('div');
      menu.style.cssText = `position:fixed;left:${event.clientX}px;top:${event.clientY}px;z-index:60;
        min-width:150px;padding:5px;border-radius:10px;background:rgba(20,24,27,.95);
        backdrop-filter:blur(18px);box-shadow:0 12px 30px rgba(0,0,0,.45)`;
      const entries = [
        ['打开该位置', () => rpc('open_path', item.path).then(() => pushLog('已打开：' + item.path)).catch(e => toast(String(e.message || e), true))],
        ['复制路径', () => navigator.clipboard.writeText(item.path).then(() => toast('已复制路径'))],
      ];
      entries.forEach(([label, action]) => {
        const node = document.createElement('div');
        node.textContent = label;
        node.style.cssText = 'padding:7px 10px;border-radius:7px;font-size:12.5px;color:#dfe6e8;cursor:pointer';
        node.addEventListener('mouseenter', () => { node.style.background = 'rgba(255,255,255,.10)'; });
        node.addEventListener('mouseleave', () => { node.style.background = 'transparent'; });
        node.addEventListener('click', () => { menu.remove(); action(); });
        menu.appendChild(node);
      });
      document.body.appendChild(menu);
      const close = ev => { if (!menu.contains(ev.target)) { menu.remove(); document.removeEventListener('mousedown', close); } };
      setTimeout(() => document.addEventListener('mousedown', close), 0);
    });
  }

  mount();
  window.PAGES.disk = {
    onShow() {
      if (rows.length && rows.some(row => row.status === 'done')) { render(); return; }
      load().then(() => startScan()).catch(() => {});
    },
    refresh() { return load().then(() => startScan()); },
  };
})();
