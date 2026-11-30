// Microphone -> 16 kHz mono 16-bit WAV, recorded on the device (Gnani accepts WAV; Chrome records WebM natively).
// The WAV is sent once to our server, which forwards it to Gnani for transcription and keeps nothing.
window.HetuVoice = (function () {
  const TARGET_RATE = 16000, MAX_SECONDS = 25;
  let ctx = null, stream = null, node = null, src = null, chunks = [], timer = null, inRate = 48000;

  function supported() { return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && (window.AudioContext || window.webkitAudioContext)); }

  async function start(onAutoStop) {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    inRate = ctx.sampleRate;
    src = ctx.createMediaStreamSource(stream);
    node = ctx.createScriptProcessor(4096, 1, 1);
    chunks = [];
    node.onaudioprocess = function (e) { chunks.push(new Float32Array(e.inputBuffer.getChannelData(0))); };
    src.connect(node); node.connect(ctx.destination);
    timer = setTimeout(function () { if (onAutoStop) onAutoStop(); }, MAX_SECONDS * 1000);
  }

  function downsample(buf, from, to) {
    if (from === to) return buf;
    const ratio = from / to, out = new Float32Array(Math.floor(buf.length / ratio));
    for (let i = 0; i < out.length; i++) {
      const s = Math.floor(i * ratio), e = Math.min(Math.floor((i + 1) * ratio), buf.length);
      let sum = 0; for (let j = s; j < e; j++) sum += buf[j];
      out[i] = sum / Math.max(1, e - s);
    }
    return out;
  }

  function wav(samples, rate) {
    const b = new ArrayBuffer(44 + samples.length * 2), v = new DataView(b);
    const w = function (o, s) { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
    w(0, "RIFF"); v.setUint32(4, 36 + samples.length * 2, true); w(8, "WAVE"); w(12, "fmt ");
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true);
    v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, samples.length * 2, true);
    for (let i = 0; i < samples.length; i++) { const x = Math.max(-1, Math.min(1, samples[i])); v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7fff, true); }
    return new Blob([b], { type: "audio/wav" });
  }

  async function stop() {
    clearTimeout(timer);
    try { src && src.disconnect(); node && node.disconnect(); } catch (e) { /* already stopped */ }
    if (stream) stream.getTracks().forEach(function (tr) { tr.stop(); });
    if (ctx) await ctx.close();
    let len = 0; chunks.forEach(function (c) { len += c.length; });
    const all = new Float32Array(len); let off = 0;
    chunks.forEach(function (c) { all.set(c, off); off += c.length; });
    chunks = []; stream = ctx = node = src = null;
    return wav(downsample(all, inRate, TARGET_RATE), TARGET_RATE);
  }

  return { supported: supported, start: start, stop: stop };
})();
