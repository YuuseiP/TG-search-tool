/* 「基石」风格 · endfield-foundation 的脚本：window.FD
 * 图形件（基石文字、字形柱、徽记、记号、光环、星场、蓝图盘）和件的行为都挂在这里。
 * 每个接口在 docs/parts.md 或 docs/motion.md 里有一节。
 */
(() => {
  const FD = (window.FD = window.FD || {});
  const NS = 'http://www.w3.org/2000/svg';
  const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const S = (tag, attrs, kids) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs || {}) if (attrs[k] != null) e.setAttribute(k, attrs[k]);
    [].concat(kids || []).forEach((c) => c && e.appendChild(c));
    return e;
  };
  const rnd = (a) => () => { a |= 0; a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const f1 = (n) => Math.round(n * 10) / 10;
  const ci = (x, y, r) => `M${f1(x - r)} ${f1(y)}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`;
  const rad = (d) => (d * Math.PI) / 180;
  const pol = (cx, cy, r, deg) => [f1(cx + r * Math.cos(rad(deg))), f1(cy + r * Math.sin(rad(deg)))];
  let uid = 0;

  /* ───────────────────────── 统一动效（脚本里用） ───────────────────────── */
  FD.motion = {
    ease: { fade: 'cubic-bezier(.24,.12,.51,1)', move: 'cubic-bezier(.12,.4,.21,1)', soft: 'cubic-bezier(.38,.09,.66,1)' },
    t1: 100, t2: 133, t3: 200, t4: 333, t5: 500, t6: 750, beat: 33, stamp: 67, still: 1200,
  };

  /* ───────────────────────── 基石文字 ─────────────────────────
   * 单线字母表，和拉丁字母一一对应。格高 8，线宽 0.9。
   * e h l n t 照社区整理的字母表画，m 照它的文字说明（三个圆摆成三角）；其余是按同一套造字法推的。 */
  const bars = (n, x0 = 0.45) => Array.from({ length: n }, (_, i) => `M${f1(x0 + i * 1.8)} 0V8`).join('');
  const G = {
    a: [4.8, 'M0 8L2.4 0L4.8 8'],
    b: [5.2, 'M0 0V8H3A2.2 2.2 0 0 0 3 3.6H1.4'],
    c: [4.4, 'M4.4 0H0V8H4.4'],
    d: [5.4, 'M0 0H1.4A4 4 0 0 1 1.4 8H0Z'],
    e: [4.6, 'M0 8V0H2.2A2.4 2.4 0 0 1 2.2 4.8H1.3'],
    f: [4.4, 'M4.4 0H0V8M1.6 4H4'],
    g: [4.6, 'M4.6 0H0V8H4.6V4.4H2.4'],
    h: [4.8, 'M0 0H4.8L2.4 6.4ZM3.3 6.1L4.5 8'],
    i: [2.6, 'M0 1.3A1.3 1.3 0 0 1 2.6 1.3V6.7A1.3 1.3 0 0 1 0 6.7Z'],
    j: [3.8, 'M3.8 0V5.9A1.9 1.9 0 0 1 0 5.9'],
    k: [4.6, 'M0 0V8M4.6 0L1.4 4L4.6 8'],
    l: [4, 'M0 0H4V4.6H0ZM0 5.9H4V8H0Z'],
    m: [5.6, ci(2.8, 1.9, 1.4) + ci(1.4, 6.2, 1.4) + ci(4.2, 6.2, 1.4)],
    n: [4.8, ci(1.5, 1.5, 1.5) + 'M4.4 .6L.9 8H4.8'],
    o: [5.2, ci(2.6, 3, 2.6) + 'M.5 8H4.7'],
    p: [4.4, 'M0 8V0H4.4V4.4H1.5'],
    q: [4.8, 'M0 0H4.4V5.8H0ZM2.6 5.8L4.8 8'],
    r: [4.6, 'M0 8V0H4.2V4H0M2 4L4.6 8'],
    s: [4.4, 'M4.4 0H0L2.6 4L0 8H4.4'],
    t: [4.4, 'M4.4 0H1.6V4H0V8H4.4M2.9 4H4.4'],
    u: [4.6, 'M0 0V5.7A2.3 2.3 0 0 0 4.6 5.7V0'],
    v: [4.8, 'M0 0L2.4 8L4.8 0M2.4 0V3.2'],
    w: [6, 'M0 0L1.5 8L3 2.6L4.5 8L6 0'],
    x: [4.6, 'M0 0L4.6 8M4.6 0L0 8'],
    y: [4.8, 'M0 0L2.4 4L4.8 0M2.4 4V8'],
    z: [4.6, 'M0 1.7V0H4.6L1.2 8'],
    0: [3.6, ci(1.8, 4, 1.8)],
    1: [0.9, bars(1)], 2: [2.7, bars(2)], 3: [4.5, bars(3)], 4: [6.3, bars(4)],
    5: [3.4, 'M.45 8V0H3.4'],
    6: [5.2, 'M.45 8V0H3.4' + bars(1, 4.75)], 7: [7, 'M.45 8V0H3.4' + bars(2, 4.75)], 8: [8.8, 'M.45 8V0H3.4' + bars(3, 4.75)],
    9: [7.6, 'M.45 8V0H3.4' + ci(5.8, 4, 1.8)],
    '.': [0.9, 'M0 7.55H.9'], ',': [0.9, 'M0 7.55H.9'], '-': [2.6, 'M0 4H2.6'], ':': [0.9, 'M0 2.6H.9M0 7.55H.9'], '/': [3, 'M0 8L3 0'],
  };
  FD.glyphs = G;

  /** 一串基石文字 → svg。高度跟字号走（1em），颜色跟文字走。
   *  opts: weight 线宽（格）、gap 字距、space 词距、rule 画一条贯通的底线、vertical 竖排（顺时针转 90°） */
  FD.script = (text, { weight = 0.9, gap = 1.5, space = 3.4, rule = false, vertical = false } = {}) => {
    let x = 0, d = '';
    for (const ch of String(text).toLowerCase()) {
      const g = G[ch];
      if (!g) { x += space; continue; }
      d += g[1].replace(/([MLHVAZ])([^MLHVAZ]*)/gi, (m, c, a) => {
        // 只有大写的绝对坐标要平移；圆用的是小写 a（相对），不动
        const n = a.trim().split(/[\s,]+/).filter(Boolean).map(Number);
        if (c === 'M' || c === 'L') return c + n.map((v, i) => (i % 2 ? v : f1(v + x))).join(' ');
        if (c === 'H') return c + f1(n[0] + x);
        if (c === 'A') return c + n.map((v, i) => (i % 7 === 5 ? f1(v + x) : v)).join(' ');
        return m;
      });
      x += g[0] + gap;
    }
    const w = Math.max(x - gap, 0.1), p = weight / 2 + 0.1;
    if (rule) d += `M0 8H${f1(w)}`;
    const vb = [-p, -p, f1(w + 2 * p), f1(8 + 2 * p)];
    const ratio = vb[2] / vb[3];
    const svg = S('svg', {
      class: 'fd-script', viewBox: vertical ? `${-p} ${-p} ${vb[3]} ${vb[2]}` : vb.join(' '), role: 'img', 'aria-label': String(text),
      fill: 'none', stroke: 'currentColor', 'stroke-width': weight, 'stroke-miterlimit': 8,
    }, S('path', { d, transform: vertical ? `translate(${f1(8)} 0) rotate(90)` : null }));
    svg.style.cssText = vertical ? `width:1em;height:${f1(ratio)}em` : `height:1em;width:${f1(ratio)}em`;
    return svg;
  };

  /* ───────────────────────── 记号：Y 形标、四芒星、印章 ───────────────────────── */
  const MARK = {
    // Y 形标：两层斜翼 + 立柱 + 中心小菱。原作贴在柱顶和画面四角
    y: ['0 0 100 110', 'M45 50h10v60h-10ZM57 33L100 13V24L57 44ZM57 49L100 29V40L57 60ZM43 33L0 13V24L43 44ZM43 49L0 29V40L43 60ZM50 26l5 7-5 7-5-7Z'],
    // 四芒星：四条内凹的边
    star: ['-50 -50 100 100', 'M0 -50Q5 -5 50 0Q5 5 0 50Q-5 5 -50 0Q-5 -5 0 -50Z'],
    // 细十字准星
    cross: ['-50 -50 100 100', 'M-2 -50h4v100h-4ZM-50 -2h100v4h-100Z'],
  };
  /** 一枚记号 → svg（颜色跟文字走，大小 1em）。name: y / star / cross / seal */
  FD.mark = (name = 'y') => {
    if (name === 'seal') return FD.seal();
    const m = MARK[name] || MARK.y;
    const svg = S('svg', { class: 'fd-mark', viewBox: m[0], 'aria-hidden': 'true', fill: 'currentColor' }, S('path', { d: m[1] }));
    return svg;
  };
  /** 印章块：四个基石字用粗线挤在一个方块里（原作柱顶那枚方印的做法）。 */
  FD.seal = (text = 'fndt') => {
    const g = S('g', { fill: 'none', stroke: 'currentColor', 'stroke-width': 1.7, 'stroke-linejoin': 'miter' });
    [...String(text).toLowerCase()].slice(0, 4).forEach((ch, i) => {
      const gl = G[ch] || G.t, k = 6.2 / Math.max(gl[0], 5.6);
      g.appendChild(S('path', { d: gl[1], transform: `translate(${1.2 + (i % 2) * 8.4 + (6.2 - gl[0] * k) / 2} ${1.2 + (i >> 1) * 9.2}) scale(${f1(k * 10) / 10} .95)` }));
    });
    return S('svg', { class: 'fd-mark fd-mark--seal', viewBox: '0 0 17 19', 'aria-hidden': 'true' }, g);
  };

  /* ───────────────────────── 徽记 ─────────────────────────
   * 每枚画在以 (0,0) 为心、约 ±100 的盒子里。返回 [填充路径, 描线路径, 描线宽]。 */
  const EMBLEM = {
    // ∞ + 四芒星（Timeless Nascence）
    inf: () => ['M0 -62Q7 -7 62 0Q7 7 0 62Q-7 7 -62 0Q-7 -7 0 -62Z', 'M0 0C28 -58 104 -58 104 0S28 58 0 0S-104 -58 -104 0S-28 58 0 0', 20],
    // 蛇形 S + 横杠（Constructic Servitude）
    serpent: () => [ci(40, -62, 13) + ci(-40, 62, 13) + 'M-80 -9h160v18h-160Z', 'M40 -62A44 44 0 1 0 0 0A44 44 0 1 1 -40 62', 20],
    // 焰环日轮（Restored Justice）
    sun: () => {
      let d = '';
      for (let i = 0; i < 12; i++) {
        const a = (i / 12) * 360, [x1, y1] = pol(0, 0, 48, a - 11), [x2, y2] = pol(0, 0, 48, a + 11), [x3, y3] = pol(0, 0, 100, a + 20), [xc, yc] = pol(0, 0, 70, a - 6);
        d += `M${x1} ${y1}Q${xc} ${yc} ${x3} ${y3}L${x2} ${y2}Z`;
      }
      return [d + ci(0, 0, 52) + ci(0, 0, 30), '', 0, 'evenodd'];
    },
    // 荆环 + 百合（Young Death）
    wreath: () => {
      let d = '';
      for (let i = 0; i < 16; i++) {
        const a = (i / 16) * 360;
        const p = [pol(0, 0, 76, a), pol(0, 0, 98, a + 10), pol(0, 0, 90, a + 16), pol(0, 0, 100, a + 24), pol(0, 0, 80, a + 20), pol(0, 0, 70, a + 13)];
        d += 'M' + p.map((q) => q.join(' ')).join('L') + 'Z';
      }
      const lily = 'M0 -48C14 -30 12 -8 4 8H-4C-12 -8 -14 -30 0 -48ZM-8 6C-22 -18 -44 -26 -52 -12C-36 -12 -26 0 -18 16ZM8 6C22 -18 44 -26 52 -12C36 -12 26 0 18 16ZM-5 14h10v34h-10ZM-24 22h48v8h-48Z';
      return [d + lily, '', 0];
    },
    // 放射扇（Nostalgic Frith）
    fan: () => {
      // 两翼各九根放射条（从水平往上翻开，越往上越长），中间一竖两撇
      let d = 'M-4 -46h8v48h-8ZM-9 12L-44 34L-39 42L-4 20ZM9 12L44 34L39 42L4 20Z';
      for (const side of [-1, 1]) for (let i = 0; i < 9; i++) {
        const t = 3 + i * 5.6, a = side > 0 ? -t : 180 + t, r0 = 44, r1 = 84 + i * 3, w = 1.9;
        const p = [pol(0, 0, r0, a - w), pol(0, 0, r1, a - w * 0.7), pol(0, 0, r1, a + w * 0.7), pol(0, 0, r0, a + w)];
        d += 'M' + p.map((q) => q.join(' ')).join('L') + 'Z';
      }
      return [d, '', 0];
    },
    // 杏仁形 + 四芒星（Logical Enigmata）
    vesica: () => ['M0 -40Q5 -5 40 0Q5 5 0 40Q-5 5 -40 0Q-5 -5 0 -40Z', 'M0 -100A140 140 0 0 0 0 100A140 140 0 0 0 0 -100M-100 0H100M0 -100L-30 0L0 100M0 -100L30 0L0 100', 5],
  };
  FD.emblems = Object.keys(EMBLEM);
  /** 单独取一枚徽记 → svg（1em 见方，颜色跟文字走）。 */
  FD.emblem = (name) => {
    const [fill, line, lw, rule] = (EMBLEM[name] || EMBLEM.inf)();
    return S('svg', { class: 'fd-emblem', viewBox: '-112 -112 224 224', 'aria-hidden': 'true' }, [
      line && S('path', { d: line, fill: 'none', stroke: 'currentColor', 'stroke-width': lw }),
      S('path', { d: fill, fill: 'currentColor', 'fill-rule': rule || 'nonzero' }),
    ]);
  };

  /* ───────────────────────── 字形柱 ─────────────────────────
   * 画在 440×1080 的盒子里（柱子约占画面宽的 22%，上下出血）。
   * 柱身是一条复合路径，用 evenodd 填：两块叠在一起的地方自动翻面（原作的棋盘格就是这么来的）。 */
  const P = {
    r: (x, y, w, h) => `M${x} ${y}h${w}v${h}h${-w}Z`,
    // 条：t / b 是上、下端要不要做成半圆
    bar: (x, y, w, h, t = 0, b = 0) => { const r = w / 2; return `M${x} ${y + (t ? r : 0)}` + (t ? `a${r} ${r} 0 0 1 ${w} 0` : `h${w}`) + `V${y + h - (b ? r : 0)}` + (b ? `a${r} ${r} 0 0 1 ${-w} 0` : `h${-w}`) + 'Z'; },
    // U 叉：dir 1 开口朝上（圆底），-1 开口朝下（圆顶）；th 是壁厚
    fork: (x, y, w, h, th, dir = 1) => (dir > 0 ? P.bar(x, y, w, h, 0, 1) + P.bar(x + th, y, w - 2 * th, h - th, 0, 1) : P.bar(x, y, w, h, 1, 0) + P.bar(x + th, y + th, w - 2 * th, h - th, 1, 0)),
    poly: (pts) => 'M' + pts.map((p) => p.join(' ')).join('L') + 'Z',
    c: ci,
  };
  FD.shape = P;
  // 带刺的枝：一条折线，每一节先甩出一根刺再回到主干（Young Death 的荆棘线稿）
  P.thorn = (x0, y0, x1, y1, n = 8, amp = 40, seed = 3) => {
    const r = rnd(seed), dx = (x1 - x0) / n, dy = (y1 - y0) / n, L = Math.hypot(dx, dy) || 1, nx = -dy / L, ny = dx / L;
    let d = `M${x0} ${y0}`;
    for (let i = 1; i <= n; i++) {
      const s = i % 2 ? 1 : -1, px = x0 + dx * i + nx * amp * 0.25 * s, py = y0 + dy * i + ny * amp * 0.25 * s, k = 0.7 + r() * 0.6;
      d += `L${f1(px - dx * 0.35 + nx * amp * s * k)} ${f1(py - dy * 0.35 + ny * amp * s * k)}L${f1(px)} ${f1(py)}`;
    }
    return d;
  };

  const PILLAR = {
    // Timeless Nascence：上面一排 U 叉，中间盾形，下面一排拱
    nascence: () => ({
      body: [P.fork(45, -60, 165, 232, 50, 1), P.r(116, -60, 24, 150), P.fork(230, -60, 165, 232, 50, 1), P.r(301, -60, 24, 150),
        'M45 250H395V370A175 175 0 0 1 45 370Z', P.r(98, 250, 6, 300),
        P.fork(45, 640, 165, 520, 50, -1), P.r(116, 770, 24, 400), P.fork(230, 640, 165, 520, 50, -1), P.r(301, 770, 24, 400)],
      emblem: ['inf', 220, 398, 1.45],
      lines: ['M220 398m-250 0a250 160 -34 1 0 500 0a250 160 -34 1 0 -500 0', 'M220 398m-150 0a150 150 0 1 0 300 0a150 150 0 1 0 -300 0'],
      lineW: [2, 1.5],
      hair: [-27, 513], key: [16, 14], seal: [-26, 30, 56, 0], y: [352, -4, 130, -16], wear: 'bottom', name: 'timeless nascence',
    }),
    // Constructic Servitude：高条顶上开叉，细颈上盘着蛇形
    servitude: () => ({
      body: [P.r(52, -40, 30, 1160), 'M100 -60H290V560L250 600V1140H140V600L100 560Z', P.bar(158, -60, 74, 250, 0, 1), P.bar(292, 650, 40, 520, 1, 0)],
      emblem: ['serpent', 195, 410, 1.55],
      lines: ['M195 196V720'],
      hair: [40, 306], key: [-14, 14], seal: [112, 36, 44, 1], y: [300, 14, 132, 0], wear: 'bottom', name: 'constructic servitude',
    }),
    // Restored Justice：四根长条 + 尖刃 + 横贯的长梭和菱，叠出棋盘
    justice: () => ({
      body: [P.fork(100, -40, 78, 172, 26, 1), P.fork(262, -40, 78, 172, 26, 1), P.fork(100, 150, 78, 990, 26, -1), P.fork(262, 150, 78, 990, 26, -1),
        P.poly([[196, -20], [244, -20], [244, 104], [220, 196], [196, 104]]), P.r(207, 590, 26, 560),
        P.poly([[-70, 300], [92, 284], [348, 284], [510, 300], [348, 316], [92, 316]]), P.poly([[220, 186], [334, 300], [220, 414], [106, 300]])],
      plates: [P.r(186, 500, 68, 74)],
      emblem: ['sun', 220, 336, 0.92],
      hair: [88, 352], key: [10, -10], seal: [192, 508, 56, 1], star: [432, 800, 96], wear: 'both', name: 'restored justice',
    }),
    // Logical Enigmata：两根通天直条 + 杏仁形的作图线
    enigmata: () => ({
      // 杏仁形的作图线大半露在柱身左边（盒子外面），柱身是右边三根宽窄不一的直条
      body: [P.r(66, -40, 91, 1160), P.r(174, -40, 33, 1160), P.r(234, -40, 88, 1160), P.r(322, 356, 53, 343)],
      emblem: ['vesica', 167, 542, 0],
      lines: ['M-40 40A667 667 0 0 0 -40 1048A667 667 0 0 0 -40 40', 'M-40 150A470 470 0 0 0 -40 938', 'M-190 542H420',
        'M-40 1048L-200 760M-40 1048L-120 730M-40 1048V720M-40 1048L40 730M-40 1048L120 760', 'M-40 40L-200 328M-40 40L-120 358M-40 40V368M-40 40L40 358M-40 40L120 328',
        'M20 150A560 560 0 0 1 20 938', 'M10 349A270 270 0 0 1 10 739', 'M167 412Q180 528 375 542Q180 556 167 672Q154 556 -40 542Q154 528 167 412Z'],
      lineW: [6, 1.5, 1.5, 1.5, 1.5, 9, 5, 3],
      fills: ['M120 496Q127 536 196 542Q127 548 120 588Q113 548 44 542Q113 536 120 496Z', ci(214, 542, 7)],
      hair: [157, 12], key: [14, 0], seal: [392, 250, 44, 0], wear: 'bottom', name: 'logical enigmata',
    }),
    // Young Death：三个圆叠成一串，斜线切开，中间荆环
    death: () => ({
      union: [ci(250, 96, 158), ci(250, 472, 158), ci(250, 848, 158), P.poly([[330, 200], [408, 278], [170, 520], [92, 442]]), P.poly([[330, 580], [408, 658], [170, 900], [92, 822]])],
      body: [],
      emblem: ['wreath', 250, 472, 1.3],
      knock: ['M448 176L52 572', 'M462 190L66 586', 'M448 552L52 948', 'M434 538L38 934', 'M176 800L324 896M324 800L176 896'],
      knockW: [6, 2, 6, 2, 26],
      lines: [ci(250, 96, 176), ci(250, 472, 176), ci(250, 848, 176), P.thorn(30, 300, 436, 30, 18, 24, 5), P.thorn(20, 1010, 410, 720, 18, 24, 8), P.thorn(36, 250, 70, 930, 22, 20, 11)],
      lineW: [1.5, 1.5, 1.5, 2.5, 2.5, 2.5],
      hair: [58], key: [0, 0], seal: [330, 250, 46, 0], star: [58, 60, 70], wear: 'both', name: 'young death',
    }),
    // Nostalgic Frith：两根斜插的长条落进一串错开的圆角块，放射扇压在最上面那块的中心
    frith: () => ({
      union: [P.poly([[250, -60], [330, -60], [150, 330], [70, 330]]), P.poly([[350, -60], [430, -60], [250, 330], [170, 330]]),
        'M200 318H240A146 146 0 0 1 240 610H200A146 146 0 0 1 200 318Z', P.r(196, 596, 110, 70),
        'M236 652H296A126 126 0 0 1 296 904H236A126 126 0 0 1 236 652Z', P.bar(262, 930, 150, 240, 1, 0)],
      body: [],
      emblem: ['fan', 220, 452, 1.7],
      lines: ['M44 464a176 176 0 1 0 352 0a176 176 0 1 0 -352 0', 'M60 250V1100'],
      lineW: [1.5, 1.5],
      hair: [226], key: [18, 16], seal: [60, 96, 46, 0], wear: 'top', name: 'nostalgic frith',
    }),
  };
  FD.pillars = Object.keys(PILLAR);

  /** 往 host 里画一根字形柱。what: 六根现成的名字，或者一份配方对象（字段见 docs/parts.md「字形柱」）。
   *  opts: seed 磨损的随机种子、wear 磨损量 0–1、reveal 画完先藏着等 FD.reveal */
  FD.pillar = (host, what = 'nascence', { seed = 7, wear = 1, reveal = false } = {}) => {
    const R = typeof what === 'string' ? (PILLAR[what] || PILLAR.nascence)() : what;
    const id = 'fdp' + ++uid, W = 440, H = 1080, rand = rnd(seed + (typeof what === 'string' ? what.length : 3) * 31);
    const bodyD = (R.body || []).join(''), unionD = R.union || [];
    const bodyShapes = () => [bodyD && S('path', { d: bodyD, 'fill-rule': 'evenodd' }), ...unionD.map((d) => S('path', { d })), ...(R.plates || []).map((d) => S('path', { d }))];
    const big = { x: -160, y: -80, width: W + 320, height: H + 160 };
    // 磨损分两样。砂粒：只在磨损的那一端，一张渐变（越白磨得越狠）过噪声阈值，越靠端头越密；
    // 墨点：整根都有，成团飞溅，大多很小、偶尔一颗大的。落在柱身上的把柱身点穿，落在柱外的印成墨色。
    const wk = R.wear || 'bottom';
    const stops = { bottom: [[0, 0], [0.66, 0], [0.86, 0.5], [1, 0.74]], top: [[0, 0.74], [0.14, 0.5], [0.34, 0], [1, 0]], both: [[0, 0.64], [0.1, 0.4], [0.24, 0], [0.7, 0], [0.88, 0.5], [1, 0.74]] }[wk].map(([o, v]) => [o, v * wear]);
    let splat = '';
    if (wear > 0) {
      const g = () => (rand() + rand() + rand() - 1.5) / 1.5;
      const blot = (cx, cy, sp, n) => { for (let i = 0; i < n; i++) { const t = rand(), r = t > 0.985 ? 4.5 + rand() * 4.5 : t > 0.9 ? 2 + rand() * 2.2 : 0.5 + rand() * 1.2; splat += ci(f1(cx + g() * sp), f1(cy + g() * sp * 1.3), f1(r)); } };
      ({ bottom: [[0.5, 1]], top: [[0, 0.5]], both: [[0, 0.3], [0.7, 1]] })[wk].forEach((z) => { for (let k = 0; k < 3; k++) blot(50 + rand() * 340, (z[0] + rand() * (z[1] - z[0])) * H, 60 + rand() * 70, Math.round(110 * wear)); });
      for (let k = 0; k < 3; k++) blot(40 + rand() * 360, rand() * H, 80 + rand() * 90, Math.round(40 * wear));
    }
    const gray = (v) => { const n = Math.round(Math.max(0, Math.min(1, v)) * 255); return `rgb(${n},${n},${n})`; };
    const defs = S('defs', {}, [
      S('linearGradient', { id: id + 'g', x1: 0, y1: 0, x2: 0, y2: 1 }, stops.map(([o, v]) => S('stop', { offset: o, 'stop-color': gray(v) }))),
      S('filter', { id: id + 'f', x: 0, y: 0, width: 1, height: 1, 'color-interpolation-filters': 'sRGB' }, [
        S('feTurbulence', { type: 'fractalNoise', baseFrequency: '.62', numOctaves: 2, seed: seed + 2, result: 'a' }),
        S('feTurbulence', { type: 'fractalNoise', baseFrequency: '.03 .018', numOctaves: 2, seed: seed + 9, result: 'b' }),
        S('feComposite', { in: 'a', in2: 'b', operator: 'arithmetic', k1: 0, k2: 0.5, k3: 0.5, k4: 0, result: 'n' }),
        S('feColorMatrix', { in: 'n', type: 'matrix', values: '1 0 0 0 0 0 1 0 0 0 0 0 1 0 0 0 0 0 0 1', result: 'n1' }),
        S('feComposite', { in: 'n1', in2: 'SourceGraphic', operator: 'arithmetic', k1: 0, k2: 1, k3: 1, k4: -0.5, result: 's' }),
        S('feColorMatrix', { in: 's', type: 'matrix', values: '0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 16 0 0 0 -9.3' }),
      ]),
      S('mask', { id: id + 'w', maskUnits: 'userSpaceOnUse', ...big }, [S('rect', { ...big, fill: '#fff' }), S('rect', { ...big, fill: `url(#${id}g)`, filter: `url(#${id}f)` }), splat && S('path', { d: splat, fill: '#000' })]),
      S('mask', { id: id + 'i', maskUnits: 'userSpaceOnUse', ...big }, S('g', { fill: '#fff' }, bodyShapes())),
      S('mask', { id: id + 'o', maskUnits: 'userSpaceOnUse', ...big }, [S('rect', { ...big, fill: '#fff' }), S('g', { fill: '#000' }, bodyShapes())]),
    ]);
    // 套版线：柱身的轮廓线整体错开几像素（像印刷没对准的那一版）
    const [kx, ky] = R.key || [14, 14];
    const key = S('g', { class: 'fd-pillar__key', fill: 'none', stroke: 'var(--fd-pillar-ink)', 'stroke-width': 1.5 }, [
      (kx || ky) && S('g', { transform: `translate(${kx} ${ky})` }, bodyShapes()),
      ...(R.hair || []).map((x) => S('path', { d: `M${x} -80V${H + 80}`, 'stroke-width': 1 })),
    ]);
    const body = S('g', { class: 'fd-pillar__body', fill: 'var(--fd-pillar-ink)', mask: wear > 0 ? `url(#${id}w)` : null }, bodyShapes());
    // 徽记和作图线：压在柱身上的部分翻成底色，露在外面的部分是墨色
    const overlay = () => {
      const kids = [];
      (R.lines || []).forEach((d, i) => kids.push(S('path', { d, fill: 'none', 'stroke-width': (R.lineW || [])[i] || 2 })));
      (R.fills || []).forEach((d) => kids.push(S('path', { d, stroke: 'none' })));
      if (R.emblem && R.emblem[3]) {
        const [n, x, y, k] = R.emblem, [fill, line, lw, rule] = EMBLEM[n]();
        const g = S('g', { transform: `translate(${x} ${y}) scale(${k})` });
        if (line) g.appendChild(S('path', { d: line, fill: 'none', 'stroke-width': lw }));
        g.appendChild(S('path', { d: fill, stroke: 'none', 'fill-rule': rule || 'nonzero' }));
        kids.push(g);
      }
      return kids;
    };
    const knocks = (R.knock || []).map((d, i) => S('path', { d, fill: 'none', 'stroke-width': (R.knockW || [])[i] || 8 }));
    const emblem = S('g', { class: 'fd-pillar__emblem' }, [
      S('g', { mask: `url(#${id}i)`, fill: 'var(--fd-pillar-knock)', stroke: 'var(--fd-pillar-knock)' }, [...overlay(), ...knocks]),
      S('g', { mask: `url(#${id}o)`, fill: 'var(--fd-pillar-ink)', stroke: 'var(--fd-pillar-ink)' }, overlay()),
    ]);
    // 记号：印章、Y 形标、四芒星、柱外的墨点
    const marks = S('g', { class: 'fd-pillar__marks' });
    const put = (node, x, y, s, rot) => { node.setAttribute('x', x); node.setAttribute('y', y); node.setAttribute('width', s); node.setAttribute('height', s * 1.12); marks.appendChild(S('g', { transform: rot ? `rotate(${rot} ${x + s / 2} ${y + s / 2})` : null }, node)); };
    if (R.seal) { const n = FD.seal(); n.style.color = R.seal[3] ? 'var(--fd-pillar-knock)' : 'var(--fd-pillar-ink)'; put(n, R.seal[0], R.seal[1], R.seal[2]); }
    if (R.y) { const n = FD.mark('y'); n.style.color = 'var(--fd-pillar-ink)'; put(n, R.y[0], R.y[1], R.y[2], R.y[3]); }
    if (R.star) { const n = FD.mark('star'); n.style.color = 'var(--fd-pillar-ink)'; put(n, R.star[0] - R.star[2] / 2, R.star[1] - R.star[2] / 2, R.star[2]); }
    if (splat) marks.appendChild(S('path', { d: splat, fill: 'var(--fd-pillar-ink)', mask: `url(#${id}o)` }));
    const svg = S('svg', { class: 'fd-pillar__svg', viewBox: `0 0 ${W} ${H}`, 'aria-hidden': 'true' }, [defs, key, body, emblem, marks]);
    host.classList.add('fd-pillar');
    host.replaceChildren(svg);
    host.dataset.fdName = R.name || '';
    if (reveal) host.classList.add('is-hidden');
    return host;
  };

  /** 字形柱的「显影」：石影闪几下 → 一帧变实 → 徽记分步盖印 → 套版线和记号闪现。
   *  也能用在任何带 .is-hidden 的件上（它只管去掉类，样式在 fd.css）。 */
  FD.reveal = (host) => {
    host.classList.remove('is-hidden');
    if (reduced()) return Promise.resolve();
    host.classList.remove('is-revealing'); void host.offsetWidth; host.classList.add('is-revealing');
    return new Promise((r) => setTimeout(() => { host.classList.remove('is-revealing'); r(); }, 1100));
  };

  /* ───────────────────────── 黑洞光环（canvas） ─────────────────────────
   * 一屏只放一个。黑盘 + 一圈白热的环 + 紫蓝色的冕 + 一道横贯的细光。charge 0–1 是光的积蓄量。 */
  FD.halo = (host, { r, tilt = -8, charge = 0.35, streak = true, seed = 5 } = {}) => {
    const cv = host.tagName === 'CANVAS' ? host : host.appendChild(document.createElement('canvas'));
    cv.classList.add('fd-halo__canvas'); cv.setAttribute('aria-hidden', 'true');
    const ctx = cv.getContext('2d'), rand = rnd(seed);
    const spikes = Array.from({ length: 120 }, (_, i) => ({ a: (i / 120) * Math.PI * 2 + rand() * 0.08, l: 0.15 + rand() * rand() * 1.1, w: 0.6 + rand() * 2.2, s: 0.3 + rand() * 1.4, p: rand() * 6.28 }));
    const st = { charge, raf: 0, on: true };
    const draw = (t) => {
      const dpr = Math.min(devicePixelRatio || 1, 2), w = cv.clientWidth, h = cv.clientHeight;
      if (!w || !h) return;
      if (cv.width !== Math.round(w * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
      const cx = w / 2, cy = h / 2, R = r || Math.min(w, h) * 0.17, c = st.charge;
      ctx.globalCompositeOperation = 'lighter';
      let g = ctx.createRadialGradient(cx, cy, R * 0.9, cx, cy, R * (2.2 + c * 1.4));
      g.addColorStop(0, `rgba(74,95,249,${0.5 + c * 0.4})`); g.addColorStop(0.35, `rgba(104,78,214,${0.2 + c * 0.2})`); g.addColorStop(1, 'rgba(29,68,220,0)');
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, R * 4, 0, 7); ctx.fill();
      ctx.fillStyle = `rgba(120,110,240,${0.2 + c * 0.25})`;
      for (const s of spikes) {
        const l = R * s.l * (0.65 + 0.35 * Math.sin(t * 0.001 * s.s + s.p)) * (0.7 + c), a = s.a, wa = (s.w / R) * 0.9;
        ctx.beginPath(); ctx.moveTo(cx + Math.cos(a - wa) * R, cy + Math.sin(a - wa) * R); ctx.lineTo(cx + Math.cos(a) * (R + l), cy + Math.sin(a) * (R + l)); ctx.lineTo(cx + Math.cos(a + wa) * R, cy + Math.sin(a + wa) * R); ctx.fill();
      }
      ctx.shadowColor = '#3871E7'; ctx.shadowBlur = R * (0.45 + c * 0.5);
      ctx.strokeStyle = '#DCEBFF'; ctx.lineWidth = R * (0.07 + c * 0.05); ctx.beginPath(); ctx.arc(cx, cy, R * 1.0, 0, 7); ctx.stroke();
      ctx.shadowBlur = R * 0.2; ctx.strokeStyle = '#58B4FF'; ctx.lineWidth = R * 0.05; ctx.beginPath(); ctx.arc(cx, cy, R * 0.92, 0, 7); ctx.stroke();
      ctx.shadowBlur = 0;
      if (streak) {
        ctx.save(); ctx.translate(cx, cy); ctx.rotate(rad(tilt));
        const L = Math.max(w, h) * 0.75;
        for (const [th, al] of [[R * 0.22, 0.1 + c * 0.1], [R * 0.05, 0.55 + c * 0.3], [1.2, 0.95]]) {
          g = ctx.createLinearGradient(-L, 0, L, 0); g.addColorStop(0, 'rgba(160,190,255,0)'); g.addColorStop(0.5, `rgba(226,238,255,${al})`); g.addColorStop(1, 'rgba(160,190,255,0)');
          ctx.fillStyle = g; ctx.fillRect(-L, -th / 2, L * 2, th);
        }
        ctx.restore();
      }
      ctx.globalCompositeOperation = 'source-over';
      ctx.fillStyle = '#01020A'; ctx.beginPath(); ctx.arc(cx, cy, R * 0.9, 0, 7); ctx.fill();
    };
    const loop = (t) => { if (st.on) draw(t); st.raf = requestAnimationFrame(loop); };
    draw(0);
    if (!reduced()) {
      st.raf = requestAnimationFrame(loop);
      if ('IntersectionObserver' in window) new IntersectionObserver((es) => { st.on = es[0].isIntersecting; }).observe(cv);
    }
    new ResizeObserver(() => draw(performance.now())).observe(cv);
    return { set charge(v) { st.charge = Math.max(0, Math.min(1, v)); if (reduced()) draw(0); }, get charge() { return st.charge; }, redraw: () => draw(performance.now()), stop: () => cancelAnimationFrame(st.raf) };
  };

  /** 星场：稀疏的小星点，少数几颗慢慢闪。画在 host 里的一张 canvas 上。 */
  FD.stars = (host, { n = 260, seed = 3 } = {}) => {
    const cv = host.tagName === 'CANVAS' ? host : host.appendChild(document.createElement('canvas'));
    cv.classList.add('fd-stars__canvas'); cv.setAttribute('aria-hidden', 'true');
    const ctx = cv.getContext('2d'), rand = rnd(seed);
    const pts = Array.from({ length: n }, () => ({ x: rand(), y: rand(), r: 0.3 + rand() * rand() * 1.5, a: 0.25 + rand() * 0.7, tw: rand() < 0.07 ? 0.4 + rand() : 0, p: rand() * 6.28 }));
    const draw = (t) => {
      const dpr = Math.min(devicePixelRatio || 1, 2), w = cv.clientWidth, h = cv.clientHeight;
      if (!w || !h) return;
      if (cv.width !== Math.round(w * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
      for (const s of pts) { ctx.globalAlpha = s.tw ? s.a * (0.35 + 0.65 * (0.5 + 0.5 * Math.sin(t * 0.001 * s.tw + s.p))) : s.a; ctx.fillStyle = '#E8ECFF'; ctx.beginPath(); ctx.arc(s.x * w, s.y * h, s.r, 0, 7); ctx.fill(); }
      ctx.globalAlpha = 1;
    };
    draw(0);
    let timer = reduced() ? 0 : setInterval(() => draw(performance.now()), 120);
    new ResizeObserver(() => draw(performance.now())).observe(cv);
    return { stop: () => clearInterval(timer) };
  };

  /* ───────────────────────── 蓝图盘 ─────────────────────────
   * 同心环、分段的粗弧、刻度圈、放射扇、小圆、作图线、基石文字的注释块。
   * values 给了就用它们决定粗弧每段的长度（0–1），不给就按种子随机。 */
  FD.blueprint = (host, { seed = 4, values, labels = ['orbit', 'ratio 3:5', 'axis'], lines = true } = {}) => {
    const rand = rnd(seed), kids = [], arc = (r, a0, a1) => { const p = pol(0, 0, r, a0), q = pol(0, 0, r, a1); return `M${p[0]} ${p[1]}A${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${q[0]} ${q[1]}`; };
    const line = (d, w = 1, extra = {}) => kids.push(S('path', { d, 'stroke-width': w, ...extra }));
    [280, 236, 118, 84, 52].forEach((r) => line(ci(0, 0, r)));
    let t = '';
    for (let i = 0; i < 120; i++) { const a = i * 3, p = pol(0, 0, i % 5 ? 262 : 254, a), q = pol(0, 0, 270, a); t += `M${p[0]} ${p[1]}L${q[0]} ${q[1]}`; }
    line(t);
    const vals = values || [0.2 + rand() * 0.25, 0.1 + rand() * 0.2, 0.12 + rand() * 0.2];
    let a = -90 + rand() * 60;
    vals.forEach((v) => { const span = Math.max(4, v * 360); line(arc(200, a, a + span), 26); a += span + 10 + rand() * 26; });
    line(arc(158, 20 + rand() * 40, 150 + rand() * 60), 12); line(arc(158, 230, 250 + rand() * 50), 12);
    let fan = '';
    const f0 = 190 + rand() * 30;
    for (let i = 0; i <= 26; i++) { const p = pol(0, 0, 58, f0 + i * 5.4), q = pol(0, 0, 112, f0 + i * 5.4); fan += `M${p[0]} ${p[1]}L${q[0]} ${q[1]}`; }
    line(fan, 1.6);
    for (let i = 0; i < 5; i++) { const p = pol(0, 0, 118, rand() * 360); kids.push(S('path', { d: ci(p[0], p[1], 7 + rand() * 6), 'stroke-width': 3 })); }
    kids.push(S('path', { d: ci(0, 0, 14), 'stroke-width': 4 }), S('path', { d: ci(0, 0, 4), fill: 'currentColor', stroke: 'none' }));
    if (lines) {
      const A = pol(0, 0, 330, -100 + rand() * 20), B = pol(0, 0, 330, 20 + rand() * 20), C = pol(0, 0, 330, 140 + rand() * 20);
      line(`M${A[0]} ${A[1]}L${B[0]} ${B[1]}L${C[0]} ${C[1]}Z`, 1); line('M-340 0H340M0 -340V340', 1, { 'stroke-dasharray': '2 7' }); line(ci(60 + rand() * 40, -40, 300), 1);
    }
    labels.forEach((txt, i) => {
      const p = pol(0, 0, 300, [-48, 58, 196][i % 3] + rand() * 10), s = FD.script(txt, { weight: 1 });
      const w = parseFloat(s.style.width) * 15;
      s.setAttribute('x', p[0] - (p[0] < 0 ? w : 0)); s.setAttribute('y', p[1] - 8); s.setAttribute('width', w); s.setAttribute('height', 15); s.removeAttribute('style');
      kids.push(s); line(`M${p[0]} ${p[1] + 12}h${p[0] < 0 ? -w : w}`, 1);
    });
    const svg = S('svg', { class: 'fd-blueprint__svg', viewBox: '-350 -350 700 700', 'aria-hidden': 'true', fill: 'none', stroke: 'currentColor' }, kids);
    host.classList.add('fd-blueprint'); host.replaceChildren(svg);
    return host;
  };

  /* ───────────────────────── 色场切换 ─────────────────────────
   * 三个色场：dark（暗场）、blue（蓝版）、paper（纸场）。切换时新的一场从一个点往外铺开，前沿带一圈亮环。 */
  FD.field = (name, { origin, root = document.documentElement } = {}) => {
    if (!name) return root.getAttribute('data-fd-field') || 'dark';
    const apply = () => { root.setAttribute('data-fd-field', name); root.dispatchEvent(new CustomEvent('fd-field', { bubbles: true, detail: { field: name } })); };
    if (FD.field.busy) return Promise.resolve();
    if (reduced() || !document.startViewTransition || root !== document.documentElement) { apply(); return Promise.resolve(); }
    let x = innerWidth / 2, y = innerHeight / 2;
    if (origin instanceof Element) { const b = origin.getBoundingClientRect(); x = b.left + b.width / 2; y = b.top + b.height / 2; } else if (origin) [x, y] = origin;
    const far = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    FD.field.busy = true;
    const ring = document.body.appendChild(Object.assign(document.createElement('i'), { className: 'fd-shock' }));
    ring.style.cssText = `left:${x}px;top:${y}px;--fd-shock-r:${far}px`;
    const vt = document.startViewTransition(apply);
    vt.ready.then(() => document.documentElement.animate(
      { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${far}px at ${x}px ${y}px)`] },
      { duration: FD.motion.t5, easing: FD.motion.ease.move, pseudoElement: '::view-transition-new(root)' })).catch(() => {});
    return vt.finished.catch(() => {}).then(() => { ring.remove(); setTimeout(() => { FD.field.busy = false; }, 100); });
  };

  /* ───────────────────────── 件的行为 ───────────────────────── */
  /** 页签：里面的 [role=tab] 点哪个亮哪个，aria-controls 指到的面板跟着换（换的时候新面板走一次「盖印」）。 */
  FD.tabs = (el, onChange) => {
    const tabs = [...el.querySelectorAll('[role="tab"]')];
    const pick = (tab, quiet) => {
      tabs.forEach((t) => { const on = t === tab; t.setAttribute('aria-selected', on); t.tabIndex = on ? 0 : -1; const p = document.getElementById(t.getAttribute('aria-controls')); if (p) { p.hidden = !on; if (on && !quiet) FD.stamp(p); } });
      if (!quiet && onChange) onChange(tab, tabs.indexOf(tab));
    };
    el.addEventListener('click', (e) => { const t = e.target.closest('[role="tab"]'); if (t && el.contains(t)) pick(t); });
    el.addEventListener('keydown', (e) => { const i = tabs.indexOf(document.activeElement); if (i < 0 || !/^Arrow(Left|Right)$/.test(e.key)) return; const n = tabs[(i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length]; n.focus(); pick(n); });
    pick(tabs.find((t) => t.getAttribute('aria-selected') === 'true') || tabs[0], true);
    return { pick };
  };
  /** 列表里选一条：给这一条 aria-current，别的去掉。 */
  FD.pick = (list, onPick) => {
    list.addEventListener('click', (e) => { const row = e.target.closest('.fd-row'); if (!row || !list.contains(row)) return; list.querySelectorAll('.fd-row[aria-current]').forEach((r) => r.removeAttribute('aria-current')); row.setAttribute('aria-current', 'true'); if (onPick) onPick(row); });
  };
  /** 盖印：内容当帧换掉，然后分两三步跳到位（不渐变）。 */
  FD.stamp = (el) => { if (reduced()) return; el.classList.remove('is-stamping'); void el.offsetWidth; el.classList.add('is-stamping'); setTimeout(() => el.classList.remove('is-stamping'), 320); };
  /** 滑条：把当前值写进 --fd-v（0–1），轨道上实的那一段跟着走。 */
  FD.range = (input) => { const up = () => input.style.setProperty('--fd-v', (input.value - input.min) / ((input.max - input.min) || 1)); input.addEventListener('input', up); up(); return input; };
  /** 弹窗（<dialog class="fd-dialog">）：开 / 关。 */
  FD.open = (dlg) => { if (typeof dlg.showModal === 'function' && !dlg.open) dlg.showModal(); FD.stamp(dlg); };
  FD.close = (dlg) => { if (dlg.open) dlg.close(); };
  /** 字幕条：屏幕底部正中的一行斜体字，停 dur 毫秒后退掉。「刚才那一下的结果」也用它。 */
  FD.caption = (text, { dur = 2600, host = document.body } = {}) => {
    let el = host.querySelector(':scope > .fd-caption--live');
    if (!el) { el = host.appendChild(document.createElement('div')); el.className = 'fd-caption fd-caption--live'; el.setAttribute('role', 'status'); }
    el.textContent = text; el.classList.remove('is-out'); void el.offsetWidth; el.classList.add('is-in');
    clearTimeout(el._t); el._t = setTimeout(() => { el.classList.add('is-out'); el.classList.remove('is-in'); }, dur);
    return el;
  };
  /** 警报框：一组红色同心方框逐层内收。on=false 收掉。 */
  FD.alarm = (host, on = true) => {
    let el = host.querySelector(':scope > .fd-frames');
    if (!on) { if (el) el.remove(); return; }
    if (!el) { el = host.appendChild(document.createElement('div')); el.className = 'fd-frames'; el.setAttribute('aria-hidden', 'true'); el.innerHTML = '<i></i><i></i><i></i><i></i><i></i>'; }
    return el;
  };
  /** 滚到才出现：.fd-rise 进视口时加 is-in；里面的字形柱走显影。 */
  FD.watch = (root = document) => {
    const els = [...root.querySelectorAll('.fd-rise, .fd-pillar.is-hidden')];
    if (!('IntersectionObserver' in window)) { els.forEach((e) => e.classList.add('is-in')); return; }
    const io = new IntersectionObserver((es) => es.forEach((e) => { if (!e.isIntersecting) return; io.unobserve(e.target); e.target.classList.contains('fd-pillar') ? FD.reveal(e.target) : e.target.classList.add('is-in'); }), { threshold: 0.2 });
    els.forEach((e) => io.observe(e));
  };

  /** 把页面里写了 data-fd-* 的占位换成图形。后来才插进页面的内容，插完对那一块再调一次。 */
  FD.init = (root = document) => {
    root.querySelectorAll('[data-fd-script]').forEach((el) => { if (el.firstElementChild) return; const o = el.dataset; el.appendChild(FD.script(o.fdScript, { rule: 'fdRule' in o, vertical: 'fdVertical' in o, weight: +o.fdWeight || 0.9 })); el.classList.add('fd-script-host'); });
    root.querySelectorAll('[data-fd-mark]').forEach((el) => { if (!el.firstElementChild) el.appendChild(FD.mark(el.dataset.fdMark || 'y')); });
    root.querySelectorAll('[data-fd-emblem]').forEach((el) => { if (!el.firstElementChild) el.appendChild(FD.emblem(el.dataset.fdEmblem)); });
    root.querySelectorAll('[data-fd-pillar]').forEach((el) => { if (!el.firstElementChild) FD.pillar(el, el.dataset.fdPillar || 'nascence', { seed: +el.dataset.fdSeed || 7, wear: el.dataset.fdWear == null ? 1 : +el.dataset.fdWear, reveal: 'fdReveal' in el.dataset }); });
    root.querySelectorAll('[data-fd-blueprint]').forEach((el) => { if (!el.firstElementChild) FD.blueprint(el, { seed: +el.dataset.fdBlueprint || 4 }); });
    root.querySelectorAll('[data-fd-halo]').forEach((el) => { if (!el._fd) el._fd = FD.halo(el, { charge: +el.dataset.fdHalo || 0.35 }); });
    root.querySelectorAll('[data-fd-stars]').forEach((el) => { if (!el._fd) el._fd = FD.stars(el, { n: +el.dataset.fdStars || 260 }); });
    root.querySelectorAll('.fd-tabs').forEach((el) => { if (!el._fd) el._fd = FD.tabs(el); });
    root.querySelectorAll('input.fd-range').forEach((el) => { if (!el._fd) el._fd = FD.range(el); });
    FD.watch(root);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => FD.init()); else FD.init();
})();
