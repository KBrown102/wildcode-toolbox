/* 组件详情页：把旧 Tk 里「打开配置」的那一页搬进外壳。
 *
 * 数据走 /rpc/plugin_detail，改动走 /rpc/plugin_save，
 * 单个动作（测速、还原 hosts、装卸证书、右键菜单）走 /rpc/plugin_action。
 * 页面结构按 statusKind 分四种：space / shelf / accel / 其余按 id。
 */
(function () {
  const { $, esc, rpc, toast, confirm } = window.WT;

  const MODE_HINTS = {
    direct: '把测速选出的真实 IP 写进 hosts。改动最小、随时能还原；SNI 封锁期会连不上。',
    relay: '域名指向本机，由组件把 TLS 首包拆开转发到上游。不改证书、不做中间人；封锁期能连但线路会变。',
    ca: '本机 CA 当场签发该域名的证书，向上游连接不带 SNI，真实域名不出本机。要先装根证书。',
  };

  let current = null;
  let pollTimer = null;

  function stopPoll() {
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
  }

  function setStatusLine(text) {
    const node = $('#wd-status');
    if (node) node.textContent = text;
  }

  /* ------------------------------------------------------------ 打开 / 返回 */
  async function open(id) {
    stopPoll();
    let data;
    try {
      data = await rpc('plugin_detail', id);
    } catch (err) {
      toast('读取组件配置失败：' + (err.message || err), true);
      return;
    }
    if (!data || !data.ok) {
      toast((data && data.reason) || '读取失败', true);
      return;
    }
    render(data);
    $('#widget-list').hidden = true;
    $('#widget-detail').hidden = false;
    $('#status-text').textContent = '当前功能：' + data.name + ' 配置';
    $('#wd-body').scrollTop = 0;
  }

  function back() {
    stopPoll();
    $('#widget-detail').hidden = true;
    $('#widget-list').hidden = false;
    $('#status-text').textContent = '当前功能：组件中心';
    if (window.WT.reloadWidgets) window.WT.reloadWidgets(true);
  }

  /* ------------------------------------------------------------ 渲染 */
  function render(data) {
    current = data;
    $('#wd-title').textContent = (data.icon || '') + ' ' + data.name;
    $('#wd-sub').textContent = (data.category ? data.category + ' · ' : '') + (data.summary || '');
    $('#wd-version').textContent = data.version ? 'v' + data.version : '';
    $('#wd-body').innerHTML = `
      <div class="panel">
        <div class="field" style="justify-content:space-between">
          <div style="display:flex;align-items:center;gap:8px">
            <span class="k" style="min-width:auto">当前状态</span>
            <span class="note" id="wd-status">${esc(data.status)}</span>
          </div>
          <div class="switch ${data.enabled ? 'on' : ''}" id="wd-switch"
               role="switch" aria-checked="${data.enabled}"></div>
        </div>
        ${overviewHtml(data)}
      </div>
      ${panelsHtml(data)}
      <div class="panel">
        <h3>说明</h3>
        <p class="note" style="white-space:pre-wrap">${esc(data.detailDesc || data.summary || '')}</p>
        <p class="note" id="wd-note" style="min-height:1em"></p>
      </div>`;
    bind(data);
  }

  function overviewHtml(data) {
    if (data.id === 'space_watch') {
      const s = data.space || {};
      if (!s.ok) {
        return `<div class="field"><span class="k" style="min-width:auto">磁盘</span>
          <span class="note">${esc(s.reason || '读不到磁盘信息')}</span></div>`;
      }
      const used = Math.max(0, Math.min(100, 100 - Number(s.percent || 0)));
      const tone = used >= 90 ? 'full' : (used >= 75 ? 'hot' : '');
      return `<div class="field"><span class="k" style="min-width:auto">最低剩余</span>
          <span class="note">${esc(s.path)} · 剩 ${esc(s.freeText)} / 共 ${esc(s.totalText)}（剩余 ${Number(s.percent || 0).toFixed(1)}%）</span></div>
        <div class="bar" style="margin-top:6px"><i class="${tone}" style="width:${used.toFixed(1)}%"></i></div>`;
    }
    if (data.id === 'shelf') {
      const sh = data.shelf || {};
      const roots = sh.roots || [];
      return `<div class="field"><span class="k" style="min-width:auto">扫描目录</span>
        <span class="note">${roots.length ? '已配置 ' + roots.length + ' 个，便签窗口由组件自己开' : '还没有目录，加一个才会启动便签'}</span></div>`;
    }
    if (data.statusKind === 'accel') {
      const a = data.accel || {};
      const ca = a.ca || {};
      const caText = !ca.made ? '尚未生成'
        : (ca.trusted ? '已信任 · 指纹 ' + (ca.thumb || '').slice(0, 12) + '…'
          : '已生成，未装进信任库');
      const entries = a.entries || [];
      return `<div class="field"><span class="k" style="min-width:auto">hosts 条目</span>
          <span class="note">${entries.length ? '已写 ' + entries.length + ' 个域名' : '暂无条目（开开关或点测速才会写）'}</span></div>
        <div class="field"><span class="k" style="min-width:auto">根证书</span>
          <span class="note">${esc(caText)}</span></div>`;
    }
    if (data.id === 'shredder') {
      const sh = data.shredder || {};
      const cmd = String(sh.command || '');
      const exePath = (cmd.match(/"([^"]+\.exe)"/i) || [])[1] || cmd;
      const exeName = exePath ? exePath.split(/[\\/]/).pop() : '';
      return `<div class="field"><span class="k" style="min-width:auto">右键菜单</span>
        <span class="note">${sh.installed ? '已注册 · 指向 ' + esc(exeName || '当前程序') : '未注册（打开开关就装上）'}</span></div>`;
    }
    return '';
  }

  function panelsHtml(data) {
    if (data.id === 'space_watch') {
      const v = data.values || {};
      return `
      <div class="panel">
        <h3>预警参数</h3>
        <div class="field"><span class="k">预警阈值</span>
          <input class="input" id="wd-threshold" type="number" min="1" step="1"
                 value="${esc(v.thresholdGB == null ? 15 : v.thresholdGB)}" style="max-width:104px">
          <span class="note">GB · 剩余低于这个数就往托盘发提醒（6 小时冷却）</span></div>
        <div class="field"><span class="k">检查间隔</span>
          <input class="input" id="wd-interval" type="number" min="1" step="1"
                 value="${esc(v.intervalMinutes == null ? 30 : v.intervalMinutes)}" style="max-width:104px">
          <span class="note">分钟</span></div>
        <div class="row-actions">
          <button class="btn primary" data-act="save">保存并应用</button>
          <button class="btn ghost" data-act="space_check">立即检查</button>
          <span class="note">定时巡检要开组件窗口；这个外壳点「立即检查」只测当前一次</span>
        </div>
      </div>`;
    }
    if (data.id === 'shelf') {
      const v = data.values || {};
      const roots = (data.shelf && data.shelf.roots) || [];
      const rows = roots.length
        ? roots.map((path, index) => `
            <div class="item">
              <span class="lineno">${index + 1}</span>
              <span class="path" title="${esc(path)}">${esc(path)}</span>
              <button class="btn sm ghost" data-root-del="${index}">移除</button>
            </div>`).join('')
        : '<div class="item"><span class="path" style="color:var(--ink-3)">还没有扫描目录</span></div>';
      return `
      <div class="panel">
        <h3>扫描路径</h3>
        <div class="items" id="wd-roots">${rows}</div>
        <div class="row-actions">
          <button class="btn sm" data-act="addroot">添加路径…</button>
          <span class="note">每个目录开一张便签，它下面的子文件夹就是项目卡片</span>
        </div>
      </div>
      <div class="panel">
        <h3>扫描间隔与 AI</h3>
        <div class="field"><span class="k">扫描间隔</span>
          <input class="input" id="wd-interval" type="number" min="1" step="1"
                 value="${esc(v.intervalMinutes == null ? 60 : v.intervalMinutes)}" style="max-width:104px">
          <span class="note">分钟</span></div>
        <div class="field"><span class="k">AI 介绍</span>
          <div class="switch ${v.aiEnabled ? 'on' : ''}" id="wd-ai" role="switch" aria-checked="${!!v.aiEnabled}"></div>
          <span class="note">开了就在扫描时调接口写介绍和完成度，失败退回本地启发式</span></div>
        <div class="field"><span class="k">接口端点</span>
          <input class="input" id="wd-endpoint" placeholder="https://api.openai.com/v1/chat/completions"
                 value="${esc(v.aiEndpoint || '')}"></div>
        <div class="field"><span class="k">模型</span>
          <input class="input" id="wd-model" placeholder="gpt-4o-mini" value="${esc(v.aiModel || '')}">
          <span class="k" style="min-width:auto">Key</span>
          <input class="input" id="wd-key" type="password" placeholder="sk-…" value="${esc(v.aiKey || '')}"></div>
        <div class="field"><span class="k">响应格式</span>
          <div class="switch ${v.aiJsonMode ? 'on' : ''}" id="wd-json" role="switch" aria-checked="${!!v.aiJsonMode}"></div>
          <span class="note">JSON 模式；本地模型不吃这个就关掉</span></div>
      </div>
      <div class="panel">
        <h3>导出与贴角</h3>
        <div class="field"><span class="k">自动导出</span>
          <input class="input" id="wd-export" placeholder="留空 = 不自动导出"
                 value="${esc(v.autoExportPath || '')}"></div>
        <div class="field"><span class="k">便签位置</span>
          <div class="switch ${v.dockCorner ? 'on' : ''}" id="wd-dock" role="switch" aria-checked="${!!v.dockCorner}"></div>
          <span class="note">扫描后把便签窗口贴到屏幕右下角</span></div>
        <div class="row-actions">
          <button class="btn primary" data-act="save">保存并应用</button>
          <button class="btn" data-act="shelf_open">打开便签窗口</button>
          <span class="note">便签窗口跑在独立进程里；位置跑偏了点便签标题栏上的归位按钮</span>
        </div>
      </div>`;
    }
    if (data.statusKind === 'accel') {
      const v = data.values || {};
      const a = data.accel || {};
      const mode = a.mode || v.mode || 'direct';
      const entries = a.entries || [];
      const list = entries.length
        ? entries.map(item => `<div>${esc(item)}</div>`).join('')
        : '<div style="color:var(--ink-3)">暂无条目</div>';
      return `
      <div class="panel">
        <h3>加速方式</h3>
        <div class="row-actions" id="wd-modes">
          ${['direct', 'relay', 'ca'].map(key => `
            <div class="choice ${mode === key ? 'on' : ''}" data-mode="${key}">
              <i class="dot"></i>${esc({ direct: '直连 IP', relay: '分片转发', ca: '证书模式' }[key])}
            </div>`).join('')}
        </div>
        <p class="note" id="wd-mode-hint">${esc(MODE_HINTS[mode] || '')}</p>
        <div class="field"><span class="k">自动重测</span>
          <input class="input" id="wd-refresh" type="number" min="1" max="720" step="1"
                 value="${esc(v.refreshMinutes == null ? 10 : v.refreshMinutes)}" style="max-width:104px">
          <span class="note">分钟 · 到点重测换 IP，防止加速失效</span></div>
        <div class="row-actions"><button class="btn primary" data-act="save">保存并应用</button></div>
      </div>
      <div class="panel">
        <h3>hosts 映射</h3>
        <div class="maplist">${list}</div>
      </div>
      <div class="panel">
        <h3>操作</h3>
        <div class="row-actions">
          <button class="btn" data-act="test">测速并应用（直连）</button>
          <button class="btn ghost" data-act="clear">还原 hosts</button>
          <button class="btn ghost" data-act="ca_install">安装根证书</button>
          <button class="btn ghost" data-act="ca_uninstall">卸载根证书</button>
        </div>
        <p class="note" id="wd-opnote" style="min-height:1.2em"></p>
      </div>`;
    }
    if (data.id === 'shredder') {
      return `
      <div class="panel">
        <h3>右键菜单</h3>
        <div class="row-actions">
          <button class="btn" data-act="shred_open">打开粉碎窗口</button>
          <button class="btn ghost" data-act="menu_install">重新注册右键菜单</button>
          <button class="btn ghost" data-act="menu_remove">移除右键菜单</button>
        </div>
        <p class="note">开关和这两个按钮改的是同一件事：资源管理器里那条「用 WildCode 粉碎」的 verb。</p>
      </div>`;
    }
    return '';
  }

  /* ------------------------------------------------------------ 交互 */
  function bind(data) {
    const sw = $('#wd-switch');
    if (sw) sw.addEventListener('click', () => onToggle(data, sw));

    document.querySelectorAll('#wd-body [data-act]').forEach(node => {
      node.addEventListener('click', () => onAction(data, node.dataset.act, node));
    });

    document.querySelectorAll('#wd-body [data-root-del]').forEach(node => {
      node.addEventListener('click', () => removeRoot(data, Number(node.dataset.rootDel)));
    });

    if (data.statusKind === 'accel') {
      const testBtn = document.querySelector('#wd-body [data-act="test"]');
      const mode = (data.accel && data.accel.mode) || 'direct';
      if (testBtn && mode !== 'direct') disableTest(testBtn, mode);
      document.querySelectorAll('#wd-body [data-mode]').forEach(node => {
        node.addEventListener('click', () => {
          document.querySelectorAll('#wd-body [data-mode]')
            .forEach(item => item.classList.toggle('on', item === node));
          const hint = $('#wd-mode-hint');
          if (hint) hint.textContent = MODE_HINTS[node.dataset.mode] || '';
          if (testBtn) {
            if (node.dataset.mode === 'direct') {
              testBtn.disabled = false;
              testBtn.textContent = '测速并应用（直连）';
            } else {
              disableTest(testBtn, node.dataset.mode);
            }
          }
        });
      });
    }
  }

  function disableTest(button, mode) {
    button.disabled = true;
    button.textContent = '测速仅在直连模式可用';
    const note = $('#wd-opnote');
    if (note) {
      note.textContent = (mode === 'relay' ? '分片转发' : '证书模式')
        + '要组件后台常驻监听 127.0.0.1:443，这个外壳不承载后台进程，测速按钮先停用。';
    }
  }

  async function onToggle(data, node) {
    const next = !node.classList.contains('on');
    node.classList.toggle('on', next);
    node.setAttribute('aria-checked', String(next));
    try {
      const result = await rpc('plugin_save', data.id, { enabled: next });
      if (!result || !result.ok) throw new Error((result && result.reason) || '保存失败');
      current = result;
      setStatusLine(result.status);
      toast(result.message || '已保存');
      if (data.id === 'shredder') render(result);
    } catch (err) {
      node.classList.toggle('on', !next);
      node.setAttribute('aria-checked', String(!next));
      toast('保存失败：' + (err.message || err), true);
    }
  }

  function collect(data) {
    const values = {};
    if (data.id === 'space_watch') {
      values.thresholdGB = $('#wd-threshold').value;
      values.intervalMinutes = $('#wd-interval').value;
    } else if (data.id === 'shelf') {
      values.intervalMinutes = $('#wd-interval').value;
      values.aiEnabled = $('#wd-ai').classList.contains('on');
      values.aiEndpoint = $('#wd-endpoint').value;
      values.aiModel = $('#wd-model').value;
      values.aiKey = $('#wd-key').value;
      values.aiJsonMode = $('#wd-json').classList.contains('on');
      values.autoExportPath = $('#wd-export').value;
      values.dockCorner = $('#wd-dock').classList.contains('on');
      values.roots = ((current.shelf && current.shelf.roots) || []).slice();
    } else if (data.statusKind === 'accel') {
      values.refreshMinutes = $('#wd-refresh').value;
      const picked = document.querySelector('#wd-body .choice.on');
      values.mode = picked ? picked.dataset.mode : 'direct';
    }
    return values;
  }

  async function saveValues(data, values) {
    let result;
    try {
      result = await rpc('plugin_save', data.id, values);
    } catch (err) {
      toast('保存失败：' + (err.message || err), true);
      return null;
    }
    if (!result || !result.ok) {
      toast('保存失败：' + ((result && result.reason) || '未知原因'), true);
      return null;
    }
    render(result);
    toast(result.message || '已保存');
    return result;
  }

  async function onAction(data, action, node) {
    if (action === 'save') {
      await saveValues(data, collect(data));
      return;
    }
    if (action === 'space_check') {
      try {
        const result = await rpc('plugin_action', data.id, 'space_check');
        if (!result || !result.ok) throw new Error((result && result.reason) || '读取失败');
        data.space = result.space;
        render(data);
        toast('已重新读取磁盘剩余空间');
      } catch (err) {
        toast('检查失败：' + (err.message || err), true);
      }
      return;
    }
    if (action === 'addroot') {
      await addRoot(data);
      return;
    }
    if (action === 'test') {
      if ((data.accel && data.accel.mode) !== 'direct') return;
      let started;
      try {
        started = await rpc('plugin_action', data.id, 'accel_test');
      } catch (err) {
        toast('测速没起来：' + (err.message || err), true);
        return;
      }
      if (!started || !started.ok) {
        toast((started && started.reason) || '测速没起来', true);
        return;
      }
      const note = $('#wd-opnote');
      if (note) note.textContent = (started.reason || '测速中…');
      if (node) { node.disabled = true; node.textContent = '测速中…'; }
      pollTest(data);
      return;
    }
    if (action === 'clear') {
      const ok = await confirm({
        title: '还原 hosts',
        body: '把本工具写进 hosts 的这一段条目移除，其它行不动。已是证书/转发模式的话，网页会立刻回到直连。',
        ok: '移除条目', danger: true,
      });
      if (!ok) return;
      try {
        const result = await rpc('plugin_action', data.id, 'accel_clear');
        if (!result || !result.ok) throw new Error((result && result.reason) || '失败');
        data.accel = result.accel;
        render(data);
        toast(result.reason || '已移除');
      } catch (err) {
        toast('移除失败：' + (err.message || err), true);
      }
      return;
    }
    if (action === 'ca_install') {
      const ok = await confirm({
        title: '安装根证书',
        body: '要把本机生成的根证书装进当前用户的「受信任的根证书颁发机构」。'
          + '装好之后，这个工具能为 GitHub / Steam 这些域名签发临时证书，等于这台电脑能解密这些域名的 HTTPS。卸载即恢复。\n\n'
          + 'Windows 会弹一次安全警告，请点「是」。继续吗？',
        ok: '安装',
      });
      if (!ok) return;
      try {
        const result = await rpc('plugin_action', data.id, 'ca_install');
        if (!result || !result.ok) throw new Error((result && result.reason) || '安装失败');
        if (data.accel) data.accel.ca = result.ca;
        render(data);
        toast(result.reason || '根证书已安装');
      } catch (err) {
        toast('安装失败：' + (err.message || err), true);
      }
      return;
    }
    if (action === 'ca_uninstall') {
      const ok = await confirm({
        title: '卸载根证书',
        body: '从系统信任库移除后，证书模式下的网页会立刻报证书错误，需要改回直连 IP 或分片转发。继续吗？',
        ok: '卸载', danger: true,
      });
      if (!ok) return;
      try {
        const result = await rpc('plugin_action', data.id, 'ca_uninstall');
        if (!result || !result.ok) throw new Error((result && result.reason) || '卸载失败');
        if (data.accel) data.accel.ca = result.ca;
        render(data);
        toast(result.reason || '根证书已卸载');
      } catch (err) {
        toast('卸载失败：' + (err.message || err), true);
      }
      return;
    }
    if (action === 'shred_open') {
      try {
        const result = await rpc('plugin_action', data.id, 'shred_open');
        toast((result && result.reason) || '已打开粉碎窗口');
      } catch (err) {
        toast('打不开粉碎窗口：' + (err.message || err), true);
      }
      return;
    }
    if (action === 'shelf_open') {
      try {
        const result = await rpc('plugin_action', data.id, 'shelf_open');
        toast((result && result.reason) || '已打开便签窗口');
      } catch (err) {
        toast('打不开便签窗口：' + (err.message || err), true);
      }
      return;
    }
    if (action === 'menu_install' || action === 'menu_remove') {
      try {
        const result = await rpc('plugin_action', data.id, action);
        if (!result || !result.ok) throw new Error((result && result.reason) || '失败');
        data.shredder = result.shredder;
        data.enabled = action === 'menu_install';
        render(data);
        toast(result.reason || '已完成');
      } catch (err) {
        toast('操作失败：' + (err.message || err), true);
      }
    }
  }

  async function addRoot(data) {
    let result;
    try {
      result = await rpc('plugin_action', data.id, 'shelf_add_root');
    } catch (err) {
      toast('选择目录失败：' + (err.message || err), true);
      return;
    }
    if (!result || !result.ok) {
      toast((result && result.reason) || '选择目录失败', true);
      return;
    }
    const path = (result.path || '').replace(/\\/g, '/');
    if (!path) return;
    const roots = ((data.shelf && data.shelf.roots) || []).slice();
    if (roots.some(item => item.toLowerCase() === path.toLowerCase())) {
      toast('这个目录已经加过了');
      return;
    }
    roots.push(path);
    await saveValues(data, { roots });
  }

  async function removeRoot(data, index) {
    const roots = ((data.shelf && data.shelf.roots) || []).slice();
    if (index < 0 || index >= roots.length) return;
    roots.splice(index, 1);
    await saveValues(data, { roots });
  }

  /* ------------------------------------------------------------ 测速轮询 */
  function pollTest(data) {
    stopPoll();
    const tick = async () => {
      pollTimer = null;
      let state;
      try {
        state = await rpc('plugin_action', data.id, 'accel_status');
      } catch (err) {
        const note = $('#wd-opnote');
        if (note) note.textContent = '读测速状态失败：' + (err.message || err);
        return;
      }
      const test = (state && state.test) || {};
      const note = $('#wd-opnote');
      if (test.running) {
        if (note) note.textContent = '测速中…每个域名都要真发一次 HTTPS 请求，约 10~30 秒';
        pollTimer = setTimeout(tick, 1500);
        return;
      }
      if (test.error) {
        toast('测速结束：' + test.error, true);
        render(data);
        return;
      }
      toast('测速完成，写入 ' + (test.mapping || 0) + ' 个域名');
      open(data.id);
    };
    tick();
  }

  /* ------------------------------------------------------------ 出口 */
  $('#wd-back').addEventListener('click', back);
  window.WTDetail = { open: open, back: back };

  window.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !$('#widget-detail').hidden) back();
  });

  /* 支持 ?widget=github_accel 直接落到某个组件的配置页（截图与调试用） */
  const startWidget = new URLSearchParams(location.search).get('widget');
  if (startWidget) setTimeout(() => open(startWidget), 400);
})();
