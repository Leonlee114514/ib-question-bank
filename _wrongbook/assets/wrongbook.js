(function () {
  'use strict';
  const API = 'http://127.0.0.1:8931';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const norm = s => String(s || '').toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, '').replace(/[-_/–—.]+/g, ' ').replace(/\s+/g, ' ').trim();
  const SUBJECT_ORDER = ['chem','bio','math','phys','bm'];
  const SUBJECT_ZH = {chem:'化学',bio:'生物',math:'数学 AA',phys:'物理',bm:'商管 SL'};

  const state = {
    manifest: null, catalogs: {}, index: new Map(), wrong: [], range: new Set(), picked: new Set(),
    query: '', onlyPicked: false, autoRange: true, collapsed: new Set(), loading: true, apiError: null,
    previewKey: null, busyExport: false, theme: 'light', lastExport: null
  };

  function readJSON(key, fallback) { try { const x = localStorage.getItem(key); return x ? JSON.parse(x) : fallback; } catch (e) { return fallback; } }
  function writeJSON(key, val) { try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) {} }
  function toast(msg) { const t = $('#wbToast'); t.textContent = msg; t.classList.add('show'); clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove('show'), 2600); }
  function setTheme(theme) {
    state.theme = theme === 'dark' ? 'dark' : 'light';
    document.documentElement.dataset.theme = state.theme;
    try { localStorage.setItem('ib-wb-theme', state.theme); } catch (e) {}
    $('#themeBtn').innerHTML = state.theme === 'dark'
      ? '<span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l-1.4-1.4M17.7 6.3l1.4-1.4"/></svg></span>'
      : '<span class="ico"><svg viewBox="0 0 24 24"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg></span>';
  }

  async function getJSON(url, opts) {
    const r = await fetch(url, Object.assign({ cache: 'no-store' }, opts || {}));
    let d = null;
    try { d = await r.json(); } catch (e) {}
    if (!r.ok || (d && d.ok === false)) throw new Error((d && d.error) || ('HTTP ' + r.status));
    return d;
  }

  async function loadCatalog(subject) {
    if (state.catalogs[subject]) return state.catalogs[subject];
    const d = await getJSON('/_wrongbook/catalogs/catalog-' + subject + '.json');
    state.catalogs[subject] = d;
    for (const item of d.items) state.index.set(subject + ':' + item.id, { item, meta: d.meta });
    return d;
  }

  async function refresh(fromUser) {
    if (!state.manifest) {
      try { state.manifest = await getJSON('/_wrongbook/catalogs/manifest.json'); }
      catch (e) { state.apiError = '无法读取题库目录：' + e.message; state.loading = false; render(); return; }
    }
    try {
      const d = await getJSON(API + '/api/wrongbook');
      state.apiError = null;
      const subjects = Array.from(new Set(d.items.map(x => x.subject).filter(s => SUBJECT_ORDER.includes(s))));
      await Promise.all(subjects.map(loadCatalog));
      const newWrong = [];
      for (const row of d.items) {
        const rec = state.index.get(row.subject + ':' + row.id);
        if (rec) newWrong.push({ key: row.subject + ':' + row.id, subject: row.subject, id: row.id, addedAt: row.addedAt || '', item: rec.item, meta: rec.meta });
      }
      state.wrong = newWrong;
      // Keep export choices that still exist.
      const present = new Set(state.wrong.map(w => w.key));
      for (const k of Array.from(state.picked)) if (!present.has(k)) state.picked.delete(k);
      if (state.autoRange) {
        state.range = new Set(state.wrong.map(w => w.subject + ':' + w.item.primaryUnit));
      } else if (!state.wrong.length) {
        state.range.clear();
      }
      state.loading = false;
      if (fromUser) toast('已刷新错题数据');
    } catch (e) {
      state.apiError = '错题服务未连接：' + e.message;
      state.loading = false;
    }
    render();
  }

  function counts() {
    const units = {};
    for (const w of state.wrong) for (const u of (w.item.unitKeys || [w.item.primaryUnit])) {
      const k = w.subject + ':' + u; units[k] = (units[k] || 0) + 1;
    }
    return units;
  }
  function subjectCount(subj) { return state.wrong.filter(w => w.subject === subj).length; }
  function subjectActiveUnits(subj, uc) {
    const meta = state.manifest && state.manifest.subjects.find(s => s.id === subj);
    return meta ? meta.units.filter(u => (uc[subj + ':' + u.id] || 0) > 0) : [];
  }

  function renderSidebar() {
    if (!state.manifest) { $('#subjectTree').innerHTML = ''; return; }
    const uc = counts();
    let html = '';
    for (const subj of SUBJECT_ORDER) {
      const meta = state.manifest.subjects.find(s => s.id === subj); if (!meta) continue;
      const total = subjectCount(subj);
      const active = subjectActiveUnits(subj, uc);
      const selCount = active.filter(u => state.range.has(subj + ':' + u.id)).length;
      const all = active.length > 0 && selCount === active.length;
      const some = selCount > 0 && !all;
      const collapsed = state.collapsed.has(subj);
      html += `<section class="wb-subject${collapsed ? ' collapsed' : ''}" data-subject="${subj}">`;
      html += `<div class="wb-subject-head"><button type="button" class="wb-caret" data-caret="${subj}" aria-label="展开或折叠 ${SUBJECT_ZH[subj]}" aria-expanded="${!collapsed}">▾</button><input type="checkbox" class="wb-sub-check" data-subject="${subj}" aria-label="选择 ${SUBJECT_ZH[subj]} 所有有错题的单元"${all ? ' checked' : ''}${some ? ' data-indeterminate="1"' : ''}${total ? '' : ' disabled'}><label class="wb-sub-label"><span class="wb-dot" style="background:${meta.color}"></span><span class="wb-sub-name">${esc(meta.name)}</span><span class="wb-sub-en">${esc(meta.nameEn)}</span></label><span class="wb-count${total ? ' nonzero' : ''}">${total}</span></div>`;
      html += '<div class="wb-units">';
      for (const u of meta.units) {
        const k = subj + ':' + u.id, n = uc[k] || 0, on = state.range.has(k);
        html += `<div class="wb-unit-row${on ? ' checked' : ''}${n ? '' : ' zero'}"><input type="checkbox" class="wb-unit-check" data-key="${esc(k)}" aria-label="查看 ${esc(u.label)} 的错题"${on ? ' checked' : ''}${n ? '' : ' disabled'}><label class="wb-unit-label"><span class="wb-dot" style="background:${meta.color}"></span><span class="wb-unit-text" title="${esc(u.label)}">${esc(u.label)}</span></label><span class="wb-count${n ? ' nonzero' : ''}">${n}</span></div>`;
      }
      html += '</div></section>';
    }
    const tree = $('#subjectTree'); tree.innerHTML = html;
    for (const cb of $$('.wb-sub-check[data-indeterminate]', tree)) cb.indeterminate = true;
    const activeAny = state.wrong.length > 0;
    $('#clearUnits').disabled = state.range.size === 0;
  }

  function normTerms(q) { return norm(q).split(' ').filter(Boolean); }
  function itemHaystack(w) {
    if (w._hay) return w._hay;
    const it = w.item, meta = w.meta;
    const ulabels = (it.unitKeys || []).map(uid => { const u = meta.units.find(x => x.id === uid); return u ? u.label : uid; });
    w._hay = norm([meta.name, meta.nameEn, SUBJECT_ZH[w.subject], it.id, it.title, it.subtitle, it.year, it.paper, it.level, it.questionNumber, it.topicCodes && it.topicCodes.join(' '), it.topicTitles && it.topicTitles.join(' '), ulabels.join(' '), it.answerLetter || ''].join(' '));
    return w._hay;
  }
  function shownUnit(w) {
    const keys = w.item.unitKeys || [w.item.primaryUnit];
    for (const u of keys) if (state.range.has(w.subject + ':' + u)) return u;
    return w.item.primaryUnit;
  }
  function visibleWrong() {
    const terms = normTerms(state.query);
    const list = state.wrong.filter(w => {
      if (!(w.item.unitKeys || [w.item.primaryUnit]).some(u => state.range.has(w.subject + ':' + u))) return false;
      if (state.onlyPicked && !state.picked.has(w.key)) return false;
      if (terms.length) { const h = itemHaystack(w); if (!terms.every(t => h.includes(t))) return false; }
      return true;
    });
    const subj = Object.fromEntries(SUBJECT_ORDER.map((s, i) => [s, i]));
    const unitPos = w => { const u = w.meta.units.findIndex(x => x.id === shownUnit(w)); return u < 0 ? 999 : u; };
    list.sort((a, b) => (subj[a.subject] - subj[b.subject]) || (unitPos(a) - unitPos(b)) || ((b.item.year || 0) - (a.item.year || 0)) || String(b.item.session || '').localeCompare(String(a.item.session || '')) || ((parseInt(a.item.questionNumber, 10) || 0) - (parseInt(b.item.questionNumber, 10) || 0)) || a.id.localeCompare(b.id));
    return list;
  }

  function answerChip(item) {
    switch (item.answerMode) {
      case 'letter': return `<span class="wchip answer">答案卡 · ${esc(item.answerLetter || '—')}</span>`;
      case 'image': return '<span class="wchip answer">逐题答案图</span>';
      case 'pages': return '<span class="wchip answer">评分标准页 ×' + item.answerImages.length + '</span>';
      case 'pdf_only': return '<span class="wchip answer warn">无逐题答案裁图</span>';
      default: return '<span class="wchip answer warn">答案待核对</span>';
    }
  }
  function modeText(item) {
    return {letter:'选择题标准答案字母 ' + (item.answerLetter || '—'),image:'逐题答案裁图',pages:'评分标准原始页面 ×' + item.answerImages.length,pdf_only:'原档案无逐题答案裁图',missing:'原档案无答案'}[item.answerMode] || '答案待核对';
  }

  function cardHTML(w) {
    const it = w.item, meta = w.meta, picked = state.picked.has(w.key);
    const units = (it.unitKeys || [it.primaryUnit]).map(u => { const x = meta.units.find(z => z.id === u); return x ? x.label : u; });
    const chips = units.map(u => `<span class="wchip">${esc(u)}</span>`).join('') + answerChip(it);
    return `<article class="wcard${picked ? ' picked' : ''}" data-key="${esc(w.key)}">
      <div class="wcard-check"><input type="checkbox" class="wb-item-check" data-key="${esc(w.key)}" aria-label="选择此错题用于导出"${picked ? ' checked' : ''}></div>
      <button type="button" class="wthumb" data-preview="${esc(w.key)}" title="预览题目与对应答案"><img loading="lazy" src="${esc(it.qImage)}" alt="题目缩略图"><span>预览</span></button>
      <div class="wbody"><div class="wmeta"><span class="year">${esc(it.year || '—')}</span><span>·</span><span>${esc(it.paper || '')}</span>${it.level ? `<span>· ${esc(it.level)}</span>` : ''}${it.questionNumber ? `<span>· Q${esc(it.questionNumber)}</span>` : ''}</div>
        <h4 class="wtitle" title="${esc(it.title)}">${esc(it.title)}</h4><p class="wsub">${esc(it.subtitle || it.id)}</p><div class="wchips">${chips}</div></div>
      <div class="wcard-actions"><button type="button" class="mini-act" data-preview="${esc(w.key)}" title="预览题目与对应答案" aria-label="预览">↗</button><button type="button" class="mini-act remove" data-remove="${esc(w.key)}" title="移出错题本" aria-label="移出错题本">×</button></div>
    </article>`;
  }

  function renderList(vis) {
    const box = $('#wrongList');
    if (state.loading) { box.innerHTML = '<div class="w-loading">正在读取错题本…</div>'; return; }
    if (!state.wrong.length) {
      box.innerHTML = `<div class="w-empty"><div class="empty-ico"><svg viewBox="0 0 24 24"><path d="M5 4h11l3 3v13H5z"/><path d="M8 10h8M8 14h6"/><path d="M18 6v4h-4"/></svg></div><h2>错题本还是空的，去收录第一道错题吧。</h2><p>打开任意一科的题库，点开一道做错的题，点页面右下角的 <b>＋ 收录本题为错题</b>。题目和答案会在导出时自动配对，不需要手动存图。</p><div class="steps"><span class="step">1　打开一科题库</span><span class="step">2　点开错题</span><span class="step">3　点击右下角「收录本题」</span><span class="step">4　回到这里勾选并导出 PDF</span></div><a class="btn primary big" href="/index.html">去五科题库选题 →</a></div>`;
      return;
    }
    if (!vis.length) {
      box.innerHTML = `<div class="w-empty"><div class="empty-ico"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5M8 11h6"/></svg></div><h2>${state.onlyPicked ? '当前范围里还没有勾选的题' : state.query.trim() ? '没有找到匹配的错题' : '当前勾选的单元里没有错题'}</h2><p>${state.onlyPicked ? '取消「只看已勾选导出的题」，或者先勾选题目。' : state.query.trim() ? '换一个关键词，或者清空搜索。' : '可以点击左侧「全选所有单元」查看全部错题。'}</p><button type="button" class="btn" id="emptyResetView">显示全部错题</button></div>`;
      const b = $('#emptyResetView'); if (b) b.onclick = () => { state.onlyPicked = false; state.query = ''; $('#searchInput').value = ''; $('#onlyPicked').checked = false; state.autoRange = true; const uc = counts(); state.range = new Set(state.wrong.map(w => w.subject + ':' + w.item.primaryUnit)); render(); };
      return;
    }
    let html = '';
    for (const subj of SUBJECT_ORDER) {
      const items = vis.filter(w => w.subject === subj); if (!items.length) continue;
      const meta = items[0].meta;
      html += `<section class="wb-group" data-subject="${subj}"><div class="wb-group-head"><span class="wb-group-dot" style="background:${meta.color}"></span><h2>${esc(meta.name)}</h2><span class="en">${esc(meta.nameEn)}</span><span class="gcount">当前 ${items.length}</span><span class="fill"></span><button type="button" class="btn ghost" data-group-pick="more" data-subject="${subj}">选择此科当前显示</button></div>`;
      for (const u of meta.units) {
        const unitItems = items.filter(w => shownUnit(w) === u.id); if (!unitItems.length) continue;
        html += `<div class="unit-block"><div class="unit-head"><span class="u-dot" style="background:${meta.color}"></span><h3>${esc(u.label)}</h3><span class="ucount">${unitItems.length} 错题</span><span class="fill"></span><button type="button" class="linkbtn" data-unit-pick="all" data-subject="${subj}" data-unit="${esc(u.id)}">选本单元全部错题</button><button type="button" class="linkbtn" data-unit-pick="none" data-subject="${subj}" data-unit="${esc(u.id)}">取消本单元</button></div><div class="cards">${unitItems.map(cardHTML).join('')}</div></div>`;
      }
      html += '</section>';
    }
    box.innerHTML = html;
  }

  function updateStats(vis) {
    $('#statTotal').textContent = state.wrong.length; $('#statVisible').textContent = vis.length; $('#statPicked').textContent = state.picked.size; $('#statAnswer').textContent = vis.filter(w => w.item.hasAnswer).length;
    $('#topTotal').textContent = state.wrong.length; $('#topVisible').textContent = vis.length; $('#topPicked').textContent = state.picked.size;
    $('#pickedCount').textContent = state.picked.size; $('#visibleInline').textContent = vis.length; $('#exportBtnCount').textContent = state.picked.size ? '（' + state.picked.size + '）' : '';
    $('#openExportBtn').disabled = state.picked.size === 0;
    $('#pickVisibleBtn').disabled = vis.length === 0; $('#pickAllBtn').disabled = state.wrong.length === 0; $('#clearPickedBtn').disabled = state.picked.size === 0;
  }

  function render() {
    renderSidebar();
    const vis = !state.loading && !state.apiError ? visibleWrong() : [];
    updateStats(vis);
    const err = $('#apiError');
    if (state.apiError) { err.hidden = false; err.innerHTML = `<b>无法连接错题服务。</b> 请确认已通过 <code>启动IB题库.bat</code> 启动本地服务（127.0.0.1:8931）。<br><small>${esc(state.apiError)}</small>`; } else err.hidden = true;
    renderList(vis);
  }

  // Events: sidebar
  $('#subjectTree').addEventListener('click', e => {
    const caret = e.target.closest('[data-caret]');
    if (caret) { const s = caret.dataset.caret; if (state.collapsed.has(s)) state.collapsed.delete(s); else state.collapsed.add(s); renderSidebar(); return; }
    if (e.target.matches('input')) return;
    const sub = e.target.closest('.wb-sub-label');
    if (sub) {
      const s = sub.closest('.wb-subject').dataset.subject, uc = counts(), active = subjectActiveUnits(s, uc).map(u => s + ':' + u.id);
      const all = active.length && active.every(k => state.range.has(k));
      active.forEach(k => all ? state.range.delete(k) : state.range.add(k));
      state.autoRange = false; render(); return;
    }
    const unit = e.target.closest('.wb-unit-label');
    if (unit) {
      const row = unit.closest('.wb-unit-row'), cb = $('input', row); if (!cb.disabled) { const k = cb.dataset.key; if (state.range.has(k)) state.range.delete(k); else state.range.add(k); state.autoRange = false; render(); }
    }
  });
  $('#subjectTree').addEventListener('change', e => {
    const cb = e.target;
    if (cb.classList.contains('wb-unit-check')) { if (cb.checked) state.range.add(cb.dataset.key); else state.range.delete(cb.dataset.key); state.autoRange = false; render(); }
    else if (cb.classList.contains('wb-sub-check')) {
      const s = cb.dataset.subject, active = subjectActiveUnits(s, counts());
      active.forEach(u => { if (cb.checked) state.range.add(s + ':' + u.id); else state.range.delete(s + ':' + u.id); });
      state.autoRange = false; render();
    }
  });
  $('#selectAllUnits').addEventListener('click', () => { state.autoRange = true; state.range = new Set(state.wrong.map(w => w.subject + ':' + w.item.primaryUnit)); render(); });
  $('#clearUnits').addEventListener('click', () => { state.autoRange = false; state.range.clear(); render(); });

  // Events: selection / search
  $('#searchInput').addEventListener('input', e => { state.query = e.target.value; render(); });
  $('#onlyPicked').addEventListener('change', e => { state.onlyPicked = e.target.checked; render(); });
  $('#pickVisibleBtn').addEventListener('click', () => { const vis = visibleWrong(); vis.forEach(w => state.picked.add(w.key)); if (vis.length) toast('已勾选当前显示的 ' + vis.length + ' 道错题'); render(); });
  $('#pickAllBtn').addEventListener('click', () => { state.wrong.forEach(w => state.picked.add(w.key)); if (state.wrong.length) toast('已勾选全部 ' + state.wrong.length + ' 道错题'); render(); });
  $('#clearPickedBtn').addEventListener('click', () => { state.picked.clear(); render(); });
  $('#refreshBtn').addEventListener('click', () => refresh(true));
  $('#themeBtn').addEventListener('click', () => setTheme(state.theme === 'light' ? 'dark' : 'light'));
  $('#openExportBtn').addEventListener('click', openExport);

  $('#wrongList').addEventListener('change', e => {
    if (e.target.classList.contains('wb-item-check')) { const k = e.target.dataset.key; if (e.target.checked) state.picked.add(k); else state.picked.delete(k); render(); }
  });
  $('#wrongList').addEventListener('click', async e => {
    const pv = e.target.closest('[data-preview]'); if (pv) { openPreview(pv.dataset.preview); return; }
    const rm = e.target.closest('[data-remove]'); if (rm) { await removeWrong(rm.dataset.remove); return; }
    const up = e.target.closest('[data-unit-pick]');
    if (up) { const subject = up.dataset.subject, unitId = up.dataset.unit; const targets = state.wrong.filter(w => w.subject === subject && (w.item.unitKeys || [w.item.primaryUnit]).includes(unitId)); targets.forEach(w => up.dataset.unitPick === 'all' ? state.picked.add(w.key) : state.picked.delete(w.key)); toast(up.dataset.unitPick === 'all' ? '已选择该单元全部 ' + targets.length + ' 道错题' : '已取消该单元选择'); render(); return; }
    const gp = e.target.closest('[data-group-pick]'); if (gp) { const subject = gp.dataset.subject; const keys = new Set(visibleWrong().filter(w => w.subject === subject).map(w => w.key)); state.wrong.filter(w => w.subject === subject && keys.has(w.key)).forEach(w => state.picked.add(w.key)); toast('已选择该科当前显示的全部错题'); render(); }
  });

  async function removeWrong(key) {
    const w = state.wrong.find(x => x.key === key); if (!w) return;
    try {
      await getJSON(API + '/api/wrongbook/remove', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ subject: w.subject, id: w.id }) });
      state.wrong = state.wrong.filter(x => x.key !== key); state.picked.delete(key); toast('已移出错题本'); if (state.previewKey === key) closeModal('previewModal'); render();
    } catch (e) { toast('移出失败：' + e.message); }
  }

  // Preview modal
  function unitsOf(w) { return (w.item.unitKeys || [w.item.primaryUnit]).map(id => { const u = w.meta.units.find(x => x.id === id); return u ? u.label : id; }); }
  function openPreview(key) {
    const w = state.wrong.find(x => x.key === key); if (!w) return;
    state.previewKey = key;
    const it = w.item;
    $('#previewTitle').textContent = `${w.meta.name} · Q${it.questionNumber || ''}`;
    $('#previewSubtitle').textContent = `${it.subtitle || ''}　·　${it.id}`;
    const qimgs = it.questionImagesAll || [it.qImage];
    let answer = '';
    if (it.answerMode === 'letter') answer = `<div class="letter-card"><small>选择题标准答案 · ANSWER KEY</small><b>${esc(it.answerLetter || '—')}</b><span>由题库记录的标准答案字母生成；导出时自动渲染为答案卡图片。</span></div>`;
    else if (it.answerMode === 'image' || it.answerMode === 'pages') answer = `<div class="pimgs">${(it.answerImages || []).map((u, i) => `<a class="pimg-link" href="${esc(u)}" target="_blank" title="在新标签中打开原图"><img loading="lazy" src="${esc(u)}" alt="参考答案 ${i + 1}"></a>`).join('')}</div><p class="pcol-note">${esc(it.answerNote || (it.answerMode === 'pages' ? '评分标准原始页面，可能包含相邻题目的评分要点。' : ''))}</p>`;
    else answer = `<div class="placeholder-card"><b>原档案没有逐题答案裁图或答案字母</b>导出时会附一张明确标注的占位提示卡，不会编造答案。${it.answerPdf ? `<code>${esc(it.answerPdf)}</code>` : ''}</div>`;
    $('#previewBody').innerHTML = `<div class="preview-meta"><span class="pmeta">${esc(w.meta.name)}</span><span class="pmeta">${esc(it.year || '')}</span>${unitsOf(w).map(u => `<span class="pmeta">${esc(u)}</span>`).join('')}<span class="pmeta ${it.hasAnswer ? 'answer' : 'warn'}">${esc(modeText(it))}</span></div><div class="preview-cols"><section class="pcol"><h3>题目${qimgs.length > 1 ? ' · ' + qimgs.length + ' 页' : ''}</h3><div class="pimgs">${qimgs.map((u, i) => `<a class="pimg-link" href="${esc(u)}" target="_blank" title="在新标签中打开原图"><img loading="lazy" src="${esc(u)}" alt="题目 ${i + 1}"></a>`).join('')}</div></section><section class="pcol answer"><h3>对应答案 · ${esc(modeText(it))}</h3>${answer}</section></div>`;
    $('#previewToPick').textContent = state.picked.has(key) ? '从导出选择中移除' : '加入导出选择';
    openModal('previewModal');
  }
  $('#previewToPick').addEventListener('click', () => { const k = state.previewKey; if (!k) return; if (state.picked.has(k)) state.picked.delete(k); else state.picked.add(k); render(); openPreview(k); });
  $$('[data-close]').forEach(b => b.addEventListener('click', () => closeModal(b.dataset.close)));
  $$('.modal').forEach(m => m.addEventListener('mousedown', e => { if (e.target === m && !(m.id === 'exportModal' && state.busyExport)) closeModal(m.id); }));
  function openModal(id) { $('#' + id).hidden = false; document.body.classList.add('modal-open'); const focus = $('#' + id + ' .modal-close'); if (focus) focus.focus(); }
  function closeModal(id) { if (id === 'exportModal' && state.busyExport) return; $('#' + id).hidden = true; document.body.classList.toggle('modal-open', $$('.modal').some(m => !m.hidden)); }
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { const open = $$('.modal').find(m => !m.hidden); if (open) closeModal(open.id); }
    if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); $('#searchInput').focus(); }
    if (e.key.toLowerCase() === 't' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) setTheme(state.theme === 'light' ? 'dark' : 'light');
  });

  // Export modal
  function bySubjectCounts(keys) { const out = {}; keys.forEach(k => { const w = state.wrong.find(x => x.key === k); if (w) out[w.subject] = (out[w.subject] || 0) + 1; }); return out; }
  function openExport() {
    if (!state.picked.size) return;
    const counts = bySubjectCounts(Array.from(state.picked));
    const chips = SUBJECT_ORDER.filter(s => counts[s]).map(s => { const m = state.manifest.subjects.find(x => x.id === s); return `<span class="chip-sub"><i style="background:${m.color}"></i>${esc(m.name)} <b>${counts[s]}</b></span>`; }).join('');
    const missing = state.wrong.filter(w => state.picked.has(w.key) && !w.item.hasAnswer).length;
    state.lastExport = null; state.busyExport = false;
    $('#exportBody').innerHTML = `<div class="export-summary"><b>${state.picked.size}</b> 道错题已选中，跨 ${Object.keys(counts).length} 个科目。<div class="chips">${chips}</div></div>
      <div class="form-row"><label class="form-title" for="exportTitleInput">封面标题</label><input id="exportTitleInput" type="text" maxlength="90" value="错题本 · 精选错题与参考答案"></div>
      <div class="form-row"><label class="form-title">拼卷顺序</label><div class="radio-cards"><label class="radio-card"><input type="radio" name="layout" value="paired" checked><b>题目后紧跟对应答案</b><span>Q1 → A1 → Q2 → A2 … 每题独立成组，方便边做边核对。</span></label><label class="radio-card"><input type="radio" name="layout" value="two_sections"><b>先全部题目，再全部答案</b><span>Part 1 只放题目，Part 2 按同样顺序统一放答案，适合先整套重做。</span></label></div></div>
      <label class="opt-line"><input type="checkbox" id="includeCover" checked><span>生成封面<small>标题、生成日期、题目总数、各科数量与装订顺序。</small></span></label>
      <label class="opt-line"><input type="checkbox" id="buildPdf" checked><span>同时生成本地 A4 PDF<small>内置渲染器直接排版成可打印 PDF；取消勾选则只导出图片 + manifest.json + Agent 说明，交给外部 Agent 拼卷。</small></span></label>
      ${missing ? `<div class="result-warn" style="margin-top:8px">所选中有 ${missing} 题在原档案里没有逐题答案裁图 / 答案字母。导出会保留这些题，并附上明确占位提示卡；不会编造答案。</div>` : ''}
      <div class="export-note">交接包会按题目顺序生成 <code>images/questions</code> 与 <code>images/answers</code>，并写入 <code>manifest.json</code>（每题的题图、答案图路径、所属单元、来源元数据、PDF 排版指令）与 <code>README_FOR_AGENT.md</code>（可直接复制给外部 Agent 的提示词）。</div>`;
    $('#exportFoot').innerHTML = `<button type="button" class="btn" id="exportCancel">取消</button><button type="button" class="btn gold big" id="startExport">开始打包 <span id="pdfOptLabel">并生成 PDF</span></button>`;
    $('#exportCancel').onclick = () => closeModal('exportModal');
    $('#startExport').onclick = startExport;
    openModal('exportModal');
  }
  async function startExport() {
    if (state.busyExport) return;
    const keys = orderedSelected();
    const payload = { items: keys.map(k => { const [s, ...rest] = k.split(':'); return { subject: s, id: rest.join(':') }; }), title: $('#exportTitleInput').value.trim() || '错题本 · 精选错题与参考答案', layout: ($('input[name=layout]:checked') || {}).value || 'paired', includeCover: $('#includeCover').checked, buildPdf: $('#buildPdf').checked };
    state.busyExport = true;
    $('#exportBody').innerHTML = `<div class="export-progress"><div class="spinner"></div><b>正在收集题图与对应答案并打包…</b><p style="margin-top:7px">${keys.length} 道错题。${payload.buildPdf ? '内置渲染器正在拼成 PDF，题量较多时请稍等。' : '不生成内置 PDF，只整理交接包。'}</p></div>`;
    $('#exportFoot').innerHTML = '<span style="margin-right:auto;color:var(--muted);font-size:11px">服务端正在工作，请勿关闭窗口…</span>';
    try {
      const res = await getJSON(API + '/api/export', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      state.busyExport = false; state.lastExport = res; renderExportSuccess(res);
    } catch (e) {
      state.busyExport = false;
      $('#exportBody').innerHTML = `<div class="export-error"><b>导出失败：</b>${esc(e.message || e)}</div>`;
      $('#exportFoot').innerHTML = '<button type="button" class="btn" id="exportBack">返回设置</button>';
      $('#exportBack').onclick = openExport;
    }
  }
  function orderedSelected() {
    const picked = state.wrong.filter(w => state.picked.has(w.key));
    picked.sort((a, b) => (SUBJECT_ORDER.indexOf(a.subject) - SUBJECT_ORDER.indexOf(b.subject)) || (a.meta.units.findIndex(u => u.id === shownUnit(a)) - b.meta.units.findIndex(u => u.id === shownUnit(b))) || ((b.item.year || 0) - (a.item.year || 0)) || String(b.item.session || '').localeCompare(String(a.item.session || '')) || ((parseInt(a.item.questionNumber, 10) || 0) - (parseInt(b.item.questionNumber, 10) || 0)) || a.id.localeCompare(b.id));
    return picked.map(w => w.key);
  }
  function renderExportSuccess(r) {
    const counts = Object.entries(r.bySubject || {}).map(([s, n]) => `<span class="chip-sub"><i style="background:${(state.manifest.subjects.find(x => x.id === s) || {}).color || '#888'}"></i>${esc(SUBJECT_ZH[s] || s)} <b>${n}</b></span>`).join('');
    const pdfLink = r.pdf_url ? `<a class="btn gold big" href="${esc(r.pdf_url)}" target="_blank" rel="noopener">打开生成的 PDF ↗</a>` : '';
    $('#exportBody').innerHTML = `<div class="export-result"><h3>✓ 交接包已生成${r.pdf_url ? '，PDF 也拼好了' : ''}</h3><p>题目、对应答案、评分标准页与清单已经按顺序整理完毕。</p><div class="export-summary"><b>${r.total}</b> 道题 · ${r.withAnswer} 道有逐题答案图 / 答案卡${r.missingAnswer ? `，<b style="color:var(--gold)">${r.missingAnswer}</b> 道无逐题答案（已附占位提示）` : ''}<div class="chips">${counts}</div></div><div class="result-box"><b>导出文件夹</b><span class="result-path">${esc(r.folder)}</span></div><div class="result-actions">${pdfLink}<a class="btn big" href="${esc(r.zip_url)}" download>下载 ZIP 交接包（含图片与清单）</a><button type="button" class="btn" id="copyFolder">复制文件夹路径</button><a class="btn ghost" href="${esc(r.manifest_url)}" target="_blank" rel="noopener">查看 manifest.json</a></div>${r.missingAnswer ? '<div class="result-warn">占位提示卡只说明“档案无逐题答案”，不是答案。建议核对原评分标准 PDF；对外部 Agent 的说明已写入交接包。</div>' : ''}<div class="result-details"><details><summary>外部 Agent 怎么用这个交接包？</summary><p>把 ZIP 或文件夹交给外部 Agent，并让它先读 <code>README_FOR_AGENT.md</code> 和 <code>manifest.json</code>。清单的 <code>items[].index</code> 是题目顺序，<code>questionImages[].path</code> 是题图，<code>answer.images[].path</code> 是对应答案图，<code>pdfRequest.layout</code> 是排版顺序。外部 Agent 不需要再访问题库或猜图片在哪；即使关闭内置 PDF，也能仅凭交接包重新拼出 PDF。</p></details></div></div>`;
    $('#exportFoot').innerHTML = '<button type="button" class="btn primary big" id="exportDoneBtn">完成，返回错题本</button>';
    $('#exportDoneBtn').onclick = () => { state.busyExport = false; closeModal('exportModal'); render(); };
    const cp = $('#copyFolder'); if (cp) cp.onclick = async () => { try { await copyText(r.folder); toast('文件夹路径已复制'); } catch (e) { toast('复制失败，请手动选择路径文本'); } };
  }
  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return; }
    const ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0'; document.body.appendChild(ta); ta.select(); const ok = document.execCommand('copy'); ta.remove(); if (!ok) throw new Error('copy failed');
  }

  // Boot
  try { setTheme(localStorage.getItem('ib-wb-theme') || 'light'); } catch (e) { setTheme('light'); }
  const params = new URLSearchParams(location.search);
  const asked = params.get('subject');
  (async () => {
    try {
      state.manifest = await getJSON('/_wrongbook/catalogs/manifest.json');
      const d = await getJSON(API + '/api/wrongbook');
      const subjects = Array.from(new Set(d.items.map(x => x.subject).filter(s => SUBJECT_ORDER.includes(s))));
      await Promise.all(subjects.map(loadCatalog));
      const newWrong = [];
      for (const row of d.items) { const rec = state.index.get(row.subject + ':' + row.id); if (rec) newWrong.push({ key: row.subject + ':' + row.id, subject: row.subject, id: row.id, addedAt: row.addedAt || '', item: rec.item, meta: rec.meta }); }
      state.wrong = newWrong;
      if (asked && SUBJECT_ORDER.includes(asked) && state.wrong.some(w => w.subject === asked)) {
        state.autoRange = false; state.range = new Set(state.wrong.filter(w => w.subject === asked).map(w => w.subject + ':' + w.item.primaryUnit));
      } else { state.autoRange = true; state.range = new Set(state.wrong.map(w => w.subject + ':' + w.item.primaryUnit)); }
      state.loading = false; render();
    } catch (e) { state.apiError = String(e.message || e); state.loading = false; render(); }
  })();
  window.addEventListener('focus', () => { if (!state.busyExport) refresh(false); });
  setInterval(() => { if (!document.hidden && !state.busyExport) refresh(false); }, 15000);
})();
