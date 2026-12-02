// On-device document reading. Images NEVER leave the phone: OCR and QR decoding run in the browser,
// and only the extracted text fields (after the user reviews them) are sent to the server.
window.HetuOCR = (function () {
  // Self-hosted (no third-party requests: the user's IP and documents never touch a CDN).
  const TESS = "/vendor/tesseract/tesseract.min.js";
  const ZXING = "/vendor/zxing/index.js";
  const ZXING_WASM = "/vendor/zxing/zxing_reader.wasm";
  const JSQR = "/vendor/jsqr/jsQR.js";
  let worker = null;
  let zxingReady = null;
  const loaded = {};

  function load(src) {
    if (loaded[src]) return loaded[src];
    loaded[src] = new Promise(function (res, rej) {
      const s = document.createElement("script");
      s.src = src; s.onload = res; s.onerror = function () { rej(new Error("Could not load " + src)); };
      document.head.appendChild(s);
    });
    return loaded[src];
  }

  function fileToImage(file) {
    return new Promise(function (res, rej) {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = function () { res(img); setTimeout(function () { URL.revokeObjectURL(url); }, 0); };
      img.onerror = rej; img.src = url;
    });
  }

  function imageData(img, maxW) {
    const scale = Math.min(1, (maxW || 1600) / img.naturalWidth);
    const c = document.createElement("canvas");
    c.width = Math.round(img.naturalWidth * scale); c.height = Math.round(img.naturalHeight * scale);
    const ctx = c.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, c.width, c.height);
    const data = ctx.getImageData(0, 0, c.width, c.height);
    return { canvas: c, data: data, wipe: function () { ctx.clearRect(0, 0, c.width, c.height); c.width = c.height = 0; } };
  }

  // Rebuild text from word boxes, starting a new line wherever two words on a line are far apart.
  // Keeps a QR code or photo printed beside the name from being glued onto it as junk letters.
  function splitByGaps(data) {
    const out = [];
    (data.blocks || []).forEach(function (b) {
      (b.paragraphs || []).forEach(function (p) {
        (p.lines || []).forEach(function (l) {
          const ws = (l.words || []).filter(function (w) { return w.text && w.text.trim(); });
          if (!ws.length) return;
          const h = ws.map(function (w) { return w.bbox.y1 - w.bbox.y0; }).sort(function (a, b) { return a - b; })[Math.floor(ws.length / 2)] || 10;
          let cur = [ws[0].text];
          for (let i = 1; i < ws.length; i++) {
            if (ws[i].bbox.x0 - ws[i - 1].bbox.x1 > 2.5 * h) { out.push(cur.join(" ")); cur = []; }
            cur.push(ws[i].text);
          }
          out.push(cur.join(" "));
        });
      });
    });
    return out.join("\n");
  }

  async function readText(file) {
    await load(TESS);
    const img = await fileToImage(file);
    const im = regionData(img, [0, 0, 1, 1], Math.max(1600, Math.min(2600, 2200 * Math.max(img.naturalWidth, img.naturalHeight) / img.naturalWidth)));
    try {
      worker = worker || await window.Tesseract.createWorker("eng", 1, {
        workerPath: "/vendor/tesseract/worker.min.js", corePath: "/vendor/tesseract/", langPath: "/vendor/tesseract/lang",
        workerBlobURL: false, cacheMethod: "none" });
      const r = await worker.recognize(im.canvas, {}, { text: true, blocks: true });
      return splitByGaps(r.data) || r.data.text || "";
    } finally { im.wipe(); }
  }

  // Crop a region (fractions of the image), scale it so its longer side is `size` px (upscaling allowed up to 2.5x),
  // convert to grey and stretch the contrast (unless opts.stretch === false). Helps dense Secure QR codes in full-card photos.
  function regionData(img, r, size, opts) {
    opts = opts || {};
    const sx = Math.round(r[0] * img.naturalWidth), sy = Math.round(r[1] * img.naturalHeight);
    const sw = Math.max(1, Math.round(r[2] * img.naturalWidth)), sh = Math.max(1, Math.round(r[3] * img.naturalHeight));
    const scale = Math.min(2.5, size / Math.max(sw, sh));
    const c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(sw * scale)); c.height = Math.max(1, Math.round(sh * scale));
    const ctx = c.getContext("2d", { willReadFrequently: true });
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, sx, sy, sw, sh, 0, 0, c.width, c.height);
    const d = ctx.getImageData(0, 0, c.width, c.height), px = d.data;
    if (opts.stretch !== false) {
      let lo = 255, hi = 0;
      for (let i = 0; i < px.length; i += 16) { const y = (px[i] * 299 + px[i + 1] * 587 + px[i + 2] * 114) / 1000; if (y < lo) lo = y; if (y > hi) hi = y; }
      const span = Math.max(1, hi - lo);
      for (let i = 0; i < px.length; i += 4) {
        const y = Math.max(0, Math.min(255, ((px[i] * 299 + px[i + 1] * 587 + px[i + 2] * 114) / 1000 - lo) * 255 / span));
        px[i] = px[i + 1] = px[i + 2] = y;
      }
    }
    if (opts.sharpen && c.width > 2 && c.height > 2) {
      const w = c.width, h = c.height;
      const src = new Uint8ClampedArray(w * h);
      for (let i = 0, j = 0; i < px.length; i += 4, j++) src[j] = px[i];
      for (let y = 1; y < h - 1; y++) {
        for (let x = 1; x < w - 1; x++) {
          const idx = y * w + x;
          const v = Math.max(0, Math.min(255, 5 * src[idx] - src[idx - 1] - src[idx + 1] - src[idx - w] - src[idx + w]));
          const p = idx * 4;
          px[p] = px[p + 1] = px[p + 2] = v;
        }
      }
    }
    return { canvas: c, data: d, wipe: function () { ctx.clearRect(0, 0, c.width, c.height); c.width = c.height = 0; } };
  }

  function ensureZXing() {
    if (zxingReady) return zxingReady;
    zxingReady = load(ZXING).then(function () {
      return window.ZXingWASM.prepareZXingModule({
        overrides: {
          locateFile: function (path) {
            return path.endsWith(".wasm") ? ZXING_WASM : "/vendor/zxing/" + path;
          }
        },
        fireImmediately: true
      });
    }).catch(function (err) {
      zxingReady = null;
      throw err;
    });
    return zxingReady;
  }

  function isAadhaarQR(text) {
    if (!text) return false;
    const t = String(text).trim();
    const compact = t.replace(/\s+/g, "");
    return /^\d{100,}$/.test(compact) || /^<(?:PrintLetterBarcodeData|\?xml)/i.test(t);
  }

  function isDigiLockerQR(text) {
    if (!text) return false;
    const t = String(text).trim();
    return /^\[\s*"\d{3,6}"\s*,/.test(t) || /verify\.digilocker\.gov\.in/i.test(t);
  }

  // Where the big QR usually sits on an Aadhaar photo (front: right side; e-Aadhaar/back: right or bottom), then everything else.
  const QR_REGIONS = [[0, 0, 1, 1], [0.5, 0, 0.5, 1], [0, 0.5, 1, 0.5], [0.55, 0.1, 0.45, 0.8], [0.4, 0, 0.6, 0.65],
    [0.4, 0.35, 0.6, 0.65], [0, 0, 0.6, 1], [0, 0, 0.6, 0.65], [0, 0.35, 0.6, 0.65], [0.2, 0.15, 0.6, 0.7]];

  async function readQR(file, onProgress) {
    let fallback = null;
    function pick(texts) {
      for (const raw of (texts || [])) {
        if (!raw) continue;
        const t = String(raw).trim();
        if (!t) continue;
        if (isAadhaarQR(t)) return t;
        if (!fallback) fallback = t;
      }
      return null;
    }

    let hasZXing = false;
    try {
      await ensureZXing();
      hasZXing = !!(window.ZXingWASM && window.ZXingWASM.readBarcodes);
    } catch (e) { hasZXing = false; }

    const zxBase = { formats: ["QRCode"], tryHarder: true, tryRotate: true, tryInvert: true, tryDownscale: true, tryDenoise: true, maxNumberOfSymbols: 10 };
    const total = (hasZXing ? 3 + QR_REGIONS.length : 0) + (QR_REGIONS.length * (hasZXing ? 2 : 3));
    let n = 0;
    const step = function () { if (onProgress) onProgress(++n, Math.max(n, total)); };

    if (hasZXing) {
      step();
      try {
        const res = await window.ZXingWASM.readBarcodes(file, zxBase);
        const hit = pick((res || []).map(function (r) { return r && r.isValid !== false ? r.text : ""; }));
        if (hit) return hit;
        if (fallback && isDigiLockerQR(fallback)) return fallback;
      } catch (e) { /* fall through to browser-decoded image */ }
    }

    const img = await fileToImage(file);

    if (hasZXing) {
      const passes = [
        { r: [0, 0, 1, 1], size: 2800, opts: { stretch: false }, zx: Object.assign({ binarizer: "LocalAverage" }, zxBase) },
        { r: [0, 0, 1, 1], size: 2400, opts: { stretch: true, sharpen: true }, zx: Object.assign({ binarizer: "GlobalHistogram" }, zxBase) }
      ].concat(QR_REGIONS.map(function (r, idx) {
        return { r: r, size: idx === 0 ? 2000 : 1600, opts: { stretch: true }, zx: Object.assign({ binarizer: "LocalAverage" }, zxBase) };
      }));
      for (const p of passes) {
        step();
        const im = regionData(img, p.r, p.size, p.opts);
        try {
          const res = await window.ZXingWASM.readBarcodes(im.data, p.zx);
          const hit = pick((res || []).map(function (r) { return r && r.isValid !== false ? r.text : ""; }));
          if (hit) return hit;
        } catch (e) { /* continue */ }
        finally { im.wipe(); }
        await new Promise(function (res) { setTimeout(res, 0); });
      }
    }

    if ("BarcodeDetector" in window) {
      try {
        const det = new window.BarcodeDetector({ formats: ["qr_code"] });
        const codes = await det.detect(img);
        const hit = pick(codes.map(function (c) { return c.rawValue; }));
        if (hit) return hit;
        for (const r of [[0.5, 0, 0.5, 1], [0, 0.5, 1, 0.5], [0, 0, 0.6, 1]]) {
          const im = regionData(img, r, 1600, { stretch: false });
          try {
            const sub = await det.detect(im.canvas);
            const subHit = pick(sub.map(function (c) { return c.rawValue; }));
            if (subHit) return subHit;
          } finally { im.wipe(); }
        }
      } catch (e) { /* fall through to jsQR */ }
    }

    await load(JSQR);
    const sizes = hasZXing ? [1600, 1100] : [1600, 2400, 1100];
    for (const size of sizes) {
      for (const r of QR_REGIONS) {
        step();
        const im = regionData(img, r, size, { stretch: true });
        const code = window.jsQR(im.data.data, im.data.width, im.data.height, { inversionAttempts: "attemptBoth" });
        im.wipe();
        const hit = pick([code && code.data]);
        if (hit) return hit;
        await new Promise(function (res) { setTimeout(res, 0); });   // keep the page responsive
      }
    }
    return fallback;
  }

  // Printed Aadhaar text (front: name, DOB, gender, number; back: address). The 12-digit number is NOT returned —
  // only its last 4 digits, so the full number never leaves this function (it is typed by the user instead).
  function parseAadhaar(text) {
    const lines = text.split(/\n/).map(function (l) { return l.replace(/\s+/g, " ").trim(); }).filter(Boolean);
    const U = lines.map(function (l) { return l.toUpperCase(); });
    const out = { name: "", gender: "", dob: "", address_line: "", pincode: "", last4: "" };
    const num = text.replace(/[Oo](?=\d)/g, "0").match(/(?:^|[^\d])(\d{4})\s?(\d{4})\s?(\d{4})(?!\s?\d)/);
    if (num) out.last4 = num[3];
    const g = text.toUpperCase().match(/\b(FEMALE|MALE|TRANSGENDER)\b/);
    if (g) out.gender = g[1][0] + g[1].slice(1).toLowerCase();
    const dobLine = U.findIndex(function (l) { return /(DOB|BIRTH|\d{2}[\/\-.]\d{2}[\/\-.]\d{4})/.test(l); });
    const d = text.match(/(\d{2})[\/\-.](\d{2})[\/\-.](\d{4})/);
    if (d) out.dob = d[3] + "-" + d[2] + "-" + d[1];
    const STOP = /GOVERNMENT|INDIA|DOB|BIRTH|MALE|FEMALE|FATHER|AADHAAR|AADHAR|UNIQUE|AUTHORITY|ENROL|VID|ISSUE|DOWNLOAD|ADDRESS|HELP|WWW|MERA|PEHCHAAN/;
    const isName = function (l) { return /^[A-Za-z][A-Za-z .']{2,40}$/.test(l) && l.split(" ").length <= 5 && !STOP.test(l.toUpperCase()); };
    // Name: near the DOB / gender line (front) or just below "Government of India". Hindi lines read by the English
    // OCR come out as junk, so prefer Title Case lines with 2+ words, and real-looking words (vowels, no long consonant runs).
    const looksReal = function (l) { return l.split(" ").every(function (w) { return w.length < 2 || (/[aeiouy]/i.test(w) && !/[^aeiouy\s.']{5,}/i.test(w)); }); };
    const score = function (l) { const ws = l.split(" "); return (ws.length >= 2 ? 2 : 0) + (ws.every(function (w) { return /^[A-Z][a-z.']*$/.test(w) || w.length < 2; }) ? 2 : 0) + (looksReal(l) ? 1 : 0); };
    const anchors = [dobLine, U.findIndex(function (l) { return /(FEMALE|MALE|TRANSGENDER)/.test(l); })].filter(function (i) { return i > 0; });
    const cand = [];
    anchors.forEach(function (a) { for (let i = a - 1; i >= Math.max(0, a - 4); i--) if (isName(lines[i])) cand.push({ l: lines[i], d: a - i }); });
    const gi = U.findIndex(function (l) { return /GOVERNMENT OF INDIA/.test(l); });
    if (gi >= 0) for (let i = gi + 1; i <= Math.min(lines.length - 1, gi + 4); i++) if (isName(lines[i])) cand.push({ l: lines[i], d: i - gi + 1 });
    cand.sort(function (x, y) { return (score(y.l) - score(x.l)) || (x.d - y.d); });
    if (cand.length && score(cand[0].l) >= 3) out.name = cand[0].l;
    else if (cand.length) out.name = cand[0].l;
    const yob = text.match(/YEAR OF BIRTH\s*[:\-]?\s*(\d{4})/i);
    if (!out.dob && yob) out.dob = yob[1];
    const ai = U.findIndex(function (l) { return /\bADDRESS\b/.test(l); });
    if (ai >= 0) {
      const parts = [];
      for (let i = ai; i < Math.min(lines.length, ai + 8); i++) {
        let l = lines[i].replace(/^.*?ADDRESS\s*[:\-]?\s*/i, "");
        const pin = l.match(/\b(\d{6})\b/);
        if (pin) { out.pincode = pin[1]; l = l.replace(/[-,\s]*\b\d{6}\b.*/, ""); }
        if (l && /[A-Za-z]/.test(l)) parts.push(l);
        if (pin) break;
      }
      out.address_line = parts.join(" ").replace(/\s*,\s*/g, ", ").replace(/,(\s*,)+/g, ",").replace(/^(S|D|W|C)\s?\/\s?O\s*[:\-]?\s*[A-Za-z .]+,\s*/i, "").replace(/\s*,\s*,/g, ",").slice(0, 200);
    }
    if (!out.pincode) { const pins = text.match(/\b\d{6}\b/g); if (pins && ai >= 0) out.pincode = pins[pins.length - 1]; }
    return out;
  }

  function parsePAN(text) {
    const T = text.toUpperCase();
    const pan = (T.match(/\b[A-Z]{5}[0-9]{4}[A-Z]\b/) || [])[0] || "";
    const lines = T.split(/\n/).map(function (l) { return l.trim(); }).filter(Boolean);
    let name = "";
    for (let i = 0; i < lines.length; i++) {
      if (/^NAME\b|\/\s*NAME/.test(lines[i]) && !/FATHER/.test(lines[i]) && lines[i + 1]) { name = lines[i + 1]; break; }
    }
    if (!name) {
      const cand = lines.filter(function (l) { return /^[A-Z .]{5,40}$/.test(l) && !/INCOME|TAX|DEPARTMENT|GOVT|INDIA|PERMANENT|ACCOUNT|NUMBER|CARD|SIGNATURE/.test(l); });
      name = cand[0] || "";
    }
    return { pan: pan, pan_name: name.replace(/[^A-Z .]/g, "").trim() };
  }

  function parseCheque(text) {
    const T = text.toUpperCase().replace(/O(?=\d)/g, "0");
    const ifsc = (T.match(/\b[A-Z]{4}0[A-Z0-9]{6}\b/) || [])[0] || "";
    const nums = (text.match(/\b\d{9,18}\b/g) || []).sort(function (a, b) { return b.length - a.length; });
    return { ifsc: ifsc, account_number: nums[0] || "" };
  }

  return { readText: readText, readQR: readQR, parsePAN: parsePAN, parseCheque: parseCheque, parseAadhaar: parseAadhaar };
})();
