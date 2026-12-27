/* Reads a printed card number such as 215/203 on the phone itself. A small network, trained only for this job, runs here so the camera stays smooth. */
const CH = '0123456789/TGSVWHPM-';
let net = null;
const ready = (async () => {
  const [meta, buf] = await Promise.all([fetch('reader.json').then(r => r.json()), fetch('reader.bin').then(r => r.arrayBuffer())]);
  const q = new Int16Array(buf);
  net = meta.map(l => { const w = new Float32Array(l.n); for (let i = 0; i < l.n; i++) w[i] = q[l.at + i] * l.s; return {...l, w, b: Float32Array.from(l.b)}; });
})();
/* x: channels first, c by h by w */
function conv(x, l) {
  const {i: ci, o: co, kh, kw, ph, pw, dw, w, b} = l, H = x.h - kh + 1 + 2 * ph, W = x.w - dw * (kw - 1) + 2 * pw, out = new Float32Array(co * H * W), n = H * W;
  for (let o = 0; o < co; o++) {
    const base = o * n; out.fill(b[o], base, base + n);
    for (let c = 0; c < ci; c++) for (let a = 0; a < kh; a++) for (let e = 0; e < kw; e++) {
      const v = w[((o * ci + c) * kh + a) * kw + e]; if (v < 1e-4 && v > -1e-4) continue;
      const y0 = Math.max(0, ph - a), y1 = Math.min(H, x.h + ph - a), sx = e * dw - pw, x0 = Math.max(0, -sx), x1 = Math.min(W, x.w - sx);
      for (let y = y0; y < y1; y++) { let s = (c * x.h + y + a - ph) * x.w + x0 + sx, d = base + y * W + x0; for (let k = x0; k < x1; k++) out[d++] += v * x.d[s++]; }
    }
  }
  return {d: out, c: co, h: H, w: W};
}
const relu = x => { const d = x.d; for (let i = 0; i < d.length; i++) if (d[i] < 0) d[i] = 0; return x; };
function pool(x, ph, pw) { const H = x.h / ph | 0, W = x.w / pw | 0, o = new Float32Array(x.c * H * W); let k = 0; for (let c = 0; c < x.c; c++) for (let y = 0; y < H; y++) for (let i = 0; i < W; i++) { let m = -1e9; for (let a = 0; a < ph; a++) for (let e = 0; e < pw; e++) { const v = x.d[(c * x.h + y * ph + a) * x.w + i * pw + e]; if (v > m) m = v; } o[k++] = m; } return {d: o, c: x.c, h: H, w: W}; }
const add = (a, b) => { for (let i = 0; i < a.d.length; i++) a.d[i] += b.d[i]; return a; };
function run(strip, w) {
  let x = {d: strip, c: 1, h: 32, w};
  x = pool(relu(conv(x, net[0])), 2, 2); x = pool(relu(conv(x, net[1])), 2, 2); x = pool(relu(conv(x, net[2])), 2, 1); x = relu(conv(x, net[3])); x = relu(conv(x, net[4]));
  x = add(relu(conv(x, net[5])), x); x = add(relu(conv(x, net[6])), x); x = add(relu(conv(x, net[7])), x); x = conv(x, net[8]);
  const T = x.w, C = x.c, got = []; let prev = 0;
  for (let t = 0; t < T; t++) { let m = -1e9, k = 0, s = 0; for (let c = 0; c < C; c++) { const v = x.d[c * T + t]; if (v > m) { m = v; k = c; } } for (let c = 0; c < C; c++) s += Math.exp(x.d[c * T + t] - m); if (k && k !== prev) got.push([CH[k - 1], 1 / s, t]); else if (k && got.length) got[got.length - 1][1] = Math.max(got[got.length - 1][1], 1 / s); prev = k; }
  return got;
}
/* Cut one strip out of a grey picture, resized to 32 tall, with its contrast stretched like the training strips. */
function strip(g, W, H, x0, y0, w, h) {
  const ow = Math.max(32, Math.round(32 * w / h / 4) * 4), o = new Float32Array(32 * ow), sx = w / ow, sy = h / 32, nx = Math.ceil(sx * 1.2), ny = Math.ceil(sy * 1.2);
  for (let y = 0; y < 32; y++) for (let x = 0; x < ow; x++) { let s = 0; for (let a = 0; a < ny; a++) for (let b = 0; b < nx; b++) {
    const fx = Math.min(W - 1.001, Math.max(0, x0 + (x + (b + .5) / nx) * sx - .5)), fy = Math.min(H - 1.001, Math.max(0, y0 + (y + (a + .5) / ny) * sy - .5)), ix = fx | 0, iy = fy | 0, u = fx - ix, v = fy - iy, p = iy * W + ix;
    s += (g[p] * (1 - u) + g[p + 1] * u) * (1 - v) + (g[p + W] * (1 - u) + g[p + W + 1] * u) * v; } o[y * ow + x] = s / (nx * ny); }
  /* contrast by window of 256, as the training strips were 256 wide */
  const out = new Float32Array(o.length), step = Math.max(1, Math.ceil(ow / 256)), cw = ow / step;
  const lo = [], hi = [];
  for (let k = 0; k < step; k++) { const a = Math.round(k * cw), b = Math.round((k + 1) * cw), hs = new Uint32Array(256); let n = 0; for (let y = 0; y < 32; y++) for (let x = a; x < b; x++) { hs[Math.max(0, Math.min(255, o[y * ow + x] | 0))]++; n++; } let s = 0, l = 0, q = 255; while ((s += hs[l]) < n * .01) l++; s = 0; while ((s += hs[q]) < n * .01) q--; lo.push(l); hi.push(Math.max(l + 20, q)); }
  for (let x = 0; x < ow; x++) { const f = Math.max(0, Math.min(step - 1, (x + .5) / cw - .5)), k = f | 0, k2 = Math.min(step - 1, k + 1), u = f - k, l = lo[k] * (1 - u) + lo[k2] * u, q = hi[k] * (1 - u) + hi[k2] * u; for (let y = 0; y < 32; y++) out[y * ow + x] = Math.max(0, Math.min(1, (o[y * ow + x] - l) / (q - l))) - .5; }
  return [out, ow];
}
const FORM = /(?:TG|GG|SV)\d{2,3}\/(?:TG|GG|SV)\d{2,3}|\d{1,3}\/(?:SV|SM|S|M)-P|\d{1,3}\/\d{2,3}|SWSH\d{3}/g;
onmessage = async e => {
  const {id, grey, w, h, rows} = e.data, t = performance.now();
  try {
    await ready; const reads = [], strong = {};
    for (const [x, y, rw, rh] of rows) {
      const [s, ow] = strip(grey, w, h, x, y, rw, rh), got = run(s, ow);
      /* letters far apart belong to different words */
      let word = []; const words = [word]; for (const g of got) { if (word.length && g[2] - word[word.length - 1][2] > 9) words.push(word = []); word.push(g); }
      for (const q of words) { const txt = q.map(a => a[0]).join(''); for (const m of txt.matchAll(FORM)) { const part = q.slice(m.index, m.index + m[0].length); const sure = Math.min(...part.map(a => a[1])); reads.push({text: m[0], sure, y, rh}); if (sure > .85) strong[m[0]] = (strong[m[0]] || 0) + 1; } }
      if (Object.values(strong).some(n => n >= 2)) break; /* read twice and clearly: enough for this look */
    }
    postMessage({id, reads, ms: performance.now() - t});
  } catch (err) { postMessage({id, reads: [], error: String(err?.message || err)}); }
};
