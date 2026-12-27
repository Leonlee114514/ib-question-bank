/* Adds an exclusive, persistent 全部 / HL / SL switch to Chem, Bio and Math AA.
   The native explorer owns all filtering; this control operates its level facet
   buttons, so result counts, done flags, search and sorting remain in sync. */
(function () {
  'use strict';
  var me = document.currentScript;
  var subject = me && me.dataset ? me.dataset.subject : '';
  if (!subject || window.__IB_LEVEL_SWITCH__) return;
  window.__IB_LEVEL_SWITCH__ = true;
  var STORE_KEY = 'ib-level-view-' + subject;
  var top = document.querySelector('.top');
  var brand = top && top.querySelector('.brand');
  if (!top || !brand) return;
  function nativeButtons() {
    return Array.prototype.slice.call(document.querySelectorAll('#facets .fopt[data-facet="level"]'));
  }
  function num(text) { var n = parseInt(String(text || '').replace(/[^0-9]/g, ''), 10); return isNaN(n) ? 0 : n; }
  function currentMode() {
    var b = nativeButtons();
    var on = b.filter(function (x) { return x.classList.contains('on'); }).map(function (x) { return x.dataset.val; });
    if (!on.length) return 'all';
    if (on.length === 1 && on[0] === 'HL') return 'HL';
    if (on.length === 1 && on[0] === 'SL') return 'SL';
    return 'all';
  }
  var wrap = document.createElement('div');
  wrap.className = 'ib-level-switch';
  wrap.id = 'ibLevelSwitch';
  wrap.setAttribute('role', 'group');
  wrap.setAttribute('aria-label', '按 HL / SL 层次查看');
  var buttons = {};
  var options = [
    { mode: 'all', html: '<span>全部</span>' },
    { mode: 'HL', html: '<span class="lv-code">HL</span><span class="lv-count" data-count="HL"></span>' },
    { mode: 'SL', html: '<span class="lv-code">SL</span><span class="lv-count" data-count="SL"></span>' }
  ];
  wrap.innerHTML = '<span class="ib-level-title">层次</span>' + options.map(function (o) {
    return '<button type="button" class="ib-level-btn" data-level="' + o.mode + '" aria-pressed="false">' + o.html + '</button>';
  }).join('');
  brand.insertAdjacentElement('afterend', wrap);
  Array.prototype.forEach.call(wrap.querySelectorAll('.ib-level-btn'), function (b) {
    buttons[b.dataset.level] = b;
    b.addEventListener('click', function () {
      if (currentMode() === b.dataset.level) return;
      setMode(b.dataset.level, true);
    });
  });
  var allBtn = buttons.all;
  allBtn.title = '显示全部层次（含未标注层次的题目）';
  buttons.HL.title = '只看 HL（Higher Level）';
  buttons.SL.title = '只看 SL（Standard Level）';

  function sync() {
    var mode = currentMode();
    Object.keys(buttons).forEach(function (m) {
      var on = m === mode;
      buttons[m].classList.toggle('on', on);
      buttons[m].setAttribute('aria-pressed', String(on));
    });
  }
  function paintCounts() {
    var b = nativeButtons();
    var total = 0;
    b.forEach(function (x) {
      var n = num(x.querySelector('.cnt') ? x.querySelector('.cnt').textContent : '0');
      total += n;
      if (x.dataset.val === 'HL' || x.dataset.val === 'SL') {
        var el = wrap.querySelector('.lv-count[data-count="' + x.dataset.val + '"]');
        if (el) el.textContent = n.toLocaleString('zh-CN');
      }
    });
    var allCount = document.createElement('span');
    allCount.className = 'lv-count';
    allCount.textContent = total.toLocaleString('zh-CN');
    // Keep 全部 compact; count only shown if there is room (hidden by responsive CSS).
    if (!allBtn.querySelector('.lv-count')) allBtn.appendChild(allCount);
  }
  function setMode(mode, save) {
    if (mode !== 'HL' && mode !== 'SL') mode = 'all';
    var want = mode === 'all' ? {} : (function () { var x = {}; x[mode] = true; return x; })();
    nativeButtons().forEach(function (b) {
      var should = !!want[b.dataset.val];
      if (b.classList.contains('on') !== should) b.click();
    });
    if (save) { try { localStorage.setItem(STORE_KEY, mode); } catch (e) {} }
    sync();
  }
  paintCounts();
  sync();
  var saved = 'all';
  try { saved = localStorage.getItem(STORE_KEY) || 'all'; } catch (e) {}
  if (saved === 'HL' || saved === 'SL') setMode(saved, false); else sync();
  window.IBLevelSwitch = { setMode: function (m) { setMode(m, true); }, getMode: currentMode };
})();
