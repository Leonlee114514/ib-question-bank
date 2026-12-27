/* Shared wrong-book bridge: injected at the end of each subject explorer. */
(function () {
  'use strict';
  const me = document.currentScript;
  const subject = me && me.dataset ? me.dataset.subject : null;
  if (!subject || window.__IB_WRONGBOOK_BRIDGE__) return;
  window.__IB_WRONGBOOK_BRIDGE__ = true;
  const API = 'http://127.0.0.1:8931';
  const subjectNames = { chem:'化学', bio:'生物', math:'数学 AA', phys:'物理', bm:'商管 SL' };
  let active = new Set();
  let online = true;
  let currentId = null;
  let busy = false;

  const host = document.createElement('div');
  host.id = 'ib-wrongbook-dock';
  const root = host.attachShadow({ mode: 'open' });
  root.innerHTML = `
    <style>
      :host{all:initial;position:fixed;right:22px;bottom:20px;z-index:2147483000;font-family:"Segoe UI Variable Text","Segoe UI","Microsoft YaHei",system-ui,sans-serif}
      *{box-sizing:border-box}
      .dock{display:flex;align-items:center;gap:7px;padding:6px;border-radius:14px;background:rgba(17,31,37,.96);border:1px solid #38515a;box-shadow:0 12px 32px -10px rgba(0,0,0,.6);backdrop-filter:blur(10px)}
      button{appearance:none;border:1px solid #38515a;border-radius:9px;min-height:36px;padding:0 12px;font:600 12.5px/1 "Segoe UI Variable Text","Segoe UI","Microsoft YaHei",sans-serif;cursor:pointer;display:inline-flex;align-items:center;gap:6px;white-space:nowrap;transition:background .15s,border-color .15s,color .15s,transform .15s}
      button:active{transform:translateY(1px)}
      button:disabled{opacity:.45;cursor:default}
      .add{background:#1a2d34;color:#f0ede4;border-color:#3d5660}
      .add:hover:not(:disabled){border-color:#e7ab68;color:#f4c58f}
      .add.on{background:#f0bd80;color:#2a1a0a;border-color:#f0bd80}
      .open{background:#263a2e;color:#c5ead8;border-color:#3b6450}
      .open:hover{border-color:#7ecdb9;color:#effff7}
      .open.offline{background:#3a2929;color:#f0b4b4;border-color:#674141}
      .badge{font:700 10px/1 "Cascadia Mono",Consolas,monospace;min-width:17px;height:17px;padding:0 4px;border-radius:99px;background:#7ecdb9;color:#10251f;display:inline-grid;place-items:center}
      .dot{width:6px;height:6px;border-radius:50%;background:#e7ab68;display:inline-block}
      #toast{position:absolute;right:0;bottom:56px;max-width:330px;padding:9px 12px;border-radius:9px;background:#e7ab68;color:#261808;font:600 12px/1.5 "Segoe UI Variable Text","Segoe UI","Microsoft YaHei",sans-serif;box-shadow:0 10px 28px -10px #000;opacity:0;transform:translateY(5px);pointer-events:none;transition:.18s;white-space:normal}
      #toast.show{opacity:1;transform:none}
      @media(prefers-reduced-motion:reduce){*{transition:none!important}}
    </style>
    <div class="dock">
      <button type="button" class="add" id="addBtn" disabled title="先点开一道题">＋ 收录本题为错题</button>
      <button type="button" class="open" id="openBtn" title="打开五科统一的错题本"><span class="dot"></span>错题本 <span class="badge" id="cnt">0</span></button>
    </div>
    <div id="toast" role="status" aria-live="polite"></div>`;
  const mount = () => { if (!host.isConnected) document.body.appendChild(host); };
  if (document.body) mount(); else document.addEventListener('DOMContentLoaded', mount);
  const $ = id => root.getElementById(id);
  const toast = msg => { const t = $('toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(toast._tm); toast._tm = setTimeout(() => t.classList.remove('show'), 2600); };

  function readCurrent() {
    let id = null;
    if (subject === 'bm') {
      const pane = document.querySelector('#detailPane[data-qid]');
      id = pane ? pane.dataset.qid : null;
    } else {
      const el = document.querySelector('#detailInner .dhead .id');
      if (el) id = String(el.textContent || '').split(' · ')[0].trim();
    }
    if (id !== currentId) { currentId = id; paint(); }
  }
  function paint() {
    const add = $('addBtn'), cnt = $('cnt'), open = $('openBtn');
    cnt.textContent = String(active.size);
    if (!online) {
      add.disabled = true; add.textContent = '错题服务未连接'; add.classList.remove('on');
      open.classList.add('offline'); open.title = '请双击 D:\\IB-Question-Bank-v1.0.0\\启动IB题库.bat 启动本地服务';
      return;
    }
    open.classList.remove('offline'); open.title = '打开五科统一的错题本';
    add.disabled = !currentId || busy;
    if (!currentId) { add.textContent = '先点开一道题'; add.classList.remove('on'); add.title = '在题库里点开一道题后即可收录'; return; }
    const isOn = active.has(subject + ':' + currentId);
    add.classList.toggle('on', isOn);
    add.textContent = isOn ? '✓ 已收错题 · 点击移除' : '＋ 收录本题为错题';
    add.title = isOn ? '从错题本移除当前题' : '把当前题及对应答案加入错题本';
  }
  async function refresh() {
    try {
      const r = await fetch(API + '/api/wrongbook', { cache: 'no-store' });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const d = await r.json();
      active = new Set((d.items || []).map(x => x.subject + ':' + x.id));
      online = true;
    } catch (e) { online = false; }
    paint();
  }
  async function toggle() {
    if (!currentId || busy || !online) return;
    busy = true; paint();
    const key = subject + ':' + currentId;
    try {
      const r = await fetch(API + '/api/wrongbook/toggle', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ subject, id: currentId }) });
      const d = await r.json();
      if (!r.ok || !d.ok) throw new Error(d.error || '操作失败');
      if (d.active) { active.add(key); toast('已收录到错题本 · 可继续选题或打开错题本'); }
      else { active.delete(key); toast('已从错题本移除'); }
      // The API is authoritative; refresh count after the optimistic update.
      if (typeof d.total === 'number') { /* paint reads active Set */ }
    } catch (e) { toast('操作失败：' + (e.message || e)); await refresh(); }
    busy = false; paint();
  }
  $('addBtn').addEventListener('click', toggle);
  $('openBtn').addEventListener('click', () => window.open(API + '/_wrongbook/index.html?subject=' + encodeURIComponent(subject), '_blank', 'noopener'));
  const obs = new MutationObserver(() => requestAnimationFrame(readCurrent));
  const start = () => { mount(); readCurrent(); obs.observe(document.body, { childList: true, subtree: true }); refresh(); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  window.addEventListener('focus', () => { readCurrent(); refresh(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  setInterval(() => { if (!document.hidden) refresh(); }, 12000);
  window.IBWrongbookBridge = { refresh, get current(){ return currentId; } };
})();
