/* Endfield 风格 UI 的行为：弹窗开合、列表选中、进场、页签、下拉、开关、滑条、滚轮。没有依赖。 */
(function (global) {
  'use strict';

  const EF = global.EF || {};

  /* 打开弹窗。动效全部写在 CSS 里（data-state 切换触发），这里只管状态。
     opts.instant：跳过动效，直接到打开后的静止状态。 */
  EF.open = function (dialog, scrim, opts) {
    const instant = opts && opts.instant;
    [scrim, dialog].forEach(el => {
      if (!el) return;
      el.classList.toggle('ef-instant', !!instant);
      el.dataset.state = 'open';
    });
    if (instant) {
      [scrim, dialog].forEach(el => el && el.getAnimations({ subtree: true }).forEach(a => a.finish()));
    }
  };

  EF.close = function (dialog, scrim, opts) {
    const instant = opts && opts.instant;
    if (dialog.dataset.state !== 'open') return;
    const done = () => [scrim, dialog].forEach(el => { if (el) el.dataset.state = 'closed'; });
    if (instant) return done();
    [scrim, dialog].forEach(el => { if (el) el.dataset.state = 'closing'; });
    const anims = [scrim, dialog].flatMap(el => (el ? el.getAnimations({ subtree: true }) : []));
    if (!anims.length) return done();
    const turn = closing.set(dialog, (closing.get(dialog) || 0) + 1).get(dialog);   // 这一次关闭的编号：中途重开再关，旧的那次不许收尾
    const settle = () => { if (dialog.dataset.state === 'closing' && closing.get(dialog) === turn) done(); };
    Promise.allSettled(anims.map(a => a.finished)).then(settle);
    // 页面不出帧时（后台标签页、被遮住的面板）动画的完成通知不会来，按最长的那段动画再兜一次底
    const left = anims.map(a => (a.effect ? a.effect.getComputedTiming().endTime : 0) - (a.currentTime || 0)).filter(isFinite);
    setTimeout(settle, Math.max(0, ...left) + 50);
  };
  const closing = new WeakMap();

  /* 给居中的一句话设置文字：句末是全角句号 / 逗号 / 顿号时，把它按半个字宽排（见样式里的 .ef-half-end）。 */
  EF.text = function (el, str) {
    const m = /^([\s\S]*)([。，、．])$/.exec(str);
    el.textContent = m ? m[1] : str;
    if (m) {
      const end = document.createElement('span');
      end.className = 'ef-half-end';
      end.textContent = m[2];
      el.appendChild(end);
    }
  };

  /* 滑条：按下就跳到指针位置并开始拖，onInput(p) 收到 0–1。 */
  EF.slider = function (el, onInput) {
    const at = e => {
      const r = el.getBoundingClientRect();
      const pad = r.height / 2;
      return Math.max(0, Math.min(1, (e.clientX - r.left - pad) / (r.width - 2 * pad)));
    };
    el.addEventListener('pointerdown', e => {
      el.setPointerCapture(e.pointerId);
      el.classList.add('is-drag');
      onInput(at(e));
    });
    el.addEventListener('pointermove', e => { if (el.hasPointerCapture(e.pointerId)) onInput(at(e)); });
    const end = e => { el.classList.remove('is-drag'); };
    el.addEventListener('pointerup', end);
    el.addEventListener('pointercancel', end);
    el.addEventListener('keydown', e => {
      const min = +el.getAttribute('aria-valuemin') || 0, max = +el.getAttribute('aria-valuemax') || 1;
      const now = +el.getAttribute('aria-valuenow') || 0;
      const d = e.key === 'ArrowRight' || e.key === 'ArrowUp' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowDown' ? -1 : 0;
      if (d) { e.preventDefault(); onInput((Math.max(min, Math.min(max, now + d)) - min) / (max - min)); }
    });
  };

  /* 给元素加一个带动画的类，重新播一遍；名叫 lastAnim 的那个动画播完就把类摘掉，静止时不留痕迹。 */
  const ends = new WeakMap();
  function replay(el, cls, lastAnim) {
    el.classList.remove(cls);
    void el.offsetWidth;                      // 让浏览器把它当成一次新的动画
    el.classList.add(cls);
    let m = ends.get(el);
    if (!m) {
      ends.set(el, m = {});
      el.addEventListener('animationend', e => { if (e.target === el && !e.pseudoElement && m[e.animationName]) el.classList.remove(m[e.animationName]); });
    }
    m[lastAnim] = cls;
  }

  /* 逐层进场（样式见 .ef-enter）：i 是第几层（0 起，可以是小数），决定这一层晚多久开始、播多久。
     lead 是已经播过去的毫秒数：整页刚露出来时这套动画已经走了三帧，进页面时写 50。 */
  EF.enter = function (el, i, lead) {
    el.style.setProperty('--ef-i', i || 0);
    el.style.setProperty('--ef-lead', (lead || 0) + 'ms');
    replay(el, 'ef-enter', 'ef-shift-in');
  };
  /* 进页面的零件（样式见 .ef-in）：从偏移 (x, y) 滑到位并显出来。o = { x, y, delay, dur, ease }，都可以不写。 */
  EF.in = function (el, o) {
    o = o || {};
    const s = el.style;
    s.setProperty('--ef-in-x', (o.x || 0) + 'px');
    s.setProperty('--ef-in-y', (o.y || 0) + 'px');
    s.setProperty('--ef-in-t', (o.delay || 0) + 'ms');
    if (o.dur) s.setProperty('--ef-in-d', o.dur + 'ms'); else s.removeProperty('--ef-in-d');
    if (o.ease) s.setProperty('--ef-in-ease', o.ease); else s.removeProperty('--ef-in-ease');
    replay(el, 'ef-in', 'ef-in-p');
  };
  /* 进页面时底板（头带、搁物条的底）跟着显出来（样式见 .ef-plate-in）。 */
  EF.plateIn = function (el) {
    el.classList.remove('ef-plate-in'); void el.offsetWidth; el.classList.add('ef-plate-in');
  };
  /* 细线一类的小东西闪两下出现（样式见 .ef-flick）：delay 是晚多少毫秒开始。 */
  EF.flick = function (el, delay) {
    el.style.setProperty('--ef-flick-t', (delay || 0) + 'ms');
    replay(el, 'ef-flick', 'ef-flick-in');
  };
  /* 列表换选中项（样式见 .ef-row.is-in / .is-out）：新行的白底扫进来，旧行闪一帧。点的就是已选中的那行时返回 false。
     enter 写 true 是进页面时的那一次（样式见 .is-enter）：扫得慢一些、不压暗、整行渐亮。 */
  EF.pick = function (list, row, enter) {
    const old = list.querySelector(':scope > [aria-selected="true"]');
    if (old === row) return false;
    for (const li of list.children) { li.classList.remove('is-in', 'is-out', 'is-enter'); li.setAttribute('aria-selected', li === row); }
    row.classList.toggle('is-enter', !!enter);
    row.style.setProperty('--ef-row-w', row.offsetWidth + 'px');
    replay(row, 'is-in', 'ef-row-dots-b');
    if (old) replay(old, 'is-out', 'ef-row-off');
    return true;
  };

  /* 不带过渡地回到静止色（.is-snap 关掉过渡）。指针还停在上面的话，悬停从静止色重新走一遍，和原作一样从松开的那一帧起算。 */
  function snap(el, cls) {
    el.classList.add(...cls);
    void el.offsetWidth;                      // 让静止色当场生效
    el.classList.remove(...cls);
  }

  /* 开关式的圆键（收藏）。点亮 / 取消都是直接换色，没有过渡（逐帧量自录像 3 的 22.4–24.5）：
     没点亮时点：松开的一瞬间回到静止的白、从头走悬停，两帧后换成点亮，再过两帧才开始罩悬停的那点白；
     点亮时点：先按平常的松开回到悬停色，100ms 后换成没点亮的白，当场从头走悬停。
     onChange(on) 在换的那一刻调。 */
  EF.toggle = function (el, onChange) {
    el.addEventListener('click', () => {
      const on = el.getAttribute('aria-pressed') === 'true';
      const flip = () => {
        el.classList.add('is-snap');
        el.setAttribute('aria-pressed', String(!on));
        if (onChange) onChange(!on);
        if (on) { void el.offsetWidth; el.classList.remove('is-snap'); }
        else requestAnimationFrame(() => requestAnimationFrame(() => el.classList.remove('is-snap')));
      };
      if (on) setTimeout(flip, 100);
      else { snap(el, ['is-snap']); setTimeout(flip, 33); }
    });
  };

  /* 主按钮点过之后直接回静止色，指针还停在上面也不再显示悬停色；指针离开后恢复。
     点了以后界面不离开的按钮（data-ef-stay，比如只弹一条提示）：松开的一瞬间回到静止色，接着重新走一遍悬停。 */
  document.addEventListener('click', e => {
    const c = e.target.closest && e.target.closest('.ef-chip, .ef-select__side');
    if (c) { snap(c, ['is-snap']); return; }
    const b = e.target.closest && e.target.closest('.ef-btn');
    if (!b) return;
    if (b.hasAttribute('data-ef-stay')) { snap(b, ['is-fired', 'is-snap']); return; }
    b.classList.add('is-fired');
    b.addEventListener('pointerleave', () => b.classList.remove('is-fired'), { once: true });
  });

  /* 页签（样式见 .ef-tabs、.ef-tabs--label、.ef-caps）：点一格选中它。新选中的那格挂 is-in，刚退下的那格挂 is-out（200ms 后摘掉），
     各款换格的动效都挂在这两个类上。onChange(序号, 那一格) 在换的那一刻调。 */
  EF.tabs = function (el, onChange) {
    const tabs = [...el.querySelectorAll('.ef-tabs__tab, .ef-caps__tab')];
    const pick = (t, quiet) => {
      if (!t || t.getAttribute('aria-selected') === 'true') return;
      const old = tabs.find(x => x.getAttribute('aria-selected') === 'true');
      tabs.forEach(x => { x.classList.remove('is-in', 'is-out'); x.setAttribute('aria-selected', x === t); });
      void t.offsetWidth;
      t.classList.add('is-in');
      if (old) { old.classList.add('is-out'); setTimeout(() => old.classList.remove('is-out'), 200); }
      if (onChange && !quiet) onChange(tabs.indexOf(t), t);
    };
    tabs.forEach(t => t.addEventListener('click', () => pick(t)));
    return { pick: (i, quiet) => pick(tabs[i], quiet) };
  };

  /* 整块换内容（样式见 .ef-swap-in）：旧内容当帧换掉，空 blank 毫秒（默认 67），新内容整块渐显（dur 毫秒，默认 167），不位移。换内容写在 fill() 里。
     列表里拿掉一行也是这个：EF.swap(列表, () => 行.remove(), 0, 283)。 */
  EF.swap = function (el, fill, blank, dur) {
    el.classList.remove('ef-swap-in', 'ef-page-in');
    if (fill) fill();
    el.style.setProperty('--ef-swap-t', (blank == null ? 67 : blank) + 'ms');
    if (dur) el.style.setProperty('--ef-swap-d', dur + 'ms'); else el.style.removeProperty('--ef-swap-d');
    void el.offsetWidth;
    el.classList.add('ef-swap-in');
  };
  /* 整页渐显（样式见 .ef-page-in）：硬切到新页面后，所有东西一起 183ms 先快后慢地显出来。 */
  EF.pageIn = function (el, delay) {
    el.classList.remove('ef-swap-in', 'ef-page-in');
    el.style.setProperty('--ef-swap-t', (delay || 0) + 'ms');
    void el.offsetWidth;
    el.classList.add('ef-page-in');
  };

  /* 下拉框（样式见 .ef-select）。onChange(值, 那一项)。松开的那一帧触发器回到静止的白，再重新走悬停，面板同时开始淡入 / 淡出。 */
  EF.select = function (el, onChange) {
    const btn = el.querySelector('.ef-select__btn'), menu = el.querySelector('.ef-select__menu');
    const label = btn.querySelector('span') || btn;
    const close = () => {
      if (el.dataset.open !== '') return;
      el.dataset.open = 'closing';
      setTimeout(() => { if (el.dataset.open === 'closing') delete el.dataset.open; }, 150);
    };
    btn.addEventListener('click', () => {
      snap(btn, ['is-snap']);
      if (el.dataset.open === '') close(); else el.dataset.open = '';
    });
    menu.addEventListener('click', e => {
      const o = e.target.closest('.ef-select__opt');
      if (!o) return;
      for (const x of menu.querySelectorAll('.ef-select__opt')) x.setAttribute('aria-selected', x === o);
      label.textContent = o.textContent.trim();
      close();
      if (onChange) onChange(o.dataset.value || o.textContent.trim(), o);
    });
    document.addEventListener('pointerdown', e => { if (!el.contains(e.target)) close(); });
    el.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
    return { close };
  };

  /* 分段开关（样式见 .ef-seg）。onChange(序号, 那一项)。 */
  EF.seg = function (el, onChange) {
    const opts = [...el.querySelectorAll('.ef-seg__opt')];
    el.style.setProperty('--ef-seg-n', opts.length);
    const set = (i, quiet) => {
      opts.forEach((o, k) => o.setAttribute('aria-pressed', k === i));
      el.style.setProperty('--ef-seg-i', i);
      if (onChange && !quiet) onChange(i, opts[i]);
    };
    opts.forEach((o, k) => o.addEventListener('click', () => set(k)));
    set(Math.max(0, opts.findIndex(o => o.getAttribute('aria-pressed') === 'true')), true);
    return { set };
  };

  /* 设置页的滑条（样式见 .ef-range）。data-steps 是分几档（钮一档一档地跳），data-max 是满值，data-digits 是小数位数。
     onInput(p, el) 收到 0–1。o.format(p) 给了就用它写右端的读数（比如把进度写成 1:23）。返回 { set(p, quiet) }；el 上有 .is-drag 时是用户正拖着。 */
  EF.range = function (el, onInput, o) {
    const fmt = o && o.format;
    const track = el.querySelector('.ef-range__track'), thumb = el.querySelector('.ef-range__thumb'), out = el.querySelector('.ef-range__value');
    const steps = +el.dataset.steps || 0, max = +(el.dataset.max || steps || 1), digits = +el.dataset.digits || 0;
    let cur = -1;
    const set = (p, quiet) => {
      p = Math.max(0, Math.min(1, p));
      if (steps) p = Math.round(p * steps) / steps;
      if (p === cur) return;
      cur = p;
      el.style.setProperty('--ef-range-p', p);
      el.classList.toggle('is-zero', p === 0);
      el.setAttribute('aria-valuenow', (p * max).toFixed(digits));
      if (out) out.textContent = fmt ? fmt(p) : (p * max).toFixed(digits);
      if (onInput && !quiet) onInput(p, el);
    };
    const at = e => {
      const r = track.getBoundingClientRect(), tw = thumb.getBoundingClientRect().width;
      return (e.clientX - r.left - tw / 2) / (r.width - tw);
    };
    el.addEventListener('pointerdown', e => { el.setPointerCapture(e.pointerId); el.classList.add('is-drag'); set(at(e)); });
    el.addEventListener('pointermove', e => { if (el.hasPointerCapture(e.pointerId)) set(at(e)); });
    const end = () => el.classList.remove('is-drag');
    el.addEventListener('pointerup', end);
    el.addEventListener('pointercancel', end);
    el.addEventListener('keydown', e => {
      const d = e.key === 'ArrowRight' || e.key === 'ArrowUp' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowDown' ? -1 : 0;
      if (d) { e.preventDefault(); set(cur + d / (steps || 20)); }
    });
    set(el.dataset.value != null ? +el.dataset.value / max : 1, true);
    return { set };
  };

  /* 滚轮的手感（逐帧量自录像 4 的 16.57–18.05）：一格滚 300px，用时 350ms，前一半匀速、后一半匀减速到停。
     o = { step, dur, onScroll(el) }。滚到一半又来一格，就从当前位置朝新的终点重新走。 */
  EF.wheel = function (el, o) {
    o = o || {};
    const step = o.step || 300, dur = o.dur || 350;
    const ease = t => (t < .5 ? t * 4 / 3 : 1 - (1 - t) * (1 - t) * 4 / 3);
    let from = 0, to = 0, t0 = 0, raf = 0;
    const tick = now => {
      const t = Math.min(1, (now - t0) / dur);
      el.scrollTop = from + (to - from) * ease(t);
      if (o.onScroll) o.onScroll(el);
      raf = t < 1 ? requestAnimationFrame(tick) : 0;
    };
    el.addEventListener('wheel', e => {
      e.preventDefault();
      const max = el.scrollHeight - el.clientHeight;
      to = Math.max(0, Math.min(max, (raf ? to : el.scrollTop) + Math.sign(e.deltaY) * step));
      from = el.scrollTop;
      t0 = performance.now();
      if (!raf) raf = requestAnimationFrame(tick);
    }, { passive: false });
  };

  /* 提示条（样式见 .ef-toast）：黑带从中线拉开、字闪两下亮起，停 hold 毫秒（默认 2480），字先消失、黑带再收回去。
     同一时间只留一条；host 是放它的容器（默认 .ef-root）。 */
  EF.toast = function (text, o) {
    o = o || {};
    const host = o.host || document.querySelector('.ef-root') || document.body;
    for (const old of host.querySelectorAll(':scope > .ef-toast')) old.remove();
    const el = document.createElement('div');
    el.className = 'ef-toast';
    el.setAttribute('role', 'status');
    el.appendChild(document.createElement('span')).textContent = text;
    if (o.top != null) el.style.top = o.top + 'px';
    host.appendChild(el);
    setTimeout(() => {
      el.classList.add('is-out');
      setTimeout(() => el.remove(), 170);
    }, o.hold || 2480);
    return el;
  };

  /* 一排东西逐个进场（样式见 .ef-cascade）：给每个子元素编号，重新播一遍。o.step 是每条晚多少毫秒（默认 17），
     o.x / o.y 是从多远滑进来（默认从右边 60px）。换列表内容时先把旧的直接换掉，再调它。 */
  EF.cascade = function (el, o) {
    o = o || {};
    let i = 0;
    for (const c of el.children) c.style.setProperty('--ef-i', i++);
    if (o.step != null) el.style.setProperty('--ef-cascade-step', o.step + 'ms');
    if (o.x != null) el.style.setProperty('--ef-cascade-x', o.x + 'px');
    if (o.y != null) el.style.setProperty('--ef-cascade-y', o.y + 'px');
    el.classList.remove('ef-cascade');
    void el.offsetWidth;
    el.classList.add('ef-cascade');
  };

  /* 方块转场：把新页面按 列×行 的方块一块块换出来（新页面要已经叠在旧页面上面）。逐帧量自录像 1 的 57.983 起（7×5）：
     每块自己 117ms 匀速淡入，各块开始的时刻错开、分几拨，全程约 400ms；其中几块用斜纹溶解——纹缝里先透出新画面，纹自己再变细淡掉。
     原作中途卡了五帧，斜纹那几块因此多停了一会儿；这里把斜纹块放慢到 200ms，让它看得见。
     做法：给新页面套一张逐块的遮罩，每块的透明度是一个注册过的自定义属性，各自播动画；播完把遮罩拿掉。
     o：cols / rows（默认 7×5）、fade（单块毫秒，默认 117）、hatchFade（斜纹块，默认 200）、stripe（纹的周期，默认 7.5px）。返回 Promise。
     返回上一页用 o.out：el 是要撤掉的那一页（它叠在要回去的画面上面），同样的方块一块块透掉，演完 el 保持隐藏，由调用方移走。
     返回不是把进场倒着放：全程约 580ms，四周几块 130ms 就透完；一部分先透到四成、暗回去、再一口气透完；中间几块从头慢慢透到最后。
     注意：套着遮罩的那 400ms 里，页面里的毛玻璃看不到页面外面的东西。 */
  const TILE_T = [5, 3, 2, 2, 5, 3, 2,  6, 10, 5, 15, 8, 9, 5,  5, 10, 5, 17, 16, 11, 5,  7, 1, 0, 16, 15, 1, 0,  5, 4, 4, 13, 14, 4, 2];      // 7×5 每块晚几帧开始
  const TILE_H = [1, 5, 12, 19, 29, 32, 33];                                                                                                   // 7×5 里用斜纹的块
  /* 返回方向（o.out）：横竖都以四块为一个周期，一个周期里 16 块各有一条逐帧曲线（新画面透出来的比例，35 帧）。量自录像 6 的 33.967 起。 */
  const TILE_BACK_N = 35;
  const TILE_BACK = [
    '0, .17, .33, .39, .41, .41, .37, .31, .22, .12, .05, 0, .04, .13, .27, .39, .62, .87, .93, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1',
    '0, .07, .14, .13, .11, .09, .07, .09, .11, .11, .14, .25, .39, .57, .74, .84, .95, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1',
    '0, 0, 0, 0, .03, .06, .12, .2, .3, .44, .61, .78, .94, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1',
    '0, 0, 0, 0, .03, .07, .12, .2, .31, .44, .61, .79, .94, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1',
    '0, 0, .05, .06, .08, .09, .11, .13, .15, .18, .2, .23, .26, .28, .31, .33, .36, .42, .5, .58, .64, .7, .75, .8, .83, .87, .9, .9, .93, .95, .96, .98, .98, 1, 1, 1',
    '0, 0, .03, .03, .03, .03, .02, 0, .02, 0, 0, 0, 0, 0, .02, .02, .04, .09, .2, .3, .39, .47, .56, .63, .69, .74, .79, .83, .86, .9, .92, .95, .97, .98, .98, 1',
    '0, 0, .33, .38, .41, .41, .37, .31, .22, .12, .05, 0, .04, .12, .26, .38, .61, .87, .93, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1',
    '0, 0, .2, .23, .26, .28, .29, .3, .29, .27, .25, .22, .19, .16, .13, .11, .08, .09, .17, .25, .32, .39, .47, .55, .61, .67, .73, .78, .82, .86, .89, .92, .95, .97, .97, 1',
    '0, .17, .34, .4, .43, .44, .4, .34, .25, .15, .06, .02, .04, .11, .24, .36, .58, .84, .92, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1',
    '0, 0, .18, .2, .22, .24, .24, .24, .23, .21, .19, .16, .14, .11, .08, .07, .05, .07, .15, .24, .32, .4, .48, .56, .62, .68, .74, .78, .83, .87, .9, .93, .95, .97, .97, 1',
    '0, 0, .09, .11, .14, .16, .19, .22, .25, .28, .31, .35, .38, .41, .44, .46, .49, .54, .61, .68, .73, .78, .82, .86, .86, .91, .93, .93, .96, .97, .98, 1, 1, 1, 1, 1',
    '0, 0, .07, .09, .1, .11, .12, .13, .14, .15, .16, .17, .18, .19, .21, .22, .24, .29, .38, .47, .54, .61, .68, .73, .77, .82, .85, .88, .91, .93, .95, .97, .98, 1, 1, 1',
    '0, 0, .03, .04, .05, .06, .07, .09, .1, .12, .14, .16, .19, .21, .24, .26, .28, .34, .43, .52, .59, .65, .71, .77, .81, .85, .88, .88, .92, .94, .96, .97, .98, 1, 1, 1',
    '0, 0, .03, .05, .08, .14, .22, .32, .44, .59, .75, .9, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1',
    '0, .18, .35, .44, .52, .6, .67, .72, .76, .79, .79, .78, .75, .7, .65, .61, .54, .48, .48, .48, .48, .52, .55, .6, .64, .68, .73, .77, .81, .85, .88, .92, .94, .97, .97, 1',
    '0, 0, .02, .05, .08, .15, .23, .34, .47, .61, .78, .94, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1',
  ];
  let tileProps = 0;
  EF.tiles = function (el, o) {
    o = o || {};
    const C = o.cols || 7, R = o.rows || 5, n = C * R;
    const fade = o.fade || 117, hfade = o.hatchFade || 200, per = o.stripe || 7.5;
    for (; tileProps < n; tileProps++) {
      try { CSS.registerProperty({ name: '--ef-tl-' + tileProps, syntax: '<number>', inherits: false, initialValue: '1' }); } catch (e) { /* 已经注册过 */ }
    }
    const std = C === 7 && R === 5, out = !!o.out;
    const rnd = i => { const x = Math.sin((i + 1) * 127.1) * 43758.5453; return x - Math.floor(x); };      // 别的格数：固定的伪随机，同样分几拨
    const W = el.offsetWidth, H = el.offsetHeight, imgs = [], pos = [], size = [], anims = [];
    for (let i = 0; i < n; i++) {
      const c = i % C, r = (i - c) / C;
      const x = Math.round(c * W / C), y = Math.round(r * H / R);
      const hatch = out ? r % 4 === 0 && c % 4 === 1 : std ? TILE_H.includes(i) : rnd(i + 99) < .2;
      const p = 'var(--ef-tl-' + i + ')';
      imgs.push(hatch
        ? 'repeating-linear-gradient(135deg, rgb(0 0 0 / calc(' + p + ' * 2)) 0, rgb(0 0 0 / calc(' + p + ' * 2 - 1)) ' + per / 2 + 'px, rgb(0 0 0 / calc(' + p + ' * 2)) ' + per + 'px)'
        : 'linear-gradient(rgb(0 0 0 / ' + p + '), rgb(0 0 0 / ' + p + '))');
      pos.push(x + 'px ' + y + 'px');
      size.push((Math.round((c + 1) * W / C) - x) + 'px ' + (Math.round((r + 1) * H / R) - y) + 'px');
      const delay = (std ? TILE_T[i] : Math.floor(rnd(i) * 3) * 5 + Math.floor(rnd(i + 31) * 4)) * 1000 / 60;
      const kf = {}; kf['--ef-tl-' + i] = out ? [1, 0] : [0, 1];
      anims.push(out
        ? el.animate(kf, { duration: TILE_BACK_N * 1000 / 60, fill: 'both', easing: 'linear(' + TILE_BACK[(r % 4) * 4 + c % 4] + ')' })
        : el.animate(kf, { duration: hatch ? hfade : fade, delay, fill: 'backwards', easing: 'linear' }));
    }
    const s = el.style;
    s.webkitMaskImage = s.maskImage = imgs.join(', ');
    s.webkitMaskPosition = s.maskPosition = pos.join(', ');
    s.webkitMaskSize = s.maskSize = size.join(', ');
    s.webkitMaskRepeat = s.maskRepeat = 'no-repeat';
    return Promise.all(anims.map(a => a.finished.catch(() => {}))).then(() => {
      if (out) { s.visibility = 'hidden'; anims.forEach(a => a.cancel()); }
      s.webkitMaskImage = s.maskImage = s.webkitMaskPosition = s.maskPosition = s.webkitMaskSize = s.maskSize = s.webkitMaskRepeat = s.maskRepeat = '';
    });
  };

  /* 切片错位：一张图（立绘、封面、主视觉）当帧出现，头 233ms 里有几条横带被整条甩出去（多数往右）、甩出去的那截带红青色边，
     幅度一路减到零；图的大部分行不动。量自录像 1 的 58.317 起（14 帧）。
     做法：SVG 滤镜——只沿竖直方向变化的低频噪声，取它偏离中间值的那两头当位移（中间一大段映射成不动），所以只有稀疏的几条带在动，
     每帧换一次随机种子；红色通道和青色通道用略不同的位移量，色边只出现在被甩动的带上。
     o：dur（默认 233）、amp（最大甩出多少像素，默认 110）、split（红青两路位移量差多少，默认 .07）、band（横带的疏密，数越小带越粗，默认 .02）。返回 Promise。 */
  let glitchId = 0;
  const GLITCH_TABLE = '0 .12 .3 .04 .38 .2 .43 .28 .5 .5 .5 .5 .66 .64 .3 .14 .72 .36 .1 0';
  EF.glitch = function (el, o) {
    o = o || {};
    const dur = o.dur || 233, amp = o.amp || 110, split = o.split == null ? .07 : o.split, id = 'ef-glitch-' + (++glitchId);
    const NS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('width', 0); svg.setAttribute('height', 0); svg.style.position = 'absolute';
    svg.innerHTML =
      '<filter id="' + id + '" x="-15%" y="0" width="130%" height="100%" color-interpolation-filters="sRGB">' +
      '<feTurbulence type="fractalNoise" baseFrequency="0.0001 ' + (o.band || .02) + '" numOctaves="2" seed="1"/>' +
      '<feComponentTransfer result="n"><feFuncR type="discrete" tableValues="' + GLITCH_TABLE + '"/><feFuncG type="discrete" tableValues="0.5 0.5"/></feComponentTransfer>' +
      '<feDisplacementMap in="SourceGraphic" in2="n" scale="0" xChannelSelector="R" yChannelSelector="G" result="a"/>' +
      '<feDisplacementMap in="SourceGraphic" in2="n" scale="0" xChannelSelector="R" yChannelSelector="G" result="b"/>' +
      '<feColorMatrix in="a" type="matrix" values="1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0" result="r"/>' +
      '<feColorMatrix in="b" type="matrix" values="0 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 1 0" result="gb"/>' +
      '<feBlend in="r" in2="gb" mode="screen"/></filter>';
    document.body.appendChild(svg);
    const turb = svg.querySelector('feTurbulence'), disp = svg.querySelectorAll('feDisplacementMap');
    const prev = el.style.filter;
    el.style.filter = 'url(#' + id + ')';
    return new Promise(done => {
      const t0 = performance.now();
      let k = 0;
      const set = t => {      // 幅度前大半段都撑着、最后才收（1 − t²），每帧再带一点起伏
        const sc = 2 * amp * (1 - t * t) * (.6 + .4 * Math.abs(Math.sin(++k * 2.4)));
        turb.setAttribute('seed', k * 7 + 3);
        disp[0].setAttribute('scale', (sc * (1 + split)).toFixed(1));
        disp[1].setAttribute('scale', (sc * (1 - split)).toFixed(1));
      };
      const tick = now => {
        const t = Math.min(1, (now - t0) / dur);
        if (t >= 1) { el.style.filter = prev; svg.remove(); done(); return; }
        set(t);
        requestAnimationFrame(tick);
      };
      set(0);                 // 出现的那一帧就已经是错开的
      requestAnimationFrame(tick);
    });
  };

  /* 获得展示层（样式见 .ef-gain）：一件事办成了，整屏告诉你，分两拍。
     o：title（「购买成功」）、icon（图标名）、name（得到的东西叫什么）、image（它的图）或 itemIcon（图标名）、count（数量）、
        accent（卡底那道色条）、mark（左引导线顶上的淡标记，图标名）、note（右引导线脚下的微缩字，可以多行）、
        beat（第二拍晚多少毫秒，默认 610）、host（放在哪，默认 .ef-root）、onClose。
     不给 name / image / itemIcon 就只有第一拍，过 hold 毫秒（默认 1500）自己退。返回 { el, close }。 */
  EF.gain = function (o) {
    o = o || {};
    const host = o.host || document.querySelector('.ef-root') || document.body;
    const el = document.createElement('div');
    el.className = 'ef-gain';
    el.setAttribute('role', 'dialog');
    el.dataset.phase = '1';
    if (o.accent) el.style.setProperty('--ef-gain-accent', o.accent);
    const has = o.name || o.image || o.itemIcon;
    el.innerHTML =
      '<i class="ef-gain__veil"></i><i class="ef-gain__top"></i><i class="ef-gain__ring"></i><i class="ef-gain__guide"></i><i class="ef-gain__guide"></i><span class="ef-gain__mark"></span><span class="ef-gain__note"></span>' +
      '<div class="ef-gain__head"><i class="ef-gain__line"></i><span class="ef-gain__icon"></span><strong class="ef-gain__title"></strong><i class="ef-gain__ticker"></i></div>' +
      '<div class="ef-gain__item"><div class="ef-gain__card"></div><span class="ef-gain__name"></span></div>' +
      '<button class="ef-gain__ok" aria-label="确认"></button>';
    const q = s => el.querySelector(s);
    q('.ef-gain__title').textContent = o.title || '';
    if (EF.icon) {
      q('.ef-gain__icon').appendChild(EF.icon(o.icon || 'success'));
      q('.ef-gain__ok').appendChild(EF.icon('check'));
      if (o.mark) q('.ef-gain__mark').appendChild(EF.icon(o.mark));
    }
    const card = q('.ef-gain__card');
    if (o.image) { const img = card.appendChild(document.createElement('img')); img.src = o.image; img.alt = ''; }
    else if (o.itemIcon && EF.icon) card.appendChild(EF.icon(o.itemIcon));
    if (o.count != null) { const c = card.appendChild(document.createElement('span')); c.className = 'ef-gain__count'; c.textContent = o.count; }
    q('.ef-gain__name').textContent = o.name || '';
    q('.ef-gain__note').textContent = o.note || '';
    host.appendChild(el);
    let timer = 0, closed = false;
    const close = () => {
      if (closed) return;
      closed = true;
      clearTimeout(timer);
      const linger = o.linger == null ? 600 : o.linger;          // 层上的东西消散之后，压暗的底再留多久
      el.style.setProperty('--ef-gain-linger', linger + 'ms');
      el.classList.add('is-out');
      setTimeout(() => { el.remove(); if (o.onClose) o.onClose(); }, 133 + linger + 210);
    };
    if (has) timer = setTimeout(() => { el.dataset.phase = '2'; }, o.beat || 610);
    else timer = setTimeout(close, o.hold || 1500);
    q('.ef-gain__ok').addEventListener('click', close);
    el.addEventListener('keydown', e => { if (e.key === 'Escape' || e.key === 'Enter') close(); });
    return { el, close };
  };

  /* 整屏逐层显出来（进一个内容很满的页面，比如地图、总览、播放器主界面）：先当帧切到暗底，然后三类东西各走各的渐显，都不位移。
     逐帧量自录像 1 的 284.6 起：外围的操作件（标题、按钮、底栏）+17ms 起、250ms、先快后慢——两帧就到四成；
     主体内容（地图本身和上面的标注）同时起步、250ms 近似匀速（头一帧先到一成），所以总比操作件暗一截；侧栏的清单 +33ms 起、267ms 匀速，各行一起亮，不错开。
     用法：给每一层写 data-ef-layer="chrome | main | side"，调 EF.layersIn(容器)。
     动的是每一层的 --ef-a（逐件乘透明度）：层里的 skill 件自己会跟着显出来，毛玻璃也不会在半路失效；你自己画的东西加 .ef-a。 */
  const LAYER = {
    chrome: { delay: 17, duration: 250, easing: 'linear(0, .2, .43, .54, .615, .68, .79, .835, .87, .9, .93, .95, .98, .99, 1)' },
    main: { delay: 17, duration: 250, easing: 'linear(0, .11, .16, .23, .31, .4, .5, .6, .69, .77, .84, .89, .94, .97, .99, 1)' },
    side: { delay: 33, duration: 267, easing: 'linear' },
  };
  EF.layersIn = function (root) {
    const all = [];
    for (const el of root.querySelectorAll('[data-ef-layer]')) {
      const t = LAYER[el.dataset.efLayer] || LAYER.main;
      all.push(el.animate({ '--ef-a': [0, 1] }, { delay: t.delay, duration: t.duration, easing: t.easing, fill: 'backwards' }).finished.catch(() => {}));
    }
    return Promise.all(all);
  };

  /* ---------- 网页档（样式见 endfield.css 的「网页档」） ---------- */

  /* 滚到才播：root 里每个写了 data-ef-in 的区块，露出三成时得到 .is-on（只一次），里面的 .ef-rise / .ef-signal / .ef-reveal / .ef-drift 各自播。 */
  EF.reveal = function (root, o) {
    o = o || {};
    const io = new IntersectionObserver(es => {
      for (const e of es) if (e.isIntersecting) { e.target.classList.add('is-on'); io.unobserve(e.target); }
    }, { threshold: o.threshold == null ? .3 : o.threshold });
    for (const el of (root || document).querySelectorAll('[data-ef-in]')) io.observe(el);
    return io;
  };

  /* 交接一批内容（网页上的页签切换）：panel 要有 .ef-handover。旧内容 200ms 淡掉 → 空 250ms → fill(panel) 换上新内容 → 新内容按 .ef-rise 的规矩进来。
     返回 Promise。游戏内界面换内容用上面的 EF.swap（当帧换掉、空几帧、整块渐显）。 */
  EF.handover = function (panel, fill, o) {
    o = o || {};
    panel.classList.add('is-out');
    return new Promise(done => setTimeout(() => {
      panel.classList.remove('is-on');
      fill(panel);
      panel.classList.remove('is-out');
      void panel.offsetWidth;
      panel.classList.add('is-on');
      done();
    }, (o.out == null ? 200 : o.out) + (o.gap == null ? 250 : o.gap)));
  };

  /* 点导航跳到某一段：750ms，头 150ms 起步、第 225ms 过半、后面一长段慢慢停（量自官网采集，一次样本）。
     target：元素、选择器或像素值；o：dur、offset（顶上留多少）、scroller（默认整页）。返回 Promise。 */
  const SCROLL_EASE = [[0, 0], [.1, .03], [.18, .138], [.21, .212], [.27, .385], [.3, .484], [.34, .609], [.4, .712], [.48, .822], [.56, .886], [.65, .931], [.75, .966], [.86, .987], [1, 1]];
  EF.scrollTo = function (target, o) {
    o = o || {};
    const sc = o.scroller || document.scrollingElement, dur = o.dur || 750, from = sc.scrollTop;
    let to = target;
    if (typeof target !== 'number') {
      const el = typeof target === 'string' ? document.querySelector(target) : target;
      const base = o.scroller ? sc.getBoundingClientRect().top : 0;
      to = from + el.getBoundingClientRect().top - base - (o.offset || 0);
    }
    to = Math.max(0, Math.min(sc.scrollHeight - sc.clientHeight, to));
    return new Promise(done => {
      const t0 = performance.now();
      const step = now => {
        const t = Math.min(1, (now - t0) / dur);
        let i = 1;
        while (SCROLL_EASE[i][0] < t) i++;
        const a = SCROLL_EASE[i - 1], b = SCROLL_EASE[i];
        sc.scrollTop = from + (to - from) * (a[1] + (b[1] - a[1]) * (t - a[0]) / (b[0] - a[0]));
        if (t < 1) requestAnimationFrame(step); else done();
      };
      requestAnimationFrame(step);
    });
  };

  /* 开屏：EF.loader({ host, color }) → { el, set(0–1), done() }。显示的进度每帧追目标值的 12%；done() 把目标设成满格，
     满格后走色幕擦屏（约 2.4 秒），结束时移除自己，Promise 兑现。 */
  EF.loader = function (o) {
    o = o || {};
    const el = document.createElement('div');
    el.className = 'ef-loader';
    el.innerHTML = '<i class="ef-loader__bar"></i><b class="ef-loader__pct">0</b>';
    if (o.color) el.style.setProperty('--ef-loader-color', o.color);
    (o.host || document.body).appendChild(el);
    const pct = el.querySelector('.ef-loader__pct');
    let shown = 0, target = 0, over = false, res = null;
    const tick = () => {
      shown += (target - shown) * .12;
      if (target - shown < .004) shown = target;
      el.style.setProperty('--ef-loader-p', shown.toFixed(4));
      pct.textContent = Math.round(shown * 100);
      if (shown >= 1 && !over) {
        over = true;
        el.classList.add('is-done');
        setTimeout(() => { el.remove(); if (res) res(); }, 2450);
        return;
      }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
    return {
      el,
      set(p) { target = Math.max(target, Math.min(1, p)); },
      done() { target = 1; return new Promise(r => { res = r; }); },
    };
  };

  /* 竖向轮播（样式见 .ef-reel）：正中那张是当前的，上下各露一张；点上下那张、滚轮、方向键换。
     onPick(i, 那一项) 在换的那一帧调；返回 { pick(i, quiet), index, refresh() }。项是页面自己建的 .ef-reel__item，建完（或增删之后）调 refresh()。 */
  EF.reel = function (el, onPick) {
    let items = [], cur = 0, last = 0;
    const dots = el.querySelector('.ef-reel__dots');
    const lay = () => {
      const k = parseFloat(getComputedStyle(el).getPropertyValue('--ef-reel-k')) || 1;
      items.forEach((it, i) => {
        const o = i - cur, a = Math.abs(o);
        it.style.setProperty('--ef-reel-y', (o ? Math.sign(o) * (329 + (a - 1) * 254) * k : 0) + 'px');   // 半块板 194.5 + 间隔 15 + 小半张 119.5 = 329；之后每张 239 + 15
        it.dataset.efReel = a > 1 ? 'far' : o ? 'near' : 'cur';
        if (o) it.removeAttribute('aria-current'); else it.setAttribute('aria-current', 'true');
        it.tabIndex = a > 1 ? -1 : 0;
      });
      if (dots) {
        while (dots.children.length < items.length) dots.appendChild(document.createElement('i'));
        while (dots.children.length > items.length) dots.lastChild.remove();
        [...dots.children].forEach((d, i) => d.classList.toggle('is-on', i === cur));
      }
    };
    const pick = (i, quiet) => {
      i = Math.max(0, Math.min(items.length - 1, i));
      if (i === cur) return;
      cur = i;
      lay();
      if (onPick && !quiet) onPick(i, items[i]);
    };
    const refresh = () => {
      items = [...el.querySelectorAll('.ef-reel__item')];
      const c = items.findIndex(x => x.getAttribute('aria-current') === 'true');
      cur = Math.max(0, c);
      el.classList.add('is-snap');           // 第一次摆位不演滚动
      lay();
      void el.offsetWidth;
      el.classList.remove('is-snap');
    };
    el.addEventListener('click', e => { const it = e.target.closest('.ef-reel__item'); if (it) pick(items.indexOf(it)); });
    el.addEventListener('wheel', e => {
      e.preventDefault();
      const now = performance.now();
      if (now - last < 230) return;            // 一格滚完再接下一格
      last = now;
      pick(cur + (e.deltaY > 0 ? 1 : -1));
    }, { passive: false });
    el.addEventListener('keydown', e => {
      if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); pick(cur + (e.key === 'ArrowDown' ? 1 : -1)); if (items[cur]) items[cur].focus(); }
    });
    refresh();
    return { pick, refresh, get index() { return cur; } };
  };

  /* 频谱带（样式见 .ef-wave）：sample(n) 每帧返回 n 个 0–1 的数（没有声音时返回 null，条就伏在线上）。
     条宽 10.5、间隔 3，从底边的亮线往上长，高度每帧向目标靠三成五。返回 { stop() }。 */
  EF.wave = function (el, sample, o) {
    o = o || {};
    const cv = el.querySelector('canvas') || el.appendChild(document.createElement('canvas'));
    const g = cv.getContext('2d');
    let n = 0, h = [], raf = 0, W = 0, H = 0, dpr = 1;
    const size = () => {
      dpr = Math.max(1, Math.min(3, window.devicePixelRatio || 1));
      const r = el.getBoundingClientRect(), s = r.width / (el.offsetWidth || 1) || 1;      // 页面整体缩放时按屏幕像素出图
      W = el.offsetWidth; H = el.offsetHeight;
      cv.width = Math.round(W * dpr * s); cv.height = Math.round(H * dpr * s);
      g.setTransform(cv.width / W, 0, 0, cv.height / H, 0, 0);
      n = Math.ceil(W / 13.5);
      while (h.length < n) h.push(0);
    };
    const tick = () => {
      raf = requestAnimationFrame(tick);
      if (!W) size();
      const d = sample ? sample(n) : null, max = o.max || H - 18;
      const m = (getComputedStyle(el).color.match(/[\d.]+/g) || [181, 156, 251]).map(Number);
      const mix = p => 'rgb(' + [0, 1, 2].map(i => Math.round(m[i] * p + 255 * (1 - p))).join(',') + ')';
      g.clearRect(0, 0, W, H);
      const grad = g.createLinearGradient(0, H - max, 0, H);
      grad.addColorStop(0, mix(.78));
      grad.addColorStop(.75, mix(.55));
      grad.addColorStop(1, 'rgba(255,255,255,.2)');
      g.fillStyle = grad;
      g.globalAlpha = .72;
      for (let i = 0; i < n; i++) {
        const t = d ? Math.max(0, Math.min(1, d[i] || 0)) : 0;
        h[i] += (t - h[i]) * .35;
        const px = 2 + h[i] * (max - 2);
        g.fillRect(i * 13.5 + 1.5, H - px, 10.5, px);
      }
    };
    const ro = window.ResizeObserver ? new ResizeObserver(size) : null;
    if (ro) ro.observe(el);
    raf = requestAnimationFrame(tick);
    return { stop() { cancelAnimationFrame(raf); if (ro) ro.disconnect(); } };
  };

  global.EF = EF;
})(window);
