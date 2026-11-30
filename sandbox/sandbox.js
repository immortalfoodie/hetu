// Shared sandbox behaviour: required-field check, sandbox OTP, acknowledgment number.
(function () {
  const SANDBOX_OTP = "123456";
  const form = document.querySelector("form");
  const prefix = document.body.dataset.ackPrefix || "SANDBOX";
  document.querySelectorAll("[data-next-step]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const target = document.getElementById(btn.dataset.nextStep || "step2");
      if (target) target.style.display = "block";
    });
  });
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    const err = document.getElementById("err");
    err.textContent = "";
    const missing = [];
    form.querySelectorAll("[required]").forEach(function (el) {
      if (el.type === "checkbox") {
        if (!el.checked) missing.push(el.id + " (declaration)");
      } else if (el.type === "radio") {
        if (!form.querySelector("input[name='" + el.name + "']:checked")) missing.push(el.name);
      } else if (!el.value.trim()) missing.push(el.id);
    });
    if (missing.length) { err.textContent = "Missing: " + Array.from(new Set(missing)).join(", "); return; }
    if (document.getElementById("otp").value.trim() !== SANDBOX_OTP) { err.textContent = "Invalid OTP"; return; }
    let n = "";
    for (let i = 0; i < 7; i++) n += Math.floor(Math.random() * 10);
    document.getElementById("ackNumber").textContent = prefix + "-SB-" + n;
    document.getElementById("ack").style.display = "block";
    form.querySelectorAll("input,select,button").forEach(function (el) { el.disabled = true; });
  });
})();
