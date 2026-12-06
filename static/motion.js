/* TeleScope 的界面胶水：舞台缩放、自绘滚动条、鼠标滚轮的手感、同步速率、进页面的渐显。
   业务逻辑都在 app.js；这里只管「看起来和摸起来」，缺了它页面照样能用（只是不缩放、滚动条不画）。 */
(() => {
  'use strict';

  const stage = document.getElementById('stage');
  const page = document.getElementById('page');
  if (!stage || !page) return;
  const raf = (callback) => window.requestAnimationFrame(callback);
  const now = () => performance.now();

  /* 整屏是固定 1920×1080 的舞台，整体缩放去适应窗口 */
  const fit = () => stage.style.setProperty('--fit', String(Math.min(window.innerWidth / 1920, window.innerHeight / 1080)));
  window.addEventListener('resize', fit);
  fit();

  /* 会滚动的一栏：原生滚动，旁边的 .ef-scroll 由这里同步。滚不动的栏把滚动条藏起来。 */
  function bindBar(view) {
    const bar = document.getElementById(view.dataset.bar);
    const thumb = bar && bar.querySelector('.ef-scroll__thumb');
    if (!thumb) return null;
    let queued = false;
    const draw = () => {
      queued = false;
      const track = bar.clientHeight;
      const total = view.scrollHeight;
      const visible = view.clientHeight;
      const idle = !track || !visible || total <= visible + 1;
      bar.classList.toggle('is-idle', idle);
      if (idle) return;
      const height = Math.max(36, Math.round(track * visible / total));
      const top = Math.round((track - height) * Math.min(1, view.scrollTop / (total - visible)));
      thumb.style.height = height + 'px';
      thumb.style.transform = 'translateY(' + top + 'px)';
    };
    const schedule = () => { if (!queued) { queued = true; raf(draw); } };
    view.addEventListener('scroll', schedule, { passive: true });
    view.addEventListener('load', schedule, true);                     // 图片载入后内容变高
    if ('ResizeObserver' in window) new ResizeObserver(schedule).observe(view);   // 换页签时这一栏从隐藏变可见
    new MutationObserver(schedule).observe(view, { childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'hidden'] });
    schedule();
    return schedule;
  }
  document.querySelectorAll('.scroller[data-bar]').forEach(bindBar);

  /* 鼠标滚轮一格：照 EF.wheel 的手感（350ms，前一半匀速、后一半匀减速）。一格的距离取 300 和半栏高里小的那个，
     矮的栏一格不会翻过一整屏（这一点是自己定的）。触控板给的是细碎的像素增量，交给原生滚动。 */
  const ease = (t) => (t < 0.5 ? t * 4 / 3 : 1 - (1 - t) * (1 - t) * 4 / 3);
  function innerScrollable(target, view, direction) {
    for (let node = target; node && node !== view; node = node.parentElement) {
      if (node.scrollHeight <= node.clientHeight + 1) continue;
      const overflow = getComputedStyle(node).overflowY;
      if (overflow !== 'auto' && overflow !== 'scroll') continue;
      const atEdge = direction > 0 ? node.scrollTop + node.clientHeight >= node.scrollHeight - 1 : node.scrollTop <= 0;
      if (!atEdge) return true;
    }
    return false;
  }
  function smoothWheel(view) {
    let from = 0, to = 0, start = 0, frame = 0;
    const tick = (time) => {
      const t = Math.min(1, (time - start) / 350);
      view.scrollTop = from + (to - from) * ease(t);
      frame = t < 1 ? raf(tick) : 0;
    };
    view.addEventListener('wheel', (event) => {
      if (event.ctrlKey || event.shiftKey || Math.abs(event.deltaX) > Math.abs(event.deltaY) || !event.deltaY) return;
      const direction = Math.sign(event.deltaY);
      if (innerScrollable(event.target, view, direction)) return;      // 开着的下拉、里层的滚动区先滚自己
      const notch = event.deltaMode !== 0 || Math.abs(event.deltaY) >= 100;
      if (!notch) { if (frame) { cancelAnimationFrame(frame); frame = 0; } return; }
      const max = view.scrollHeight - view.clientHeight;
      if (max <= 0) return;
      const base = frame ? to : view.scrollTop;
      const target = Math.max(0, Math.min(max, base + direction * Math.min(300, Math.round(view.clientHeight * 0.5))));
      event.preventDefault();
      event.stopPropagation();
      if (target === base) return;
      from = view.scrollTop; to = target; start = now();
      if (!frame) frame = raf(tick);
    }, { passive: false });
  }
  document.querySelectorAll('.scroller').forEach(smoothWheel);

  /* 同步速率：盯着进度面板上的已处理条数，取最近十秒算每秒多少条 */
  const panel = document.getElementById('sync-progress');
  const rate = document.getElementById('sync-rate');
  if (panel && rate) {
    let samples = [];
    new MutationObserver(() => {
      const processed = Number(panel.dataset.processed || 0);
      if (panel.dataset.state !== 'running') { samples = []; rate.textContent = ''; return; }
      const time = now();
      if (samples.length && processed < samples[samples.length - 1][1]) samples = [];
      samples.push([time, processed]);
      samples = samples.filter(([at]) => time - at <= 10000);
      const [firstAt, firstCount] = samples[0];
      const seconds = (time - firstAt) / 1000;
      if (seconds < 1.5) return;
      const perSecond = (processed - firstCount) / seconds;
      rate.textContent = perSecond >= 1 ? '≈ ' + Math.round(perSecond).toLocaleString('zh-CN') + ' 条/秒' : '';
    }).observe(panel, { attributes: true, attributeFilter: ['data-processed', 'data-state'] });
  }

  /* 进页面：硬切进来，所有东西一起 183ms 渐显（EF.pageIn） */
  if (window.EF && typeof window.EF.pageIn === 'function') window.EF.pageIn(page);
})();
