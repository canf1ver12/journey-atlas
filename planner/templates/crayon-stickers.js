// 蠟筆手帳風貼紙：沿用 crayon-pantry 的固定濾鏡、色盤和字型
// 濾鏡參數和 crayon-pantry/templates/defs.svg 完全相同，只把 id 加上 cp- 前綴，避免和頁面其他元素撞名
// 題材限定食物和日常小物，不畫人、動物、臉

const CP = {
  paper: "#F8F7F3", ink: "#1E1E1E",
  tomato: "#B23A2A", tomatoD: "#8E2A1E",
  pink: "#D4878F", pinkD: "#B56A73",
  cobalt: "#6B78B8", cobaltD: "#535F9A",
  butter: "#E3C46E", butterD: "#C7A64F",
  orange: "#D9954A", orangeD: "#B87835",
  olive: "#7B9450", oliveD: "#61773C",
};

const CP_DEFS = `<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
  <filter id="cp-crayon" x="-15%" y="-15%" width="130%" height="130%" color-interpolation-filters="sRGB">
    <feTurbulence type="fractalNoise" baseFrequency="0.04" numOctaves="2" seed="7" result="warp"/>
    <feDisplacementMap in="SourceGraphic" in2="warp" scale="6" xChannelSelector="R" yChannelSelector="G" result="shape"/>
    <feTurbulence type="fractalNoise" baseFrequency="0.7 0.25" numOctaves="3" seed="2" result="grain"/>
    <feGaussianBlur in="shape" stdDeviation="5" result="soft"/>
    <feColorMatrix in="soft" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0" result="softA"/>
    <feColorMatrix in="grain" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0.8 0 0 0 0" result="grainA"/>
    <feComposite in="softA" in2="grainA" operator="arithmetic" k2="1" k3="1" k4="-0.4" result="edgeMix"/>
    <feColorMatrix in="edgeMix" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 8 -4" result="edgeMask"/>
    <feColorMatrix in="grain" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  -12 0 0 0 10.2" result="fleckMask"/>
    <feComposite in="shape" in2="edgeMask" operator="in" result="b1"/>
    <feComposite in="b1" in2="fleckMask" operator="in" result="body"/>
    <feTurbulence type="fractalNoise" baseFrequency="0.012 0.06" numOctaves="3" seed="9" result="mott"/>
    <feColorMatrix in="mott" type="matrix" values="0 0 0 0 0.92  0 0 0 0 0.92  0 0 0 0 0.91  0.7 0 0 0 -0.38" result="light"/>
    <feComposite in="light" in2="body" operator="in" result="light2"/>
    <feMerge><feMergeNode in="body"/><feMergeNode in="light2"/></feMerge>
  </filter>
  <filter id="cp-grainText" x="-5%" y="-10%" width="110%" height="120%" color-interpolation-filters="sRGB">
    <feTurbulence type="fractalNoise" baseFrequency="0.6" numOctaves="2" seed="5" result="g"/>
    <feDisplacementMap in="SourceGraphic" in2="g" scale="2.5" xChannelSelector="R" yChannelSelector="G" result="r"/>
    <feTurbulence type="fractalNoise" baseFrequency="0.9 0.35" numOctaves="3" seed="13" result="t"/>
    <feColorMatrix in="t" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  -9 0 0 0 6.4" result="m"/>
    <feComposite in="r" in2="m" operator="in" result="body"/>
    <feTurbulence type="fractalNoise" baseFrequency="0.02 0.08" numOctaves="2" seed="9" result="mott"/>
    <feColorMatrix in="mott" type="matrix" values="0 0 0 0 0.96  0 0 0 0 0.94  0 0 0 0 0.90  0.8 0 0 0 -0.38" result="light"/>
    <feComposite in="light" in2="body" operator="in" result="light2"/>
    <feMerge><feMergeNode in="body"/><feMergeNode in="light2"/></feMerge>
  </filter>
  <filter id="cp-wobble" x="-10%" y="-10%" width="120%" height="120%">
    <feTurbulence type="fractalNoise" baseFrequency="0.05" numOctaves="2" seed="4" result="w"/>
    <feDisplacementMap in="SourceGraphic" in2="w" scale="5" xChannelSelector="R" yChannelSelector="G"/>
  </filter>
  <pattern id="cp-dotsBlue" width="9" height="9" patternUnits="userSpaceOnUse"><circle cx="4.5" cy="4.5" r="1.4" fill="#6B78B8"/></pattern>
</defs></svg>`;

// 蠟筆色塊裡的平行斜線：用 clipPath 限制在形狀裡面
function cpHatch(clipId, shape, color, w, h) {
  let lines = "";
  for (let x = -h; x < w + h; x += 16) lines += `<line x1="${x}" y1="${h}" x2="${x + h}" y2="0"/>`;
  return `<clipPath id="${clipId}">${shape}</clipPath>
    <g clip-path="url(#${clipId})" stroke="${color}" stroke-width="8" opacity=".3">${lines}</g>`;
}
function cpEsc(s) { const d = document.createElement("div"); d.textContent = s; return d.innerHTML; }

const CRAYON_STICKERS = [
  {
    id: "pretzel", name: "椒鹽卷餅", width: 150, viewBox: "0 0 300 270",
    svg: () => {
      const p = "M95 215 C55 205 30 150 62 104 C92 60 152 62 150 122 C149 166 176 186 205 215 M205 215 C245 205 270 150 238 104 C208 60 148 62 150 122 C151 166 124 186 95 215";
      let hatch = "";
      for (let x = -270; x < 300; x += 16) hatch += `<line x1="${x}" y1="270" x2="${x + 270}" y2="0"/>`;
      const salt = [[70, 120, 20], [95, 82, -30], [122, 78, 10], [212, 88, 40], [238, 132, -10], [182, 80, 15], [80, 170, 30], [226, 182, -20], [150, 150, 0]]
        .map(([x, y, r]) => `<rect x="${x - 4}" y="${y - 2.5}" width="8" height="5" rx="2" fill="${CP.paper}" transform="rotate(${r} ${x} ${y})"/>`).join("");
      return `<mask id="cp-pretzel-m"><path d="${p}" fill="none" stroke="#fff" stroke-width="32" stroke-linecap="round" stroke-linejoin="round"/></mask>
        <g filter="url(#cp-crayon)">
          <path d="${p}" fill="none" stroke="${CP.orange}" stroke-width="32" stroke-linecap="round" stroke-linejoin="round"/>
          <g mask="url(#cp-pretzel-m)" stroke="${CP.orangeD}" stroke-width="8" opacity=".3">${hatch}</g>
        </g>${salt}
        <g filter="url(#cp-crayon)"><path d="M168 228 L262 222 L266 258 L172 262 Z" fill="${CP.cobalt}"/></g>
        <text x="182" y="252" class="cp-label" font-size="24" fill="${CP.paper}" filter="url(#cp-grainText)" transform="rotate(-3 218 246)">Brezel</text>`;
    },
  },
  {
    id: "coffee", name: "外帶咖啡", width: 105, viewBox: "0 0 220 310",
    svg: () => {
      const body = `<path d="M50 110 L170 106 L154 272 C152 284 72 286 68 272 Z"/>`;
      return `<g filter="url(#cp-crayon)">
          <path d="M50 110 L170 106 L154 272 C152 284 72 286 68 272 Z" fill="${CP.cobalt}"/>
          ${cpHatch("cp-coffee-c", body, CP.cobaltD, 220, 310)}
        </g>
        <g filter="url(#cp-crayon)"><path d="M44 86 C46 72 176 70 180 84 L186 108 C186 116 40 118 38 108 Z" fill="${CP.butter}" transform="translate(6 -4)"/></g>
        <g filter="url(#cp-crayon)"><path d="M62 162 L160 158 L154 214 L68 216 Z" fill="${CP.butter}"/></g>
        <text x="76" y="196" class="cp-label" font-size="26" fill="${CP.cobaltD}" filter="url(#cp-grainText)">Kaffee</text>
        <g filter="url(#cp-wobble)" fill="none" stroke="${CP.cobalt}" stroke-width="3" stroke-linecap="round">
          <path d="M88 58 C78 46 98 38 88 24 M112 60 C102 46 122 36 112 18 M136 58 C126 46 146 38 136 24"/>
          <path d="M70 240 L150 236" stroke="${CP.paper}"/>
        </g>`;
    },
  },
  {
    id: "croissant", name: "可頌", width: 150, viewBox: "0 0 300 210",
    svg: () => {
      // 可頌是五段胖胖的捲層，中間最大、兩端變細往下彎
      const blob = (cx, cy, rx, ry, a, k) => {
        const c = Math.cos(a * Math.PI / 180), s = Math.sin(a * Math.PI / 180);
        const P = (x, y) => `${(cx + x * c - y * s).toFixed(1)} ${(cy + x * s + y * c).toFixed(1)}`;
        return `M${P(-rx, 0)} C${P(-rx, -ry * k)} ${P(-rx * .5, -ry)} ${P(0, -ry)} C${P(rx * .6, -ry)} ${P(rx, -ry * .7)} ${P(rx, 0)}
                C${P(rx, ry * .8)} ${P(rx * .4, ry)} ${P(0, ry * .95)} C${P(-rx * .6, ry)} ${P(-rx, ry * .6)} ${P(-rx, 0)} Z`;
      };
      const lobes = [blob(44, 150, 26, 20, 58, .7), blob(88, 112, 38, 34, 32, .8), blob(150, 92, 48, 46, 0, .9),
                     blob(212, 112, 38, 34, -32, .8), blob(256, 150, 26, 20, -58, .7)];
      const shape = lobes.map(d => `<path d="${d}"/>`).join("");
      return `<g filter="url(#cp-crayon)"><g fill="${CP.orange}">${shape}</g>${cpHatch("cp-croissant-c", shape, CP.orangeD, 300, 210)}</g>
        <g filter="url(#cp-wobble)" fill="none" stroke="${CP.paper}" stroke-width="4" stroke-linecap="round">
          <path d="M62 136 C70 126 74 118 76 106"/><path d="M114 96 C112 82 114 70 120 60"/>
          <path d="M186 96 C188 82 186 70 180 60"/><path d="M238 136 C230 126 226 118 224 106"/>
          <path d="M132 120 C146 126 160 124 170 118" stroke-width="3"/>
        </g>
        <g filter="url(#cp-crayon)"><path d="M108 168 L202 162 L206 196 L112 200 Z" fill="${CP.cobalt}" transform="translate(8 2)"/></g>
        <text x="128" y="190" class="cp-label" font-size="22" fill="${CP.paper}" filter="url(#cp-grainText)">bakery</text>
        <g stroke="${CP.cobalt}" stroke-width="3" stroke-linecap="round" filter="url(#cp-wobble)"><path d="M30 70 h14 M37 63 v14 M262 60 h12 M268 54 v12"/></g>`;
    },
  },
  {
    id: "suitcase", name: "行李箱", width: 150, viewBox: "0 0 300 270",
    svg: () => {
      const shape = "M40 82 C38 70 50 66 60 66 L245 62 C258 62 264 70 262 82 L258 222 C258 232 250 236 240 236 L62 238 C50 238 44 232 44 222 Z";
      return `<g filter="url(#cp-crayon)"><path d="M118 70 L120 40 C122 30 180 28 184 38 L186 68" fill="none" stroke="${CP.cobalt}" stroke-width="16" stroke-linecap="round" transform="translate(8 -4)"/></g>
        <g filter="url(#cp-crayon)"><path d="${shape}" fill="${CP.tomato}"/>${cpHatch("cp-suitcase-c", `<path d="${shape}"/>`, CP.tomatoD, 300, 270)}</g>
        <g filter="url(#cp-wobble)" fill="none" stroke="${CP.paper}" stroke-width="4" stroke-linecap="round"><path d="M96 74 L98 230 M206 72 L204 228"/></g>
        <g filter="url(#cp-crayon)"><path d="M126 112 C150 96 190 104 192 134 C194 162 158 176 134 164 C110 152 104 128 126 112 Z" fill="${CP.butter}"/></g>
        <text x="128" y="146" class="cp-label" font-size="24" fill="${CP.tomatoD}" filter="url(#cp-grainText)" transform="rotate(-8 150 140)">trip!</text>
        <g filter="url(#cp-crayon)" fill="${CP.cobalt}"><path d="M66 238 C66 228 86 228 86 240 C86 252 66 252 66 238 Z M216 236 C216 226 236 226 236 238 C236 250 216 250 216 236 Z"/></g>`;
    },
  },
  {
    id: "lemon", name: "市場檸檬", width: 120, viewBox: "0 0 240 220",
    svg: () => {
      const shape = "M30 116 C25 96 40 92 48 88 C70 50 160 40 195 85 C205 88 218 92 212 112 C215 128 205 138 195 140 C165 186 70 180 46 140 C36 138 28 132 30 116 Z";
      const pores = [[80, 100], [110, 82], [150, 92], [170, 120], [120, 140], [88, 132], [140, 118]]
        .map(([x, y]) => `<path d="M${x - 2} ${y} q2 -3 4 0 q-2 3 -4 0z" fill="${CP.paper}"/>`).join("");
      return `<g filter="url(#cp-crayon)"><path d="${shape}" fill="${CP.butter}"/>${cpHatch("cp-lemon-c", `<path d="${shape}"/>`, CP.butterD, 240, 220)}</g>${pores}
        <g filter="url(#cp-crayon)"><path d="M150 52 C160 18 202 12 218 22 C208 46 182 62 150 52 Z" fill="${CP.olive}" transform="translate(6 4)"/></g>
        <g filter="url(#cp-wobble)" fill="none" stroke="${CP.oliveD}" stroke-width="3" stroke-linecap="round"><path d="M158 56 C176 44 192 36 210 26"/></g>
        <text x="60" y="206" class="cp-label" font-size="26" fill="${CP.tomato}" filter="url(#cp-grainText)" transform="rotate(-4 110 200)">Zitrone</text>`;
    },
  },
  {
    id: "camera", name: "相機（線稿）", width: 125, viewBox: "0 0 260 200",
    svg: () => `<g filter="url(#cp-crayon)"><path d="M170 76 C170 62 196 62 196 78 C196 92 170 92 170 76 Z" fill="${CP.tomato}" transform="translate(8 6)"/></g>
      <g filter="url(#cp-wobble)" fill="none" stroke="${CP.cobalt}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
        <path d="M30 70 C30 60 38 56 48 56 L92 55 L104 36 L156 35 L168 54 L214 54 C226 54 232 60 232 70 L230 168 C230 176 224 180 214 180 L46 181 C36 181 30 176 30 168 Z"/>
        <path d="M131 82 C168 82 178 120 168 144 C156 172 104 172 92 144 C82 120 94 82 131 82 Z"/>
        <path d="M131 102 C150 102 156 122 150 134 C142 150 118 150 112 134 C106 122 112 102 131 102 Z"/>
        <path d="M44 74 L74 74 L74 90 L44 90 Z"/><path d="M30 104 L82 104 M182 104 L230 104"/>
      </g>`,
  },
  {
    id: "notes", name: "可寫字標籤", width: 140, viewBox: "0 0 240 160",
    svg: () => {
      const shape = "M20 26 L214 18 L220 136 L24 142 Z";
      return `<g filter="url(#cp-crayon)"><path d="${shape}" fill="${CP.butter}"/>${cpHatch("cp-notes-c", `<path d="${shape}"/>`, CP.butterD, 240, 160)}</g>
        <text x="40" y="62" class="cp-label" font-size="30" fill="${CP.cobalt}" filter="url(#cp-grainText)">notes</text>
        <g filter="url(#cp-wobble)" fill="none" stroke="${CP.cobalt}" stroke-width="2.5" stroke-linecap="round">
          <path d="M44 84 L60 84 L60 98 L44 98 Z M72 92 L190 90"/><path d="M44 112 L60 112 L60 126 L44 126 Z M72 120 L170 118"/>
        </g>`;
    },
  },
  {
    id: "star", name: "蠟筆星星", width: 62, viewBox: "0 0 120 120",
    svg: () => `<g filter="url(#cp-crayon)"><path d="M60 8 L74 44 L112 46 L82 70 L94 108 L60 86 L26 108 L38 70 L8 46 L46 44 Z" fill="${CP.tomato}"/></g>`,
  },
  {
    id: "star-line", name: "空心星星", width: 50, viewBox: "0 0 120 120",
    svg: () => `<g filter="url(#cp-wobble)"><path d="M60 10 L73 45 L110 47 L81 70 L92 107 L60 86 L28 107 L39 70 L10 47 L47 45 Z" fill="none" stroke="${CP.cobalt}" stroke-width="4" stroke-linejoin="round"/></g>`,
  },
  {
    id: "dots", name: "網點光暈", width: 110, viewBox: "0 0 200 200",
    svg: () => `<radialGradient id="cp-fade-g"><stop offset=".55" stop-color="#fff"/><stop offset="1" stop-color="#000"/></radialGradient>
      <mask id="cp-fade-m"><circle cx="100" cy="100" r="96" fill="url(#cp-fade-g)"/></mask>
      <circle cx="100" cy="100" r="96" fill="url(#cp-dotsBlue)" mask="url(#cp-fade-m)"/>`,
  },
  {
    id: "ticket", name: "票根", width: 210, viewBox: "0 0 340 170",
    svg: (j) => {
      const city = cpEsc((j.city_en || j.city || "").toUpperCase());
      const date = cpEsc(j.date.replaceAll("-", "."));
      return `<g transform="rotate(-2 170 85)">
        <rect x="12" y="14" width="316" height="142" fill="${CP.paper}" stroke="${CP.ink}" stroke-width="1.6"/>
        <rect x="20" y="22" width="300" height="126" fill="none" stroke="${CP.ink}" stroke-width="1"/>
        <text x="170" y="66" text-anchor="middle" class="cp-ticket" font-size="30" font-weight="700" fill="${CP.ink}">${city}</text>
        <path d="M40 82 L300 82 M40 122 L300 122" stroke="${CP.ink}" stroke-width="1"/>
        <text x="44" y="108" class="cp-type" font-size="16" fill="${CP.ink}" letter-spacing="2">ADMIT ONE</text>
        <text x="296" y="108" text-anchor="end" class="cp-ticket" font-style="italic" font-size="18" fill="${CP.ink}">No. ${j.date.slice(-2)}</text>
        <text x="170" y="142" text-anchor="middle" class="cp-type" font-size="15" fill="${CP.ink}" opacity=".85">${date}</text></g>`;
    },
  },
  {
    id: "title-hello", name: "標題 Guten Tag", width: 210, viewBox: "0 0 380 170",
    svg: (j) => `<text x="22" y="92" class="cp-title" font-size="74" fill="${CP.tomato}" filter="url(#cp-grainText)" transform="rotate(-4 190 80)">Guten Tag!</text>
      <text x="40" y="146" class="cp-type" font-size="20" fill="${CP.ink}" text-decoration="underline">${cpEsc(j.date.replaceAll("-", "."))}</text>`,
  },
  {
    id: "title-voyage", name: "標題 Bon Voyage", width: 210, viewBox: "0 0 380 190",
    svg: () => `<g filter="url(#cp-grainText)" transform="rotate(-3 190 90)">
        <text x="20" y="82" class="cp-title" font-size="72" fill="${CP.cobalt}">Bon</text>
        <text x="96" y="158" class="cp-title" font-size="72" fill="${CP.cobalt}">Voyage</text></g>
      <text x="24" y="176" class="cp-script" font-size="15" fill="${CP.olive}">little trips, big days</text>`,
  },
];

function crayonStickerSVG(id, journal) {
  const s = CRAYON_STICKERS.find(x => x.id === id);
  if (!s) return "";
  return `<svg viewBox="${s.viewBox}" width="${s.width}" xmlns="http://www.w3.org/2000/svg" style="overflow:visible">${s.svg(journal)}</svg>`;
}

// ---------- 地圖用的蠟筆燕尾旗（design/crayon-flags.html 第 2 款） ----------
// 先用 2 倍座標畫再縮小顯示，蠟筆紋理才不會在小旗子上糊掉
const CP_PAIRS = [[CP.cobalt, CP.cobaltD], [CP.tomato, CP.tomatoD], [CP.olive, CP.oliveD],
                  [CP.orange, CP.orangeD], [CP.pink, CP.pinkD], [CP.butter, CP.butterD]];

// 手帳主題色可以自訂，換成蠟筆色盤裡最接近的顏色，整張地圖色調才一致
function cpNearest(hex) {
  const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const a = rgb(hex || CP.cobalt);
  let best = CP_PAIRS[0], bd = Infinity;
  CP_PAIRS.forEach(p => {
    const b = rgb(p[0]);
    const d = (a[0] - b[0]) ** 2 * 2 + (a[1] - b[1]) ** 2 * 4 + (a[2] - b[2]) ** 2 * 3;
    if (d < bd) { bd = d; best = p; }
  });
  return best;
}

let cpFlagUid = 0;
const cpCtx = document.createElement("canvas").getContext("2d");
function cpTextW(t, font) { cpCtx.font = font; return Math.ceil(cpCtx.measureText(t).width); }

/* o: label（旗面文字）、times（去過幾次，大於 1 才顯示 ×N）、color（主題色）、big（城市旗）、scale（放大倍率）
   回傳 { svg, width, height, poleX }，poleX 是牙籤在畫面上的 x，用來對準地圖位置 */
function crayonFlagSVG(o) {
  const id = "cpf" + (cpFlagUid++);
  const K = 2, big = !!o.big, sc = o.scale || 1;
  const [c, cd] = cpNearest(o.color);
  const fs = (big ? 17 : 13) * K, tfs = (big ? 12 : 10) * K;
  const label = cpEsc(o.label || ""), times = o.times > 1 ? `×${o.times}` : "";
  const tw = (label ? cpTextW(o.label, `${fs}px 'Gochi Hand', cursive`) : 0)
           + (times ? cpTextW(times, `${tfs}px 'Special Elite', monospace`) + (label ? 6 * K : 0) : 0);
  const h = (big ? 24 : 18) * K, top = 4 * K, x0 = 7 * K;
  const w = Math.max(tw, (big ? 26 : 8) * K) + (big ? 20 : 12) * K;
  const xr = x0 + w, pole = (big ? 62 : 38) * K, H = pole + 3 * K, W = xr + 14 * K;
  const end = `L${xr + 9 * K} ${top} L${xr + K} ${top + h / 2} L${xr + 9 * K} ${top + h}`;
  const d = `M${x0 - 2 * K} ${top + K} Q${x0 + w / 2} ${top - 1.5 * K} ${xr} ${top} ${end} Q${x0 + w / 2} ${top + h + 1.5 * K} ${x0 - 2 * K} ${top + h - K} Z`;
  let lines = "";
  for (let x = -H; x < W + H; x += 14) lines += `<line x1="${x}" y1="${H}" x2="${x + H}" y2="0"/>`;
  const tx = x0 + (big ? 10 : 6) * K, ty = top + h / 2 + fs * .34 + 1.5 * K;
  const text = `<text x="${tx}" y="${ty}" font-family="'Gochi Hand', cursive" font-size="${fs}" fill="${CP.paper}" ${big ? 'filter="url(#cp-grainText)"' : ""}>${label}${times
      ? `<tspan font-family="'Special Elite', monospace" font-size="${tfs}" ${label ? `dx="${6 * K}"` : ""}>${times}</tspan>` : ""}</text>`;
  const svg = `<svg width="${W / K * sc}" height="${H / K * sc}" viewBox="0 0 ${W} ${H}" style="display:block;overflow:visible">
    <g filter="url(#cp-wobble)" stroke-linecap="round" fill="none">
      <path d="M${5 * K} ${2 * K} L${5.6 * K} ${H - K}" stroke="${CP.orangeD}" stroke-width="${3 * K}"/>
      <path d="M${K} ${H} Q${5 * K} ${H - 3 * K} ${10 * K} ${H}" stroke="${cd}" stroke-width="${2 * K}" opacity=".6"/>
    </g>
    <path d="${d}" fill="none" stroke="${CP.cobalt}" stroke-width="${1.6 * K}" stroke-dasharray="${4 * K} ${4 * K}" opacity=".55" filter="url(#cp-wobble)" transform="translate(${-3 * K} ${-3 * K})"/>
    <g filter="url(#cp-crayon)"><path d="${d}" fill="${c}"/>
      <clipPath id="${id}"><path d="${d}"/></clipPath><g clip-path="url(#${id})" stroke="${cd}" stroke-width="6" opacity=".3">${lines}</g></g>
    ${text}
  </svg>`;
  return { svg, width: W / K * sc, height: H / K * sc, poleX: 5.3 * sc };
}
