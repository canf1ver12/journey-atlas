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

const CP_DEFS = `<svg width="0" height="0" style="position:absolute;width:0;height:0;overflow:hidden;pointer-events:none" aria-hidden="true" focusable="false"><defs>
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

// 填色蠟筆塊加斜線，大部分貼紙都由這兩種筆觸組成
function cpFill(id, d, c, cd, w, h, attr = "") {
  return `<g filter="url(#cp-crayon)"${attr}><path d="${d}" fill="${c}"/>${cpHatch(id, `<path d="${d}"/>`, cd, w, h)}</g>`;
}
function cpLine(color, inner, sw = 3, attr = "", filter = "cp-wobble") {
  return `<g filter="url(#${filter})" fill="none" stroke="${color}" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round"${attr}>${inner}</g>`;
}
function cpCircle(cx, cy, r) {
  const k = r * .552;
  return `M${cx} ${cy - r} C${cx + k} ${cy - r} ${cx + r} ${cy - k} ${cx + r} ${cy} C${cx + r} ${cy + k} ${cx + k} ${cy + r} ${cx} ${cy + r} C${cx - k} ${cy + r} ${cx - r} ${cy + k} ${cx - r} ${cy} C${cx - r} ${cy - k} ${cx - k} ${cy - r} ${cx} ${cy - r} Z`;
}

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
  // ---------- 通用的旅行、手帳和日常小物（不限國家） ----------
  {
    id: "plane", name: "飛機", width: 125, viewBox: "0 0 240 190",
    svg: () => `<g transform="rotate(-14 120 92)">
        ${cpFill("cp-plane-w", "M118 84 L90 26 L112 24 L158 82 Z M118 100 L90 158 L112 160 L158 102 Z", CP.butter, CP.butterD, 240, 190)}
        ${cpFill("cp-plane-t", "M46 84 L32 52 L46 50 L70 82 Z", CP.tomato, CP.tomatoD, 240, 190)}
        ${cpFill("cp-plane-b", "M30 92 C30 80 60 78 120 78 L196 80 C214 82 222 88 222 92 C222 98 214 104 196 104 L60 106 C40 106 30 102 30 92 Z", CP.cobalt, CP.cobaltD, 240, 190)}
        <g fill="${CP.paper}">${[150, 168, 186].map(x => `<rect x="${x}" y="86" width="9" height="8" rx="3"/>`).join("")}</g></g>
      ${cpLine(CP.tomato, `<path d="M14 170 C50 186 80 150 120 172 C150 188 176 168 196 178" stroke-dasharray="9 9"/>`)}`,
  },
  {
    id: "map", name: "摺頁地圖", width: 125, viewBox: "0 0 240 200",
    svg: () => `${cpFill("cp-map-a", "M20 40 L86 24 L86 170 L20 186 Z M154 40 L220 24 L220 170 L154 186 Z", CP.butter, CP.butterD, 240, 200)}
      ${cpFill("cp-map-b", "M86 24 L154 40 L154 186 L86 170 Z", CP.olive, CP.oliveD, 240, 200)}
      ${cpLine(CP.tomato, `<path d="M40 160 C70 120 100 140 120 100 C140 70 170 92 190 66" stroke-dasharray="8 8"/>`, 4)}
      ${cpLine(CP.tomato, `<path d="M186 46 l18 18 M204 46 l-18 18"/>`, 6)}`,
  },
  {
    id: "compass", name: "指南針", width: 100, viewBox: "0 0 200 200",
    svg: () => `${cpFill("cp-compass-r", cpCircle(100, 100, 82), CP.cobalt, CP.cobaltD, 200, 200)}
      <g filter="url(#cp-crayon)"><path d="${cpCircle(100, 102, 60)}" fill="${CP.paper}"/></g>
      ${cpLine(CP.ink, `<path d="M100 48 v8 M100 148 v8 M48 102 h8 M144 102 h8"/>`)}
      ${cpFill("cp-compass-n", "M100 50 L116 102 L84 102 Z", CP.tomato, CP.tomatoD, 200, 200)}
      ${cpFill("cp-compass-s", "M84 102 L116 102 L100 154 Z", CP.ink, CP.cobalt, 200, 200)}
      <text x="91" y="37" class="cp-label" font-size="22" fill="${CP.paper}" filter="url(#cp-grainText)">N</text>`,
  },
  {
    id: "postcard", name: "明信片", width: 150, viewBox: "0 0 260 180",
    svg: () => `<path d="M14 20 L246 14 L250 164 L18 168 Z" fill="${CP.paper}"/>
      ${cpLine(CP.ink, `<path d="M14 20 L246 14 L250 164 L18 168 Z" stroke-width="2"/><path d="M140 40 L142 150" stroke-width="1.6"/><path d="M154 112 L232 110 M154 132 L232 130 M154 152 L220 150" stroke-width="1.6"/>`)}
      ${cpFill("cp-postcard-s", "M194 28 L234 26 L236 76 L196 78 Z", CP.tomato, CP.tomatoD, 260, 180)}
      ${cpLine(CP.cobalt, `<path d="${cpCircle(186, 76, 20)}"/><path d="M150 70 C160 62 170 78 180 70 M150 84 C160 76 170 92 180 84"/>`, 2.5)}
      <text x="30" y="72" class="cp-script" font-size="19" fill="${CP.cobalt}" filter="url(#cp-grainText)">greetings</text>
      <text x="44" y="108" class="cp-script" font-size="19" fill="${CP.cobalt}" filter="url(#cp-grainText)">from here</text>`,
  },
  {
    id: "passport", name: "護照", width: 82, viewBox: "0 0 180 230",
    svg: () => `${cpFill("cp-passport-c", "M24 20 L156 16 C162 16 166 20 166 26 L164 208 C164 214 160 216 154 216 L26 218 C20 218 16 214 16 208 L18 26 C18 22 20 20 24 20 Z", CP.cobalt, CP.cobaltD, 180, 230)}
      <text x="91" y="60" text-anchor="middle" class="cp-type" font-size="17" fill="${CP.butter}" letter-spacing="2">PASSPORT</text>
      ${cpLine(CP.butter, `<path d="${cpCircle(91, 122, 36)}"/><path d="M91 86 C70 104 70 140 91 158 C112 140 112 104 91 86 M55 122 H127 M60 104 H122 M60 140 H122"/><path d="M66 188 H116" stroke-width="4"/>`)}`,
  },
  {
    id: "pin", name: "地點標記", width: 58, viewBox: "0 0 140 200",
    svg: () => `${cpFill("cp-pin-c", "M70 186 C56 160 20 120 20 76 C20 44 42 22 70 22 C98 22 120 44 120 76 C120 120 84 160 70 186 Z", CP.tomato, CP.tomatoD, 140, 200)}
      <g filter="url(#cp-crayon)"><path d="${cpCircle(70, 74, 20)}" fill="${CP.paper}"/></g>`,
  },
  {
    id: "polaroid", name: "拍立得", width: 110, viewBox: "0 0 200 232",
    svg: () => `<path d="M14 14 L186 10 L190 216 L16 220 Z" fill="#FFFEFA"/>
      ${cpLine(CP.ink, `<path d="M14 14 L186 10 L190 216 L16 220 Z"/>`, 1.6, ' opacity=".55"')}
      ${cpFill("cp-polaroid-s", "M28 28 L174 26 L176 166 L30 168 Z", CP.cobalt, CP.cobaltD, 200, 232)}
      <g filter="url(#cp-crayon)"><path d="${cpCircle(138, 66, 18)}" fill="${CP.butter}"/></g>
      ${cpFill("cp-polaroid-h", "M30 168 L30 132 C60 100 90 110 112 132 C132 112 160 104 176 124 L176 166 Z", CP.olive, CP.oliveD, 200, 232)}
      <text x="40" y="202" class="cp-script" font-size="16" fill="${CP.ink}" filter="url(#cp-grainText)">best day</text>`,
  },
  {
    id: "pushpin", name: "大頭針", width: 44, viewBox: "0 0 120 160",
    svg: () => `${cpLine(CP.ink, `<path d="M60 84 L62 150"/>`, 4)}
      ${cpFill("cp-pushpin-c", "M32 40 C30 18 90 18 88 40 L78 58 L96 72 C98 88 22 88 24 72 L42 58 Z", CP.tomato, CP.tomatoD, 120, 160)}
      ${cpLine(CP.paper, `<path d="M46 36 C50 30 56 28 62 28"/>`, 4)}`,
  },
  {
    id: "washi", name: "紙膠帶（粉）", width: 150, viewBox: "0 0 240 70",
    svg: () => cpFill("cp-washi-c", "M10 14 L16 22 L8 30 L16 38 L8 46 L14 56 L228 54 L234 46 L226 38 L234 30 L226 22 L232 14 Z", CP.pink, CP.paper, 240, 70, ' opacity=".88"'),
  },
  {
    id: "washi-blue", name: "紙膠帶（藍點）", width: 150, viewBox: "0 0 240 70",
    svg: () => `${cpFill("cp-washib-c", "M10 14 L16 22 L8 30 L16 38 L8 46 L14 56 L228 54 L234 46 L226 38 L234 30 L226 22 L232 14 Z", CP.cobalt, CP.cobaltD, 240, 70, ' opacity=".85"')}
      <g fill="${CP.butter}">${[36, 72, 108, 144, 180, 210].map((x, i) => `<circle cx="${x}" cy="${i % 2 ? 26 : 42}" r="5"/>`).join("")}</g>`,
  },
  {
    id: "clip", name: "迴紋針", width: 32, viewBox: "0 0 80 190",
    svg: () => cpLine(CP.cobalt, `<path d="M40 46 L40 140 C40 154 22 154 22 140 L22 30 C22 6 62 6 62 30 L62 150 C62 176 10 176 10 150 L10 60"/>`, 6),
  },
  {
    id: "heart", name: "愛心", width: 58, viewBox: "0 0 140 130",
    svg: () => cpFill("cp-heart-c", "M70 118 C40 96 10 72 12 44 C14 20 44 10 62 28 L70 38 L78 28 C96 10 126 20 128 44 C130 72 100 96 70 118 Z", CP.pink, CP.pinkD, 140, 130),
  },
  {
    id: "sparkle", name: "閃光", width: 40, viewBox: "0 0 100 100",
    svg: () => cpFill("cp-sparkle-c", "M50 6 C54 38 62 46 94 50 C62 54 54 62 50 94 C46 62 38 54 6 50 C38 46 46 38 50 6 Z", CP.butter, CP.butterD, 100, 100),
  },
  {
    id: "arrow", name: "手繪箭頭", width: 90, viewBox: "0 0 200 100",
    svg: () => cpLine(CP.tomato, `<path d="M12 74 C50 22 120 20 170 52 M146 32 L172 54 L144 68"/>`, 5),
  },
  {
    id: "cup", name: "咖啡杯", width: 88, viewBox: "0 0 200 180",
    svg: () => `${cpLine(CP.cobalt, `<path d="M148 86 C178 84 178 124 144 120"/>`, 10, "", "cp-crayon")}
      ${cpFill("cp-cup-c", "M40 70 L152 70 C152 120 132 150 96 150 C60 150 40 120 40 70 Z", CP.cobalt, CP.cobaltD, 200, 180)}
      ${cpFill("cp-cup-s", "M18 156 C18 146 174 146 174 156 C174 168 18 168 18 156 Z", CP.butter, CP.butterD, 200, 180)}
      ${cpLine(CP.orange, `<path d="M78 56 C68 44 88 36 78 22 M100 58 C90 44 110 34 100 16 M122 56 C112 44 132 36 122 22"/>`)}`,
  },
  {
    id: "bottle", name: "水壺", width: 46, viewBox: "0 0 120 240",
    svg: () => `${cpFill("cp-bottle-k", "M44 14 L76 14 L78 40 L42 40 Z", CP.ink, CP.cobalt, 120, 240)}
      ${cpFill("cp-bottle-c", "M38 44 L82 44 C96 56 98 70 98 86 L96 214 C96 224 90 228 80 228 L40 228 C30 228 24 224 24 214 L22 86 C22 70 24 56 38 44 Z", CP.cobalt, CP.cobaltD, 120, 240)}
      ${cpLine(CP.paper, `<path d="M30 104 C44 96 56 112 70 104 C80 98 88 104 92 102"/><path d="M36 130 L36 196" stroke-width="5"/>`, 4)}`,
  },
  {
    id: "backpack", name: "背包", width: 92, viewBox: "0 0 200 230",
    svg: () => `${cpLine(CP.oliveD, `<path d="M78 46 C78 18 122 18 122 46"/>`, 10, "", "cp-crayon")}
      ${cpFill("cp-backpack-c", "M40 70 C40 40 160 40 160 70 L164 196 C164 210 154 214 140 214 L60 214 C46 214 36 210 36 196 Z", CP.olive, CP.oliveD, 200, 230)}
      ${cpFill("cp-backpack-p", "M58 130 L142 128 L144 196 L58 198 Z", CP.butter, CP.butterD, 200, 230)}
      ${cpLine(CP.oliveD, `<path d="M58 150 L144 148"/><path d="M100 150 L100 168" stroke-width="6"/>`)}
      ${cpLine(CP.paper, `<path d="M56 84 C80 76 120 76 144 84"/>`)}`,
  },
  {
    id: "umbrella", name: "雨傘", width: 96, viewBox: "0 0 220 230",
    svg: () => `${cpLine(CP.orangeD, `<path d="M110 108 L110 194 C110 214 82 214 82 194"/>`, 7)}
      ${cpFill("cp-umbrella-c", "M14 112 C20 50 70 20 110 20 C150 20 200 50 206 112 C192 100 176 100 162 112 C148 100 128 100 110 112 C92 100 72 100 58 112 C44 100 28 100 14 112 Z", CP.tomato, CP.tomatoD, 220, 230)}
      ${cpLine(CP.paper, `<path d="M110 24 C80 50 64 80 58 110 M110 24 L110 110 M110 24 C140 50 156 80 162 110"/>`)}`,
  },
  {
    id: "sunglasses", name: "太陽眼鏡", width: 112, viewBox: "0 0 240 120",
    svg: () => `${cpLine(CP.ink, `<path d="M104 48 C114 36 126 36 136 48 M22 44 L6 34 M218 44 L234 34"/>`, 5)}
      ${cpFill("cp-sun-l", "M20 40 L106 38 C108 70 96 94 64 94 C30 94 18 70 20 40 Z M134 38 L220 40 C222 70 210 94 176 94 C144 94 132 70 134 38 Z", CP.ink, CP.cobalt, 240, 120)}
      ${cpLine(CP.paper, `<path d="M38 54 L54 48 M152 54 L168 48"/>`, 4)}`,
  },
  {
    id: "hat", name: "草帽", width: 112, viewBox: "0 0 240 150",
    svg: () => `${cpFill("cp-hat-b", "M10 104 C10 82 230 82 230 104 C230 126 10 126 10 104 Z", CP.butter, CP.butterD, 240, 150)}
      ${cpFill("cp-hat-c", "M62 98 C60 50 82 30 120 30 C158 30 180 50 178 98 Z", CP.butter, CP.butterD, 240, 150)}
      ${cpFill("cp-hat-r", "M62 78 L178 78 L178 98 L62 98 Z", CP.tomato, CP.tomatoD, 240, 150)}`,
  },
  {
    id: "sneaker", name: "球鞋", width: 112, viewBox: "0 0 240 150",
    svg: () => `${cpFill("cp-sneaker-u", "M20 112 L24 52 C24 40 40 36 56 42 C76 50 92 60 110 66 L170 80 C200 86 222 96 224 114 Z", CP.tomato, CP.tomatoD, 240, 150)}
      ${cpFill("cp-sneaker-s", "M14 112 L230 112 C232 128 222 136 210 136 L26 136 C16 136 12 126 14 112 Z", CP.butter, CP.butterD, 240, 150)}
      ${cpLine(CP.paper, `<path d="M60 52 L72 70 M76 58 L88 76 M92 64 L102 82"/><path d="M120 86 C140 98 164 102 196 100"/>`, 4)}`,
  },
  {
    id: "key", name: "鑰匙", width: 92, viewBox: "0 0 220 110",
    svg: () => `${cpFill("cp-key-c", cpCircle(50, 55, 36) + " M84 46 L204 44 L206 64 L190 64 L190 82 L174 82 L174 64 L160 64 L160 76 L146 76 L146 64 L84 64 Z", CP.butter, CP.butterD, 220, 110)}
      <g filter="url(#cp-crayon)"><path d="${cpCircle(46, 55, 13)}" fill="${CP.paper}"/></g>`,
  },
  {
    id: "headphones", name: "耳機", width: 88, viewBox: "0 0 200 190",
    svg: () => `${cpLine(CP.cobalt, `<path d="M40 118 L40 92 C40 20 160 20 160 92 L160 118"/>`, 14, "", "cp-crayon")}
      ${cpFill("cp-head-c", "M22 104 C22 92 52 92 54 104 L56 156 C56 168 24 168 22 156 Z M146 104 C148 92 178 92 178 104 L176 156 C176 168 144 168 144 156 Z", CP.tomato, CP.tomatoD, 200, 190)}
      ${cpLine(CP.ink, `<path d="M92 128 L92 160 M92 128 L112 124 L112 154"/>`, 3)}
      <g fill="${CP.ink}"><ellipse cx="88" cy="161" rx="6" ry="5"/><ellipse cx="108" cy="155" rx="6" ry="5"/></g>`,
  },
  {
    id: "film", name: "底片", width: 100, viewBox: "0 0 200 180",
    svg: () => `${cpFill("cp-film-s", "M108 70 L190 64 L192 124 L110 128 Z", CP.ink, CP.cobalt, 200, 180)}
      <g fill="${CP.paper}">${[118, 136, 154, 172].map(x => `<rect x="${x}" y="72" width="8" height="7" rx="1"/><rect x="${x + 1}" y="112" width="8" height="7" rx="1"/>`).join("")}</g>
      ${cpFill("cp-film-k", "M58 12 L82 12 L82 30 L58 30 Z M26 30 L114 28 L114 44 L26 46 Z M28 156 L116 154 L116 170 L28 172 Z", CP.ink, CP.cobalt, 200, 180)}
      ${cpFill("cp-film-c", "M30 44 L112 42 L114 156 L32 158 Z", CP.orange, CP.orangeD, 200, 180)}
      <text x="46" y="112" class="cp-type" font-size="26" fill="${CP.paper}">400</text>`,
  },
  {
    id: "envelope", name: "信封", width: 100, viewBox: "0 0 220 160",
    svg: () => `${cpFill("cp-env-c", "M16 24 L204 18 L208 140 L20 146 Z", CP.orange, CP.orangeD, 220, 160)}
      ${cpLine(CP.paper, `<path d="M18 28 L110 92 L202 22 M22 142 L88 80 M206 136 L134 80"/>`, 4)}
      ${cpFill("cp-env-h", "M110 108 C98 98 88 90 90 80 C92 72 104 70 110 78 C116 70 128 72 130 80 C132 90 122 98 110 108 Z", CP.tomato, CP.tomatoD, 220, 160)}`,
  },
  {
    id: "sun", name: "太陽", width: 84, viewBox: "0 0 200 200",
    svg: () => `${cpLine(CP.orange, Array.from({ length: 10 }, (_, i) => {
        const a = i * Math.PI / 5, c = Math.cos(a), s = Math.sin(a);
        return `<path d="M${(100 + c * 60).toFixed(1)} ${(100 + s * 60).toFixed(1)} L${(100 + c * 86).toFixed(1)} ${(100 + s * 86).toFixed(1)}"/>`;
      }).join(""), 6)}
      ${cpFill("cp-sunny-c", cpCircle(100, 100, 46), CP.butter, CP.butterD, 200, 200)}`,
  },
  {
    id: "cloud", name: "雲", width: 96, viewBox: "0 0 220 140",
    svg: () => `${cpFill("cp-cloud-c", "M40 120 C14 120 12 84 38 80 C36 52 72 42 88 60 C98 32 148 30 156 64 C186 58 206 92 184 118 C182 120 178 120 176 120 Z", CP.cobalt, CP.cobaltD, 220, 140)}
      ${cpLine(CP.paper, `<path d="M56 98 C66 90 80 90 88 96"/>`)}`,
  },
];

// 這幾張是第一版為慕尼黑做的，舊手帳還找得到，但不再放進貼紙欄
const CP_HIDDEN = ["pretzel", "coffee", "lemon", "title-hello"];
const CP_GROUPS = [
  ["旅行", ["suitcase", "plane", "passport", "map", "compass", "pin", "ticket", "postcard", "camera"]],
  ["手帳", ["polaroid", "washi", "washi-blue", "pushpin", "clip", "notes", "title-voyage", "star", "star-line", "heart", "sparkle", "arrow", "dots"]],
  ["日常", ["croissant", "cup", "bottle", "backpack", "umbrella", "sunglasses", "hat", "sneaker", "key", "headphones", "film", "envelope", "sun", "cloud"]],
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

// ---------- 手帳本的尺寸和封面 ----------
// 內容座標固定是 1200x740（左右各一頁），紙張再往外延伸到整個畫面
const CP_BOOK = { w: 1200, h: 740 };
const CP_SINGLE = 700;   // 比這個窄的畫面（手機）一次只看一頁
function cpBookFit(vw, vh, bare) {
  if (!bare && vw < CP_SINGLE) {
    const t = 104, b = 60, scale = vw / (CP_BOOK.w / 2), h = CP_BOOK.h * scale, slack = vh - t - b - h;
    const top = t + Math.max(0, slack * .3);
    return { single: true, scale, scroll: slack < 0, left: 0, top, w: CP_BOOK.w * scale, h, below: Math.max(b, vh - top - h) };
  }
  // 上面留給按鈕列，下面留給翻頁
  const t = bare ? 0 : 64, b = bare ? 0 : 56, ah = vh - t - b;
  const fit = Math.min(vw / (CP_BOOK.w + 24), ah / CP_BOOK.h, 1.6);
  const scale = bare ? fit : Math.max(.62, fit);
  const w = CP_BOOK.w * scale, h = CP_BOOK.h * scale;
  const left = Math.max(0, (vw - w) / 2), top = t + Math.max(0, (ah - h) / 2);
  return { scale, scroll: scale > fit, left, top, w, h, below: Math.max(b, vh - top - h) };
}

/* 闔起來的封面，鋪滿整個畫面，樣式和首頁手帳清單的蠟筆手帳本一樣 */
function cpCoverHTML(o) {
  return `<div style="position:absolute;inset:0;isolation:isolate;display:grid;place-items:center;background:${CP.paper}">
    <i style="position:absolute;inset:-12px;z-index:-1;background:${cpEsc(o.color)};filter:url(#cp-crayon)"></i>
    <i style="position:absolute;left:0;top:0;bottom:0;width:5vw;background:rgba(30,30,30,.18);border-right:4px dashed rgba(248,247,243,.7)"></i>
    <i style="position:absolute;right:4vw;top:0;bottom:0;width:18px;background:rgba(30,30,30,.6)"></i>
    <div style="position:relative;isolation:isolate;max-width:70vw;padding:34px min(48px,6vw) 36px;color:${CP.ink};transform:rotate(-1.2deg);text-align:center">
      <i style="position:absolute;inset:0;z-index:-1;background:#FCF5E4;border-radius:6px;filter:url(#cp-crayon)"></i>
      <b style="display:block;font:400 clamp(28px,7vw,46px)/1.25 'Gochi Hand','Kaiti TC','BiauKai',cursive">${cpEsc(o.title || "")}</b>
      <span style="display:block;margin-top:12px;font:400 21px/1.4 'Special Elite',monospace;color:#6b665c">${cpEsc([o.city, o.date].filter(Boolean).join("・"))}</span>
    </div>
  </div>`;
}
