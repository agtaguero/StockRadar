'use strict';

(() => {
  const $ = id => document.getElementById(id);
  const api = () => window.RadarUI;
  const megabytes = bytes => (bytes / 1048576).toFixed(1) + ' MB';
  const button = (action, label, cls = 'btn') =>
    `<button type="button" class="${cls}" data-update46="${action}">${label}</button>`;
  const close = '<button type="button" data-update46="close" aria-label="关闭">' + icon('close', 18) + '</button>';
  let state, dialog, notice, chosen = 0, sending = false;

  function sidebar() {
    const target = $('openUpdate46');
    if (!target || !state) return;
    const highlight = state.available && !state.skipped;
    target.classList.toggle('has-update', highlight);
    target.firstElementChild.textContent = state.phase === 'downloading' ? '下载中' :
      state.phase === 'ready' ? '已下载' : highlight ? '有更新' : '检查更新';
    target.lastElementChild.textContent = 'v' + (highlight ? state.version : state.current);
    target.title = '当前版本 ' + state.current + ' · 查看软件更新';
  }

  function heading() {
    if (state.phase === 'checking') return '正在检查正式版…';
    if (state.phase === 'downloading') return '正在下载 ' + state.version;
    if (state.phase === 'ready') return '下载完成，校验通过';
    if (state.phase === 'cancelled') return '已取消';
    if (state.problem) return '更新暂未完成';
    if (state.available) return (state.skipped ? '已跳过 ' : '发现新版本 ') + state.version;
    if (!state.checked || !state.version) return '检查软件更新';
    return state.version === state.current ? '已是最新正式版' : '当前版本高于发布版本';
  }

  function meter() {
    const bar = $('bar46');
    if (!bar || state.phase !== 'downloading') return;
    const total = state.files[state.index].bytes;
    bar.value = state.count / total;
    $('amount46').textContent = state.count === total ? '正在校验文件…' :
      megabytes(state.count) + ' / ' + megabytes(total) + ' · ' + Math.floor(100 * bar.value) + '%';
  }

  function options() {
    const labels = state.windows ? ['安装版 EXE','免安装 ZIP'] : ['安装版 DEB','免安装 tar.gz'];
    if (state.phase === 'checking') return '<progress aria-label="正在检查" class="up-progress"></progress>';
    if (state.phase === 'downloading') {
      return `<p>${api().esc(state.files[state.index].name)}</p>
        <progress class="up-progress" id="bar46" max="1" value="0" aria-label="安装包下载进度"></progress>
        <div class="up-between"><span id="amount46"></span><span>可关闭窗口，下载会继续</span></div>`;
    }
    if (state.phase === 'ready') {
      const file = state.files[state.index];
      const tip = state.index ? '打开文件夹，将压缩包完整解压到新目录。退出旧版后启动新目录中的观潮。' :
        '安装前请备份资料，暂停重点监测和后台积累。确认后将退出观潮，打开' +
        (state.windows ? '安装程序。Windows 可能显示未知发布者。' : '系统软件包管理器。若系统未关联 DEB，请打开文件夹手动安装。');
      return `<div class="up-file">${icon('vault41',17)}${api().esc(file.name)} · ${megabytes(file.bytes)}</div>
        <p>${tip}</p><details><summary>查看文件 SHA-256</summary><code>${api().esc(file.sha256)}</code></details>`;
    }
    if (!state.available) return '<p>通过 GitHub Releases 检查正式版。仅在你选择下载后获取程序包，安装前会征求确认。</p>';
    return `<div class="up-pick" role="group" aria-label="选择下载格式">` +
      state.files.map((item, i) => `<button type="button" data-update46="pick${i}" aria-pressed="${i===chosen}">
        <strong>${labels[i]}${i===state.preferred ? '<small>推荐</small>' : ''}</strong>
        <span>${megabytes(item.bytes)} · ${i ? '解压后使用' : '使用安装程序'}</span></button>`).join('') +
      '</div><p class="up-file">' + icon('vault41',16) + '发布清单签名有效，将核对文件大小和 SHA-256。</p>';
  }

  function actions() {
    if (['checking','downloading'].includes(state.phase)) return button('cancel','取消');
    const check = button('check',state.problem ? '重试检查' : '检查更新',state.available ? 'btn' : 'primary');
    if (!state.available) return check;
    if (state.phase === 'ready') return (!state.windows && !state.index ? button('copy','复制安装命令') : check) +
      button('folder','打开文件夹',state.index ? 'primary' : 'btn') +
      (state.index ? '' : button('install','退出并安装','primary'));
    return check + (state.skipped ? '' : button('skip','跳过此版')) +
      button('download','下载更新','primary');
  }

  function render() {
    const esc = api().esc;
    const focused = dialog.querySelector(':focus')?.dataset.update46;
    dialog.innerHTML = `<div class="up-between up-head"><div><img src="icon.svg" alt="">观潮 · 软件更新</div>${close}</div>
      <section><h2 id="updateTitle46" aria-live="polite">${esc(heading())}</h2>
        <div class="up-between"><span>当前 ${esc(state.current)}　·　${state.windows ? 'Windows x64' : 'Linux amd64'}</span>
          ${button('notes','查看发布页 ↗','up-link')}</div>
        <div id="problem46" role="alert">${esc(state.problem)}</div>
        ${options()}
        <div class="up-actions">${actions()}</div>
      </section>
      <div class="up-meta"><label><input type="checkbox" id="auto46" ${state.enabled ? 'checked' : ''}>每天自动检查正式版</label>
        <span>${state.checked ? '上次成功检查 ' + esc(state.checked) : '尚无检查记录'}</span>
        <p>仅向 GitHub 请求本系统的版本清单，不发送自选、持仓、日志或设备标识。</p></div>`;
    meter();
    dialog.querySelector('[data-update46="'+focused+'"]')?.focus({preventScroll:true});
  }

  function receive(next) {
    const progressOnly = state?.phase === 'downloading' && next.phase === 'downloading' && state.enabled === next.enabled;
    if (!state || next.version !== state.version || next.phase === 'checking') chosen = next.preferred;
    state = next;
    sidebar();
    if (dialog?.open) {
      if (progressOnly) meter(); else render();
    }
    if (!state.available || state.skipped || state.phase === 'checking') notice?.remove();
    if (!state.notify || dialog?.open) return;
    notice?.remove();
    notice = document.createElement('div');
    notice.id = 'notice46';
    notice.setAttribute('role','status');
    notice.innerHTML = `<img src="icon.svg" alt=""><div><strong>${api().esc(heading())}</strong>
      <p>观潮 · GitHub 正式版</p></div>${button('open',state.phase === 'ready' ? '查看文件' : '查看更新','primary')}` +
      '<button type="button" data-update46="later" aria-label="稍后提醒">' + icon('close',16) + '</button>';
    document.body.append(notice);
  }

  async function act(action) {
    if (action === 'close') return dialog.close();
    if (action === 'pick0' || action === 'pick1') {
      chosen = Number(action.slice(-1));
      render();
      return;
    }
    if (sending) return;
    sending = true;
    try {
      if (action === 'open') {
        notice?.remove();
        receive(await api().call('updates46',{action:'status'}));
        if (!dialog) {
          dialog = document.createElement('dialog');
          dialog.id = 'update46';
          dialog.setAttribute('aria-labelledby','updateTitle46');
          document.body.append(dialog);
        }
        render();
        if (!dialog.open) dialog.showModal();
      } else if (action === 'install') {
        await api().call('install46');
      } else if (action === 'copy') {
        await api().call('copyApt46');
        $('problem46').textContent = '已复制 apt 安装命令。请先备份并退出观潮，再在终端中查看并执行。';
      } else {
        if (action === 'later') notice?.remove();
        receive(await api().call('updates46',{action, index:chosen, enabled:$('auto46')?.checked}));
      }
    } catch (err) {
      if (!dialog?.open) api().toast(err.message);
      else {
        $('problem46').textContent = err.message;
        $('auto46').checked = state.enabled;
      }
    } finally {
      sending = false;
    }
  }

  document.addEventListener('click', ev => {
    const el = ev.target.closest('[data-update46]');
    if (el) act(el.dataset.update46);
  });
  document.addEventListener('change', ev => {
    if (ev.target.id === 'auto46') act('auto');
  });
  window.updates46 = {receive, sidebar, open: () => act('open')};
})();
