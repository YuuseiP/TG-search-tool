/* TeleScope 的主题开关：终末地（默认）/ 基石 · 暗场 / 基石 · 纸场。
   只做三件事：换样式表；摆「基石」的装饰（星、名牌、右边的字形柱）；接设置页里那排选项。业务逻辑一概不碰。
   放在 <head> 里、样式表后面同步执行：第一帧画出来之前主题就定了，不会先闪一下别的主题。
   选的是哪一套记在这台电脑的浏览器里（localStorage），不经过后端。 */
(() => {
  'use strict';

  const KEY = 'telescope.theme';
  const THEMES = {
    endfield: { skin: 'endfield', color: '#0c0c0c' },
    'foundation-dark': { skin: 'foundation', field: 'dark', color: '#030615' },
    'foundation-paper': { skin: 'foundation', field: 'paper', color: '#D0D9DF' },
  };
  /* 五个页面各配一位「基石」成员的字形柱。left / top / h 是它在右边那一条里的位置和高度（像素，舞台坐标）：
     窄的顶天立地，宽的缩一号、露出磨损的那一头。 */
  const PILLARS = {
    search: { no: '01', name: 'enigmata', left: -36, top: 0, h: 1080 },
    saved: { no: '02', name: 'frith', left: -26, top: 216, h: 864 },
    groups: { no: '03', name: 'servitude', left: -22, top: 0, h: 1080 },
    sources: { no: '04', name: 'nascence', left: 8, top: 0, h: 886 },
    settings: { no: '05', name: 'justice', left: -45, top: 0, h: 1080 },
  };

  const root = document.documentElement;
  const links = () => [...document.querySelectorAll('link[data-skin]')];
  const read = () => { try { const v = localStorage.getItem(KEY); return THEMES[v] ? v : 'endfield'; } catch (error) { return 'endfield'; } };
  const save = (name) => { try { localStorage.setItem(KEY, name); } catch (error) { /* 存不了就只管这一次 */ } };
  const reduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  let current = read();
  let busy = false;

  function setAttrs(name) {
    const theme = THEMES[name];
    root.dataset.theme = theme.skin;
    if (theme.field) root.setAttribute('data-fd-field', theme.field); else root.removeAttribute('data-fd-field');
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = theme.color;
  }

  /* 把某一套的样式表打开，等它们载完（已经载过的立刻算完）。 */
  function load(skin) {
    return Promise.all(links().filter((link) => link.dataset.skin === skin).map((link) => new Promise((done) => {
      link.disabled = false;
      if (link.sheet) { done(); return; }
      const timer = setTimeout(done, 2500);
      const finish = () => { clearTimeout(timer); done(); };
      link.addEventListener('load', finish, { once: true });
      link.addEventListener('error', finish, { once: true });
    })));
  }
  const unload = (skin) => links().forEach((link) => { if (link.dataset.skin === skin) link.disabled = true; });

  /* 第一帧之前：定下属性，只留当前这一套的样式表 */
  setAttrs(current);
  links().forEach((link) => { link.disabled = link.dataset.skin !== THEMES[current].skin; });
  /* 换主题时新画面从按下的那一点往外铺开（视图转场）；默认的交叉淡化关掉 */
  document.head.appendChild(document.createElement('style')).textContent = '::view-transition-old(root), ::view-transition-new(root) { animation: none; mix-blend-mode: normal; }';

  const activeView = () => { const view = document.querySelector('.view.active'); return view ? view.id.replace(/-view$/, '') : 'search'; };

  /* ---------- 「基石」的装饰层 ---------- */
  function drawPillar(view) {
    const host = document.getElementById('fdx-pillar');
    if (!host || !window.FD) return;
    const pick = PILLARS[view] || PILLARS.search;
    host.style.left = pick.left + 'px';
    host.style.top = pick.top + 'px';
    host.style.height = pick.h + 'px';
    window.FD.pillar(host, pick.name, { reveal: true });
    window.FD.reveal(host);
    const member = host.dataset.fdName || pick.name;
    const no = document.getElementById('fdx-no');
    if (no) { no.textContent = 'Archive · '; no.appendChild(document.createElement('b')).textContent = pick.no; }
    const script = document.getElementById('fdx-vscript');
    if (script) script.replaceChildren(window.FD.script(member, { vertical: true }));
  }

  function mount() {
    const page = document.getElementById('page');
    if (!page || !window.FD || document.getElementById('fdx-deco')) return;
    const deco = document.createElement('div');
    deco.id = 'fdx-deco';
    deco.className = 'fdx-deco';
    deco.setAttribute('aria-hidden', 'true');
    deco.innerHTML = '<div class="fd-stars" data-fd-stars="300"></div>'
      + '<div class="fdx-brand"><i class="fd-y"></i><span>TeleScope</span></div>'
      + '<div class="fdx-strip"><div class="fd-grid"></div><div class="fdx-pillar" id="fdx-pillar"></div>'
      + '<div class="fdx-side"><span class="fd-no" id="fdx-no"></span><span class="fdx-vscript" id="fdx-vscript"></span></div></div>';
    page.prepend(deco);
    window.FD.init(deco);
    drawPillar(activeView());
  }

  function unmount() {
    const deco = document.getElementById('fdx-deco');
    if (!deco) return;
    deco.querySelectorAll('[data-fd-stars]').forEach((element) => { if (element._fd && element._fd.stop) element._fd.stop(); });
    deco.remove();
  }

  /* ---------- 换主题 ---------- */
  function wipe(apply, origin) {
    if (reduced() || !document.startViewTransition) return Promise.resolve(apply());
    let x = window.innerWidth / 2; let y = window.innerHeight / 2;
    if (origin && origin.getBoundingClientRect) { const box = origin.getBoundingClientRect(); x = box.left + box.width / 2; y = box.top + box.height / 2; }
    const far = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
    const transition = document.startViewTransition(apply);
    transition.ready.then(() => root.animate(
      { clipPath: ['circle(0px at ' + x + 'px ' + y + 'px)', 'circle(' + far + 'px at ' + x + 'px ' + y + 'px)'] },
      { duration: 500, easing: 'cubic-bezier(.12, .4, .21, 1)', pseudoElement: '::view-transition-new(root)' })).catch(() => {});
    return transition.finished.catch(() => {});
  }

  async function choose(name, origin) {
    if (!THEMES[name] || name === current || busy) return false;
    const from = THEMES[current]; const to = THEMES[name];
    busy = true;
    current = name;
    save(name);
    try {
      await wipe(async () => {
        if (from.skin !== to.skin) await load(to.skin);        // 先把新的一套载好，再一口气换过去，中间不露没上样式的页面
        setAttrs(name);
        if (from.skin === to.skin) return;
        unload(from.skin);
        if (to.skin === 'foundation') mount(); else unmount();
      }, origin);
    } finally {
      busy = false;
    }
    syncPicker();
    window.dispatchEvent(new Event('resize'));
    return true;
  }

  /* ---------- 设置页里的那排选项 ---------- */
  let picker = null;
  const pickerOptions = () => [...document.querySelectorAll('#theme-picker .ef-seg__opt')];
  function syncPicker() {
    const index = pickerOptions().findIndex((option) => option.dataset.themeValue === current);
    if (index < 0) return;
    if (picker) picker.set(index, true); else pickerOptions().forEach((option, at) => option.setAttribute('aria-pressed', String(at === index)));
  }
  function bindPicker() {
    const seg = document.getElementById('theme-picker');
    if (!seg) return;
    pickerOptions().forEach((option) => option.setAttribute('aria-pressed', String(option.dataset.themeValue === current)));
    const onChange = (index, option) => { choose(option.dataset.themeValue, option).then((changed) => { if (!changed) syncPicker(); }); };
    if (window.EF && typeof window.EF.seg === 'function') picker = window.EF.seg(seg, onChange);
    else pickerOptions().forEach((option, index) => option.addEventListener('click', () => onChange(index, option)));
  }

  function start() {
    bindPicker();
    if (THEMES[current].skin === 'foundation') mount();
    /* 换页面时换一根字形柱 */
    let shown = activeView();
    const watcher = new MutationObserver(() => {
      const view = activeView();
      if (view === shown) return;
      shown = view;
      if (THEMES[current].skin === 'foundation') drawPillar(view);
    });
    document.querySelectorAll('.view').forEach((view) => watcher.observe(view, { attributes: true, attributeFilter: ['class'] }));
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();

  window.TeleScopeTheme = { get: () => current, set: (name, origin) => choose(name, origin), list: () => Object.keys(THEMES) };
})();
