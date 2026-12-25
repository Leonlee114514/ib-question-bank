(function () {
  'use strict';
  const DATA = window.IB_BM_DATA;
  if (!DATA) { document.body.innerHTML = '<p style="padding:30px">题库数据未加载。</p>'; return; }
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const norm = s => String(s || '').toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, '').replace(/[-_/–—]+/g, ' ').replace(/\s+/g, ' ').trim();
  function sessionMonth(session) {
    if (/More Papers M23/i.test(session)) return 5.5;
    if (/More Papers N22/i.test(session)) return 11.5;
    if (/November/i.test(session)) return 11;
    if (/May/i.test(session)) return 5;
    return 0;
  }

  const topics = DATA.topics;
  const byCode = Object.fromEntries(topics.map(t => [t.code, t]));
  const slTopics = topics.filter(t => t.sl);
  const slCodes = slTopics.map(t => t.code);
  const questions = DATA.questions.filter(q => q.available !== false);
  const topicCounts = {};
  const unitCounts = {};
  for (const t of slTopics) topicCounts[t.code] = questions.filter(q => q.topics.includes(t.code)).length;
  for (const u of DATA.units) { const codes = new Set(u.topics.filter(t => t.sl).map(t => t.code)); unitCounts[u.id] = questions.filter(q => q.topics.some(c => codes.has(c))).length; }

  const storage = {
    get(key, fallback) { try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback; } catch (e) { return fallback; } },
    set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) {} }
  };
  const state = {
    selected: new Set(), query: '', sort: 'new', current: null, view: 'browser', mode: 'split',
    collapsed: new Set(), done: new Set(storage.get('ib-bm-done', [])), libKind: 'all', libQuery: '',
    theme: 'dark'
  };

  // Elements
  const tree = $('#topicTree'), resultList = $('#resultList'), resultCount = $('#resultCount');
  const activeFilters = $('#activeFilters'), detailPane = $('#detailPane');
  const searchInput = $('#searchInput'), searchClear = $('#searchClear');
  const rangeFrom = $('#rangeFrom'), rangeTo = $('#rangeTo');
  const browserView = $('#browserView'), libraryView = $('#libraryView');
  const libList = $('#libList'), libSearch = $('#libSearch');
  const detail = { el: null };

  function initTheme() {
    let saved = null;
    try { saved = localStorage.getItem('ib-bm-theme'); } catch (e) {}
    if (!saved) {
      let qtheme = null;
      try { qtheme = localStorage.getItem('qbank-theme'); } catch (e) {}
      saved = qtheme === 'paper' ? 'light' : 'dark';
    }
    setTheme(saved === 'light' ? 'light' : 'dark');
  }
  function setTheme(theme) {
    state.theme = theme;
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('ib-bm-theme', theme); } catch (e) {}
    const btn = $('#themeBtn');
    if (btn) btn.innerHTML = theme === 'light'
      ? '<svg viewBox="0 0 24 24"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>'
      : '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l-1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
  }

  function unitOf(code) { return code.split('.')[0]; }
  function shortMonth(session) { return session.replace('More Papers ', '加卷 '); }

  function renderTree() {
    let html = '';
    for (const u of DATA.units) {
      const kids = u.topics.filter(t => t.sl);
      const selectedKids = kids.filter(t => state.selected.has(t.code)).length;
      const all = kids.length > 0 && selectedKids === kids.length;
      const some = selectedKids > 0 && !all;
      const collapsed = state.collapsed.has(u.id);
      html += `<section class="unit${collapsed ? ' collapsed' : ''}" data-unit="${esc(u.id)}">`;
      html += `<div class="unit-head"><button type="button" class="unit-toggle" aria-label="展开或折叠 Unit ${esc(u.id)}" aria-expanded="${!collapsed}">▾</button>`;
      html += `<input type="checkbox" class="unit-check" data-unit="${esc(u.id)}" aria-label="选择 Unit ${esc(u.id)} 整章"${all ? ' checked' : ''}${some ? ' data-indeterminate="1"' : ''}>`;
      html += `<div class="unit-label" role="button" tabindex="0" title="${esc('Unit ' + u.id + ' · ' + u.name + ' · ' + u.zh)}"><span class="unit-code">Unit ${esc(u.id)}<span class="unit-zh">${esc(u.zh)}</span></span><span class="unit-name">${esc(u.name)}</span></div>`;
      html += `<span class="unit-count" title="Unit ${esc(u.id)} 涵盖的 SL 题组">${unitCounts[u.id]}</span></div><div class="unit-body">`;
      for (const t of u.topics) {
        const isSel = state.selected.has(t.code);
        const hits = topicCounts[t.code] || 0;
        if (!t.sl) {
          html += `<div class="topic-row disabled" title="${esc(t.code + ' ' + t.title + ' — HL only，SL 不考')}"><input type="checkbox" class="topic-check" disabled aria-label="${esc(t.code + ' ' + t.title + ' HL only')}"><div class="topic-text"><span class="topic-en">${esc(t.title)}<span class="hl-tag">HL only</span></span><span class="topic-zh">${esc(t.code)} · ${esc(t.zh)} · SL 不考</span></div><span class="topic-count">—</span></div>`;
        } else {
          html += `<label class="topic-row${isSel ? ' selected' : ''}${hits ? ' has-hits' : ''}" data-code="${esc(t.code)}"><input type="checkbox" class="topic-check" data-code="${esc(t.code)}"${isSel ? ' checked' : ''}><div class="topic-text"><span class="topic-en">${esc(t.title)}</span><span class="topic-zh">${esc(t.code)} · ${esc(t.zh)}</span></div><span class="topic-count" title="${hits} 个题组">${hits}</span></label>`;
        }
      }
      html += '</div></section>';
    }
    tree.innerHTML = html;
    for (const box of $$('.unit-check[data-indeterminate]', tree)) box.indeterminate = true;
    $('#selectedCount').textContent = state.selected.size;
    $('#clearTopics').disabled = state.selected.size === 0;
  }

  function initRangeSelects() {
    const opts = slTopics.map(t => `<option value="${esc(t.code)}">${esc(t.code)} · ${esc(t.title)}</option>`).join('');
    rangeFrom.innerHTML = opts;
    rangeTo.innerHTML = opts;
    rangeFrom.value = byCode['3.2'] ? '3.2' : slCodes[0];
    rangeTo.value = byCode['4.1'] ? '4.1' : slCodes[slCodes.length - 1];
  }

  function toggleCode(code, force) {
    if (!byCode[code] || !byCode[code].sl) return;
    const on = typeof force === 'boolean' ? force : !state.selected.has(code);
    if (on) state.selected.add(code); else state.selected.delete(code);
    refreshAll();
  }
  function setUnit(unitId, on) {
    const unit = DATA.units.find(u => u.id === unitId);
    if (!unit) return;
    for (const t of unit.topics) if (t.sl) { if (on) state.selected.add(t.code); else state.selected.delete(t.code); }
    refreshAll();
  }
  function applyRange() {
    let a = slCodes.indexOf(rangeFrom.value), b = slCodes.indexOf(rangeTo.value);
    if (a < 0 || b < 0) return;
    if (a > b) { const tmp = a; a = b; b = tmp; }
    state.selected = new Set(slCodes.slice(a, b + 1));
    refreshAll();
  }
  function clearTopics() { state.selected.clear(); refreshAll(); }
  function clearSearch() { state.query = ''; searchInput.value = ''; searchClear.classList.remove('show'); refreshAll(); }
  function refreshAll() {
    renderTree();
    renderResults();
  }

  function getFiltered() {
    const terms = norm(state.query).split(' ').filter(Boolean);
    let list = questions.filter(q => {
      if (state.selected.size && !q.topics.some(c => state.selected.has(c))) return false;
      if (terms.length) { const s = q.searchIndex; if (!terms.every(t => s.includes(t))) return false; }
      return true;
    });
    const month = q => sessionMonth(q.session);
    if (state.sort === 'new') list.sort((a, b) => (b.year - a.year) || (month(b) - month(a)) || (a.paperNumber - b.paperNumber) || (a.timezone || 0) - (b.timezone || 0) || (a.number - b.number));
    else if (state.sort === 'old') list.sort((a, b) => (a.year - b.year) || (month(a) - month(b)) || (a.paperNumber - b.paperNumber) || (a.timezone || 0) - (b.timezone || 0) || (a.number - b.number));
    else if (state.sort === 'number') list.sort((a, b) => (a.number - b.number) || (b.year - a.year) || (a.paperNumber - b.paperNumber));
    return list;
  }

  function renderFilterChips() {
    let html = '';
    for (const code of slCodes) if (state.selected.has(code)) html += `<span class="filter-chip">${esc(code)}<button type="button" data-remove-code="${esc(code)}" aria-label="取消 ${esc(code)}">×</button></span>`;
    if (state.query.trim()) html += `<span class="filter-chip">搜索: ${esc(state.query.trim().slice(0, 28))}<button type="button" data-clear-query aria-label="清空搜索">×</button></span>`;
    activeFilters.innerHTML = html;
    activeFilters.hidden = !html;
  }

  function renderResults() {
    renderFilterChips();
    const list = getFiltered();
    resultCount.innerHTML = `<strong>${list.length}</strong> 个${state.selected.size || state.query.trim() ? '匹配' : ''}题组`;
    if (!list.length) {
      resultList.innerHTML = `<div class="empty-list"><div class="big">⌕</div><strong>这个范围暂时没有题组</strong><p>换一个知识点、取消关键词，或者点「清空筛选」重新开始。</p></div>`;
      state.current = null;
      renderDetail();
      return;
    }
    let html = '';
    for (const q of list) {
      const hit = state.selected.size > 0;
      const tags = q.topics.map(c => `<span class="tag${hit && state.selected.has(c) ? ' hit' : ''}" title="${esc(c + ' · ' + (byCode[c] ? byCode[c].title : ''))}">${esc(c)}</span>`).join('');
      const same = norm(q.snippet).startsWith(norm(q.displayTitle).slice(0, 36));
      const snippet = same ? '' : `<p class="q-snippet">${esc(q.snippet)}</p>`;
      html += `<button type="button" class="qrow${q.id === state.current ? ' active' : ''}" data-id="${esc(q.id)}">`;
      html += `<div class="qrow-top"><span class="q-year">${esc(q.year)} · ${esc(shortMonth(q.session))}</span><span class="q-dot">●</span><span class="q-paper">${esc(q.paperLabel)}${q.timezone ? ' · TZ' + q.timezone : ''}</span>${state.done.has(q.id) ? '<span class="q-done" title="已做"></span>' : ''}<span class="q-marks">${q.marks ? q.marks + ' 分' : '分值缺失'}</span></div>`;
      html += `<span class="q-title">${esc(q.displayTitle)}</span>${snippet}<div class="q-tags">${tags}${q.prompts.length > 1 ? `<span class="q-partcount">${q.prompts.length} 个小问</span>` : ''}</div></button>`;
    }
    resultList.innerHTML = html;
    if (!state.current || !list.some(q => q.id === state.current)) state.current = list[0].id;
    renderDetail();
  }

  function currentQuestion() { return questions.find(q => q.id === state.current); }
  function topicTags(q, clickable) {
    return q.topics.map(c => {
      const t = byCode[c];
      if (!t) return '';
      const selected = state.selected.has(c);
      const tip = c + ' · ' + t.title + (q.rationale ? ' — ' + q.rationale : '');
      if (clickable) return `<button type="button" class="tag${selected ? ' hit' : ''}" data-detail-tag="${esc(c)}" title="${esc(tip + '（点击筛选）')}">${esc(c)} · ${esc(t.title)}</button>`;
      return `<span class="tag${selected ? ' hit' : ''}" title="${esc(tip)}">${esc(c)} · ${esc(t.title)}</span>`;
    }).join('');
  }

  function renderDetail() {
    const q = currentQuestion();
    if (!q) {
      detailPane.removeAttribute('data-qid');
      detailPane.innerHTML = `<div class="detail-empty"><div class="seal"><svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5z"/><path d="M4 21.5V5.5M8 7h8M8 11h6"/></svg></div><h2>选择一道题组开始复习</h2><p>左侧可按教材目录勾选单元、小节或范围；中间结果会立即更新。点开后会并排显示原卷题目和评分标准页面。</p></div>`;
      detail.el = null;
      return;
    }
    const conf = { high: '高', medium: '中', low: '低' }[q.confidence] || '未标注';
    const done = state.done.has(q.id);
    const pCount = q.paperImages ? q.paperImages.length : 0;
    const aCount = q.msImages ? q.msImages.length : 0;
    let h = `<article><header class="detail-head"><div class="detail-badges"><span class="db year">${esc(q.year)} · ${esc(q.session)}</span><span class="db subject">${esc(q.paperLabel)}</span>${q.timezone ? `<span class="db">TZ${q.timezone}</span>` : ''}<span class="db">Question ${q.number}</span><span class="db">${q.marks ? q.marks + ' marks' : '分值缺失'}</span>${done ? '<span class="db done">已做</span>' : ''}</div>`;
    h += `<h2>${esc(q.displayTitle)}</h2><div class="detail-subline"><span>${q.prompts.length > 1 ? q.prompts.length + ' 个小问' : '单题'}</span><span class="sep"></span><span title="${esc(q.rationale || '')}">自动归类 · 置信度${esc(conf)}</span><span class="sep"></span><span>2010–2025 历年 SL 真题</span></div>`;
    h += `<div class="detail-tags">${topicTags(q, true)}</div><div class="detail-toolbar"><div class="seg" role="group" aria-label="显示方式"><button type="button" data-mode="split"${state.mode === 'split' ? ' class="active"' : ''}>并排对照</button><button type="button" data-mode="question"${state.mode === 'question' ? ' class="active"' : ''}>只看题目</button><button type="button" data-mode="answer"${state.mode === 'answer' ? ' class="active"' : ''}>只看评分标准</button></div>`;
    h += `<div class="detail-actions"><button type="button" class="btn${done ? ' done' : ''}" id="doneBtn">${done ? '✓ 已标记完成' : '标记已做'}</button><a class="btn" href="${esc(q.paperPdf)}" target="_blank" rel="noopener">原卷 PDF ↗</a><a class="btn primary" href="${esc(q.msPdf)}" target="_blank" rel="noopener">评分标准 PDF ↗</a></div></div></header>`;
    h += `<div class="compare${state.mode === 'split' ? '' : ' mode-' + state.mode}"><section class="doc-col q-col"><div class="doc-col-head"><div class="col-title"><span class="col-dot"></span>题目 · Question</div><span class="col-count">${pCount} 页 · 点击可放大</span></div><div class="pages">`;
    h += q.paperImages.map((src, i) => `<a class="page-frame" href="${esc(src)}" target="_blank" title="在新标签页放大查看"><img loading="lazy" src="${esc(src)}" alt="${esc(q.year + ' ' + q.session + ' Paper ' + q.paperNumber + ' Q' + q.number + ' 题目第 ' + (q.paperStartPage + i) + ' 页')}"></a>`).join('');
    h += `</div></section><section class="doc-col a-col"><div class="doc-col-head"><div class="col-title"><span class="col-dot"></span>评分标准 · Markscheme</div><span class="col-count">${aCount} 页 · 点击可放大</span></div>`;
    if (aCount) h += `<div class="pages">${q.msImages.map((src, i) => `<a class="page-frame" href="${esc(src)}" target="_blank" title="在新标签页放大查看"><img loading="lazy" src="${esc(src)}" alt="${esc(q.year + ' ' + q.session + ' Paper ' + q.paperNumber + ' Q' + q.number + ' 评分标准第 ' + (q.msStartPage + i) + ' 页')}"></a>`).join('')}</div>`;
    else h += `<div class="no-ms">这份试卷暂未找到对应的评分标准文件，可使用上方「原卷 PDF」查看完整试卷。</div>`;
    h += `</section></div></article>`;
    detailPane.innerHTML = h;
    detailPane.scrollTop = 0;
    detailPane.dataset.qid = q.id;
    detail.el = $('article', detailPane);
  }

  function selectQuestion(id) {
    if (state.current === id) return;
    state.current = id;
    for (const row of $$('.qrow', resultList)) row.classList.toggle('active', row.dataset.id === id);
    renderDetail();
    const row = $(`.qrow[data-id="${CSS.escape(id)}"]`, resultList);
    if (row) row.scrollIntoView({block: 'nearest'});
  }
  function toggleDone(id) {
    if (state.done.has(id)) state.done.delete(id); else state.done.add(id);
    storage.set('ib-bm-done', Array.from(state.done));
    renderResults();
    updateProgress();
  }
  function updateProgress() {
    const doneCount = questions.filter(q => state.done.has(q.id)).length;
    $('#progressText').textContent = `${doneCount} / ${questions.length}`;
    $('#progressBar').style.width = (questions.length ? doneCount / questions.length * 100 : 0) + '%';
  }

  // Events: sidebar
  tree.addEventListener('click', e => {
    const toggle = e.target.closest('.unit-toggle');
    if (toggle) {
      const unit = toggle.closest('.unit');
      const id = unit.dataset.unit;
      if (state.collapsed.has(id)) state.collapsed.delete(id); else state.collapsed.add(id);
      unit.classList.toggle('collapsed');
      toggle.setAttribute('aria-expanded', String(!unit.classList.contains('collapsed')));
      return;
    }
    if (e.target.matches('.unit-check, .topic-check')) return;
    const label = e.target.closest('.unit-label');
    if (label) {
      const id = label.closest('.unit').dataset.unit;
      const kids = DATA.units.find(u => u.id === id).topics.filter(t => t.sl).map(t => t.code);
      setUnit(id, !kids.every(c => state.selected.has(c)));
      return;
    }
    const row = e.target.closest('.topic-row');
    if (row && !row.classList.contains('disabled')) toggleCode(row.dataset.code);
  });
  tree.addEventListener('keydown', e => {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.classList.contains('unit-label')) { e.preventDefault(); e.target.click(); }
  });
  tree.addEventListener('change', e => {
    const cb = e.target;
    if (cb.classList.contains('unit-check')) setUnit(cb.dataset.unit, cb.checked);
    else if (cb.classList.contains('topic-check') && cb.dataset.code) toggleCode(cb.dataset.code, cb.checked);
  });
  $('#rangeApply').addEventListener('click', applyRange);
  $('#clearTopics').addEventListener('click', clearTopics);
  searchInput.addEventListener('input', () => { state.query = searchInput.value; searchClear.classList.toggle('show', !!state.query); renderResults(); });
  searchClear.addEventListener('click', clearSearch);
  $('#sortSelect').addEventListener('change', e => { state.sort = e.target.value; renderResults(); });
  activeFilters.addEventListener('click', e => {
    const rm = e.target.closest('[data-remove-code]');
    if (rm) { toggleCode(rm.dataset.removeCode, false); return; }
    if (e.target.closest('[data-clear-query]')) clearSearch();
  });
  resultList.addEventListener('click', e => { const row = e.target.closest('.qrow'); if (row) selectQuestion(row.dataset.id); });
  resultList.addEventListener('keydown', e => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { const rows = $$('.qrow', resultList); const i = rows.findIndex(r => r.dataset.id === state.current); if (i >= 0) { e.preventDefault(); const n = rows[Math.max(0, Math.min(rows.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))]; n.focus(); selectQuestion(n.dataset.id); } } });

  // Events: detail
  detailPane.addEventListener('click', e => {
    const modeBtn = e.target.closest('[data-mode]');
    if (modeBtn) {
      state.mode = modeBtn.dataset.mode;
      $$('.seg [data-mode]', detailPane).forEach(b => b.classList.toggle('active', b.dataset.mode === state.mode));
      const compare = $('.compare', detailPane);
      compare.classList.toggle('mode-question', state.mode === 'question');
      compare.classList.toggle('mode-answer', state.mode === 'answer');
      return;
    }
    if (e.target.closest('#doneBtn')) { toggleDone(state.current); return; }
    const tag = e.target.closest('[data-detail-tag]');
    if (tag) toggleCode(tag.dataset.detailTag);
  });

  // Theme + views
  $('#themeBtn').addEventListener('click', () => setTheme(state.theme === 'dark' ? 'light' : 'dark'));
  const viewTabs = $$('.viewtab');
  function setView(view) {
    state.view = view;
    browserView.hidden = view !== 'browser';
    libraryView.hidden = view !== 'library';
    viewTabs.forEach(b => b.classList.toggle('active', b.dataset.view === view));
    if (view === 'library') renderLibrary();
  }
  viewTabs.forEach(b => b.addEventListener('click', () => setView(b.dataset.view)));

  // Library
  const DOCS = DATA.documents || [];
  const KIND_LABEL = { paper: '试卷', markscheme: '评分标准', case_study: '案例资料', pre_release: '考前材料' };
  function renderLibrary() {
    const q = norm(state.libQuery);
    let docs = DOCS.filter(d => {
      if (state.libKind === 'paper' && d.kind !== 'paper') return false;
      if (state.libKind === 'markscheme' && d.kind !== 'markscheme') return false;
      if (state.libKind === 'case' && !['case_study', 'pre_release'].includes(d.kind)) return false;
      if (q && !norm(d.display + ' ' + d.title + ' ' + d.year + ' ' + d.session + ' ' + KIND_LABEL[d.kind]).includes(q)) return false;
      return true;
    });
    docs = docs.slice().sort((a, b) => (b.year - a.year) || (sessionMonth(b.session) - sessionMonth(a.session)) || (a.title.localeCompare(b.title)));
    const counts = { all: DOCS.length, paper: DOCS.filter(d => d.kind === 'paper').length, markscheme: DOCS.filter(d => d.kind === 'markscheme').length, case: DOCS.filter(d => ['case_study', 'pre_release'].includes(d.kind)).length };
    for (const b of $$('.lib-filter')) { b.classList.toggle('active', b.dataset.libKind === state.libKind); b.querySelector('b').textContent = counts[b.dataset.libKind] || 0; }
    if (!docs.length) { libList.innerHTML = '<div class="lib-empty">没有找到匹配的 PDF，换个关键词试试。</div>'; return; }
    const grouped = new Map();
    for (const d of docs) { if (!grouped.has(d.year)) grouped.set(d.year, []); grouped.get(d.year).push(d); }
    let html = '';
    for (const [year, items] of grouped) {
      html += `<section class="lib-year"><div class="lib-year-head"><h3>${year}</h3><span>${items.length} 份资料</span></div><div class="lib-grid">`;
      for (const d of items) {
        html += `<a class="lib-doc ${esc(d.kind)}" href="${esc(d.url)}" target="_blank" rel="noopener" title="打开 ${esc(d.title)}"><span class="doc-ico">PDF</span><span class="doc-body"><span class="doc-title">${esc(d.display)}</span><span class="doc-meta"><span class="doc-kind">${esc(KIND_LABEL[d.kind] || d.kind)}</span><span>${esc(d.session)}</span>${d.sizeMB ? `<span>${d.sizeMB} MB</span>` : ''}</span></span><span class="doc-open">↗</span></a>`;
      }
      html += '</div></section>';
    }
    libList.innerHTML = html;
  }
  libSearch.addEventListener('input', () => { state.libQuery = libSearch.value; renderLibrary(); });
  $$('.lib-filter').forEach(b => b.addEventListener('click', () => { state.libKind = b.dataset.libKind; renderLibrary(); }));

  // Global keyboard shortcuts
  document.addEventListener('keydown', e => {
    if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); if (state.view === 'browser') searchInput.focus(); else libSearch.focus(); return; }
    if (e.key.toLowerCase() === 't' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); setTheme(state.theme === 'dark' ? 'light' : 'dark'); }
    if (e.key === 'Escape' && document.activeElement === searchInput) { clearSearch(); searchInput.blur(); }
  });

  // Boot
  initTheme();
  initRangeSelects();
  $('#topTotal').textContent = DATA.meta.questionCount;
  $('#topSub').textContent = `${DATA.meta.paperCount} 套卷 · 2010–2025`;
  $('#libTotal').textContent = DOCS.length;
  $('#libDocCount').textContent = DOCS.length;
  updateProgress();
  refreshAll();
})();
