/*
 * TeleScope motion layer.
 * Pure progressive enhancement: it only observes the DOM that app.js renders
 * and adds animation, progress visuals and keyboard conveniences. If this file
 * fails to load, the app keeps working with static styling.
 */
(() => {
  'use strict';

  const doc = document;
  const root = doc.documentElement;
  const $ = (selector, scope = doc) => scope.querySelector(selector);
  const $$ = (selector, scope = doc) => [...scope.querySelectorAll(selector)];
  const motionQuery = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  const reduced = () => Boolean(motionQuery && motionQuery.matches);
  const nf = new Intl.NumberFormat('zh-CN');
  const PHASE_PERIOD = 1600;
  const phase = () => -(performance.now() % PHASE_PERIOD) + 'ms';
  root.classList.add('motion-ready');

  /* ---------- helpers ---------- */
  function playOnce(element, className) {
    element.classList.remove(className);
    void element.offsetWidth;
    element.classList.add(className);
    const done = (event) => {
      if (event.target !== element) return;
      element.classList.remove(className);
      element.removeEventListener('animationend', done);
    };
    element.addEventListener('animationend', done);
  }

  const tweens = new WeakMap();
  function tweenNumber(element, to, render) {
    let tween = tweens.get(element);
    if (!tween) { tween = { current: 0, raf: 0 }; tweens.set(element, tween); }
    cancelAnimationFrame(tween.raf);
    const from = tween.current;
    if (reduced() || from === to) { tween.current = to; element.textContent = render(to); return; }
    const duration = Math.min(1100, 380 + Math.log10(Math.abs(to - from) + 1) * 190);
    const start = performance.now();
    const step = (now) => {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 4);
      tween.current = from + (to - from) * eased;
      element.textContent = render(Math.round(tween.current));
      if (t < 1) tween.raf = requestAnimationFrame(step);
      else tween.current = to;
    };
    tween.raf = requestAnimationFrame(step);
  }
  function resetTween(element) {
    const tween = tweens.get(element);
    if (tween) { cancelAnimationFrame(tween.raf); tween.current = 0; }
  }

  /* ---------- count-up numbers ---------- */
  function watchCountUp(element) {
    let written = null;
    const sync = () => {
      const text = element.textContent;
      if (text === written) return;
      const match = text.match(/\d[\d,]*/);
      if (!match) { resetTween(element); written = null; return; }
      const value = Number(match[0].replace(/,/g, ''));
      if (!Number.isFinite(value)) return;
      const prefix = text.slice(0, match.index);
      const suffix = text.slice(match.index + match[0].length);
      tweenNumber(element, value, (v) => { written = prefix + nf.format(v) + suffix; return written; });
    };
    new MutationObserver(sync).observe(element, { childList: true, characterData: true, subtree: true });
    sync();
  }
  $$('[data-countup]').forEach(watchCountUp);

  /* ---------- soft "text changed" feedback for status lines ---------- */
  function watchTextBump(element) {
    let last = element.textContent;
    new MutationObserver(() => {
      const text = element.textContent;
      if (text === last) return;
      last = text;
      if (text && !reduced()) playOnce(element, 'text-bump');
    }).observe(element, { childList: true, characterData: true, subtree: true });
  }
  ['#global-status-text', '#search-state', '#code-form-state', '#tag-analysis-state'].forEach((selector) => { const node = $(selector); if (node) watchTextBump(node); });
  $$('.form-status, .status-copy').forEach(watchTextBump);

  /* ---------- result cards: staggered entrance ---------- */
  function watchCards(target) {
    if (!target) return;
    new MutationObserver((records) => {
      if (reduced()) return;
      let index = 0;
      records.forEach((record) => record.addedNodes.forEach((node) => {
        if (node.nodeType !== 1) return;
        if (node.classList.contains('message-card')) {
          node.style.setProperty('--i', String(Math.min(index, 10)));
          index += 1;
          playOnce(node, 'is-entering');
        } else if (node.classList.contains('empty-state') || node.classList.contains('loading-state')) {
          playOnce(node, 'is-entering');
        }
      }));
    }).observe(target, { childList: true });
  }
  watchCards($('#results'));
  watchCards($('#saved-results'));

  // Fade images in once they actually arrive; show a shimmer until then.
  doc.addEventListener('load', (event) => {
    const target = event.target;
    if (target && target.tagName === 'IMG' && target.closest('.message-preview')) target.classList.add('is-loaded');
  }, true);

  // Bookmark "pop" on press.
  doc.addEventListener('click', (event) => {
    const button = event.target.closest && event.target.closest('.bookmark-button');
    if (button && !reduced()) playOnce(button, 'is-popping');
  });

  /* ---------- page title swap + compact glass bar ---------- */
  const main = $('.app-main');
  const pageTitle = $('#page-title');
  const heading = $('.topbar-heading');
  const miniBar = doc.createElement('div');
  miniBar.className = 'mini-bar';
  miniBar.innerHTML = '<button class="icon-button mini-menu" type="button" aria-label="打开导航" title="打开导航"><svg class="icon" aria-hidden="true"><use href="#icon-menu"></use></svg></button><span class="mini-title"></span><span class="mini-sync" hidden><span class="mini-sync-dot"></span><span class="mini-sync-text"></span></span>';
  main.prepend(miniBar);
  const miniTitle = $('.mini-title', miniBar);
  $('.mini-menu', miniBar).addEventListener('click', () => $('#rail-open')?.click());
  miniBar.addEventListener('click', (event) => {
    if (event.target.closest('button')) return;
    window.scrollTo({ top: 0, behavior: reduced() ? 'auto' : 'smooth' });
  });
  const syncTitle = () => { miniTitle.textContent = pageTitle.textContent; };
  syncTitle();
  new MutationObserver(() => { syncTitle(); if (!reduced()) playOnce(heading, 'swap'); })
    .observe(pageTitle, { childList: true, characterData: true, subtree: true });

  if ('IntersectionObserver' in window) {
    new IntersectionObserver(([entry]) => {
      doc.body.classList.toggle('is-scrolled', !entry.isIntersecting && entry.boundingClientRect.top < 60);
    }, { rootMargin: '-60px 0px 0px 0px', threshold: 0 }).observe(pageTitle);
  }

  const backToTop = $('#back-to-top');
  let scrollQueued = false;
  window.addEventListener('scroll', () => {
    if (scrollQueued) return;
    scrollQueued = true;
    requestAnimationFrame(() => {
      scrollQueued = false;
      backToTop?.classList.toggle('is-visible', window.scrollY > window.innerHeight * 0.9);
    });
  }, { passive: true });
  backToTop?.addEventListener('click', () => {
    window.scrollTo({ top: 0, behavior: reduced() ? 'auto' : 'smooth' });
    $('#query')?.focus({ preventScroll: true });
  });

  /* ---------- keyboard conveniences ---------- */
  doc.addEventListener('keydown', (event) => {
    const typing = event.target.closest && event.target.closest('input, textarea, select, [contenteditable="true"]');
    const modK = (event.key === 'k' || event.key === 'K') && (event.ctrlKey || event.metaKey);
    const slash = event.key === '/' && !typing && !event.ctrlKey && !event.metaKey && !event.altKey;
    if ((modK || slash) && !$('#message-dialog')?.open) {
      event.preventDefault();
      const nav = $('.nav-item[data-view="search"]');
      if (nav && !nav.classList.contains('active')) nav.click();
      const query = $('#query');
      query.focus(); query.select();
      return;
    }
    if (event.key === 'Escape') {
      const menu = $('#channel-menu');
      if (menu && !menu.classList.contains('hidden')) {
        menu.classList.add('hidden');
        $('#channel-picker').setAttribute('aria-expanded', 'false');
        $('#channel-picker').focus();
      }
      doc.body.classList.remove('rail-open');
    }
  });
  // Tapping the dimmed backdrop closes the mobile drawer.
  doc.body.addEventListener('click', (event) => {
    if (event.target === doc.body && doc.body.classList.contains('rail-open')) doc.body.classList.remove('rail-open');
  });

  /* ---------- sources: select all visible ---------- */
  const dialogs = $('#dialogs');
  const selectVisible = $('#select-visible-dialogs');
  function syncSelectVisible() {
    if (!dialogs || !selectVisible) return;
    const boxes = $$('input[type="checkbox"]', dialogs);
    selectVisible.hidden = !boxes.length;
    selectVisible.textContent = boxes.length && boxes.every((box) => box.checked) ? '取消全选' : '全选当前';
  }
  if (dialogs && selectVisible) {
    new MutationObserver(syncSelectVisible).observe(dialogs, { childList: true });
    dialogs.addEventListener('change', syncSelectVisible);
    selectVisible.addEventListener('click', () => {
      const boxes = $$('input[type="checkbox"]', dialogs);
      const next = !boxes.every((box) => box.checked);
      boxes.forEach((box) => {
        if (box.checked === next) return;
        box.checked = next;
        box.dispatchEvent(new Event('change', { bubbles: true }));
      });
      syncSelectVisible();
    });
    syncSelectVisible();
  }

  /* ---------- toast: bump when a new message replaces a visible one ---------- */
  const toast = $('#toast');
  if (toast) {
    new MutationObserver((records) => {
      const entering = records.some((record) => record.type === 'attributes' && String(record.oldValue || '').includes('hidden'));
      if (!entering && !toast.classList.contains('hidden') && records.some((record) => record.type === 'childList') && !reduced()) playOnce(toast, 'bump');
    }).observe(toast, { childList: true, attributes: true, attributeFilter: ['class'], attributeOldValue: true });
  }

  /* ---------- sync progress: ring, meters, rate, nav badge ---------- */
  const panel = $('#sync-progress');
  const meterCache = new Map();
  let rateSample = null;
  let rate = 0;
  let lastState = '';

  function meterKey(progress) {
    if (progress.id) return progress.id;
    const row = progress.closest('.sync-row');
    const siblings = row && row.parentElement ? [...row.parentElement.children] : [];
    return 'row:' + siblings.indexOf(row) + ':' + (row?.querySelector('strong')?.textContent || '');
  }
  function meterState(progress) {
    if (progress.id === 'sync-overall') return panel.dataset.state || '';
    return progress.closest('.sync-row')?.querySelector('.sync-state')?.dataset.state || '';
  }
  function enhanceMeter(progress) {
    const key = meterKey(progress);
    let meter = progress.nextElementSibling;
    let fill;
    if (!meter || !meter.classList.contains('meter')) {
      meter = doc.createElement('div');
      meter.className = 'meter';
      meter.setAttribute('aria-hidden', 'true');
      fill = doc.createElement('span');
      fill.className = 'meter-fill';
      meter.append(fill);
      meter.style.setProperty('--phase', phase());
      progress.classList.add('meter-native');
      progress.after(meter);
      // Start from where the previous render left off so re-renders glide instead of jumping.
      fill.style.transition = 'none';
      fill.style.width = (meterCache.get(key) ?? 0) + '%';
      void fill.offsetWidth;
      fill.style.transition = '';
    } else {
      fill = meter.firstElementChild;
    }
    const value = Math.max(0, Math.min(100, Number(progress.value) || 0));
    const state = meterState(progress);
    meterCache.set(key, value);
    meter.classList.toggle('is-running', state === 'running');
    meter.classList.toggle('is-indeterminate', state === 'running' && value <= 0);
    meter.classList.toggle('is-done', state === 'completed' || value >= 100);
    meter.classList.toggle('is-failed', state === 'failed');
    fill.style.width = value + '%';
  }
  function updateRate(processed, state) {
    const label = $('#sync-rate');
    if (!label) return;
    const now = performance.now();
    if (state !== 'running') { rateSample = null; rate = 0; label.textContent = ''; return; }
    if (!rateSample || processed < rateSample.value) {
      rateSample = { value: processed, time: now };
    } else if (now - rateSample.time > 400) {
      const instant = (processed - rateSample.value) / ((now - rateSample.time) / 1000);
      rate = rate ? rate * 0.6 + instant * 0.4 : instant;
      rateSample = { value: processed, time: now };
    }
    label.textContent = rate >= 0.5 ? '≈ ' + nf.format(Math.round(rate)) + ' 条/秒' : '';
  }
  function updateSync() {
    const hidden = panel.classList.contains('hidden');
    const state = panel.dataset.state || '';
    const percent = Math.max(0, Math.min(100, Number(panel.dataset.percent) || 0));
    const processed = Math.max(0, Number(panel.dataset.processed) || 0);
    const active = !hidden && (state === 'running' || state === 'queued');
    const indeterminate = active && percent <= 0;
    panel.toggleAttribute('data-indeterminate', indeterminate);

    const fill = $('#sync-ring-fill');
    if (fill) fill.style.strokeDashoffset = indeterminate ? '' : String(100 - percent);
    const ringLabel = $('#sync-ring-label');
    if (ringLabel) tweenNumber(ringLabel, percent, (v) => v + '%');
    const processedLabel = $('#sync-processed');
    if (processedLabel) tweenNumber(processedLabel, processed, (v) => nf.format(v));
    updateRate(processed, state);

    $$('progress', panel).forEach(enhanceMeter);
    $$('.sync-row:not([data-phased]), .sync-queue-row:not([data-phased])', panel).forEach((row) => {
      row.style.setProperty('--phase', phase());
      row.dataset.phased = '1';
    });

    if (lastState && lastState !== state && state === 'completed' && !reduced()) {
      panel.toggleAttribute('data-celebrate', true);
      setTimeout(() => panel.removeAttribute('data-celebrate'), 1800);
    }
    lastState = state;

    const nav = $('.nav-item[data-view="sources"]');
    if (nav) {
      nav.classList.toggle('is-syncing', active);
      nav.style.setProperty('--p', String(Math.max(percent, 12)));
    }
    const miniSync = $('.mini-sync', miniBar);
    if (miniSync) {
      miniSync.hidden = !active;
      $('.mini-sync-text', miniSync).textContent = indeterminate ? '同步中' : '同步 ' + percent + '%';
    }
  }
  if (panel) {
    let queued = false;
    const queueSync = () => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; updateSync(); });
    };
    const watched = new Set(['sync-results', 'sync-summary', 'sync-current', 'sync-queue']);
    new MutationObserver((records) => {
      if (records.some((record) => (record.type === 'attributes' ? record.target === panel : watched.has(record.target.id)))) queueSync();
    }).observe(panel, { attributes: true, attributeFilter: ['class', 'data-state', 'data-percent', 'data-processed'], childList: true, subtree: true, characterData: true });
    queueSync();
  }
})();
