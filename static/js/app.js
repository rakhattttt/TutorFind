/* TutorFind UI — vanilla JS, no build step. */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const I18N = window.TF_I18N || {};
  const t = (k, d) => I18N[k] || d || k;

  function csrf() {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : ($("[name=csrfmiddlewaretoken]") || {}).value || "";
  }
  window.tfCsrf = csrf;
  function icons(root) { if (window.lucide) window.lucide.createIcons({ attrs: {}, nameAttr: "data-lucide", root: root || document }); }
  window.tfIcons = icons;

  /* ---------- toasts ---------- */
  function toast(msg, type) {
    let box = $(".toasts");
    if (!box) { box = document.createElement("div"); box.className = "toasts"; box.setAttribute("role", "status"); box.setAttribute("aria-live", "polite"); document.body.appendChild(box); }
    const el = document.createElement("div");
    el.className = "toast " + (type === "error" ? "error" : "");
    const ico = document.createElement("i");
    ico.setAttribute("data-lucide", type === "error" ? "alert-circle" : (type === "info" ? "info" : "check-circle-2"));
    const span = document.createElement("span"); span.textContent = msg;
    el.append(ico, span); box.appendChild(el); icons(el);
    setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 320); }, 4200);
  }
  window.toast = toast;

  /* ---------- modals ---------- */
  function openModal(id) { const m = document.getElementById(id); if (!m) return; m.classList.add("open"); const f = m.querySelector("input,textarea,select,button.btn"); if (f) setTimeout(() => f.focus(), 50); }
  function closeModal(m) { m.classList.remove("open"); }
  window.tfOpenModal = openModal;
  document.addEventListener("click", (e) => {
    const o = e.target.closest("[data-modal-open]"); if (o) { e.preventDefault(); openModal(o.dataset.modalOpen); return; }
    const c = e.target.closest("[data-modal-close]"); if (c) { closeModal(c.closest(".modal-backdrop")); return; }
    if (e.target.classList.contains("modal-backdrop")) closeModal(e.target);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { $$(".modal-backdrop.open").forEach(closeModal); $$(".drawer.open").forEach(d => d.classList.remove("open")); $$(".dd.open,.pop.open").forEach(d => d.classList.remove("open")); }
  });

  /* ---------- confirm modal replacing window.confirm ---------- */
  let pendingForm = null;
  document.addEventListener("submit", (e) => {
    const f = e.target;
    if (f.dataset.confirm && !f.dataset.confirmed) {
      e.preventDefault(); pendingForm = f;
      const m = $("#confirm-modal");
      $("#confirm-title", m).textContent = f.dataset.confirmTitle || t("confirm", "Are you sure?");
      $("#confirm-text", m).textContent = f.dataset.confirm;
      const rw = $("#confirm-reason-wrap", m), r = $("#confirm-reason", m);
      rw.classList.toggle("hidden", !f.dataset.confirmReason); r.value = ""; r.required = !!f.dataset.confirmReason;
      const ok = $("#confirm-ok", m); ok.textContent = f.dataset.confirmOk || t("confirm_ok", "Confirm");
      ok.className = "btn " + (f.dataset.confirmDanger ? "btn-danger" : "");
      openModal("confirm-modal");
      return;
    }
    // loading state on the button that submitted
    const btn = e.submitter || f.querySelector("button[type=submit],button:not([type])");
    if (btn && !f.dataset.noLoading) { btn.classList.add("is-loading"); setTimeout(() => btn.classList.remove("is-loading"), 8000); }
  }, true);
  document.addEventListener("click", (e) => {
    if (e.target.id !== "confirm-ok" || !pendingForm) return;
    const m = $("#confirm-modal"), r = $("#confirm-reason", m);
    if (pendingForm.dataset.confirmReason) {
      if (!r.value.trim()) { r.classList.add("invalid"); r.focus(); return; }
      let h = pendingForm.querySelector("input[name=reason]");
      if (!h) { h = document.createElement("input"); h.type = "hidden"; h.name = "reason"; pendingForm.appendChild(h); }
      h.value = r.value.trim();
    }
    pendingForm.dataset.confirmed = "1"; closeModal(m);
    if (pendingForm.requestSubmit) pendingForm.requestSubmit(); else pendingForm.submit();
    pendingForm = null;
  });

  /* ---------- drawers, dropdowns, popovers ---------- */
  document.addEventListener("click", (e) => {
    const d = e.target.closest("[data-drawer-open]"); if (d) { e.preventDefault(); document.getElementById(d.dataset.drawerOpen).classList.add("open"); return; }
    if (e.target.closest("[data-drawer-close]") || e.target.classList.contains("scrim")) { const dr = e.target.closest(".drawer"); if (dr) dr.classList.remove("open"); }
    const tog = e.target.closest("[data-dd-toggle]");
    $$(".dd.open").forEach(x => { if (!tog || x !== tog.closest(".dd")) { if (!x.contains(e.target)) x.classList.remove("open"); } });
    if (tog) { e.preventDefault(); const dd = tog.closest(".dd"); dd.classList.toggle("open"); tog.setAttribute("aria-expanded", dd.classList.contains("open")); if (dd.classList.contains("open") && dd.dataset.feed) loadFeed(dd); }
    const p = e.target.closest("[data-pop]");
    $$(".pop.open").forEach(x => { if (!x.contains(e.target)) x.classList.remove("open"); });
    if (p) { e.preventDefault(); p.closest(".pop").classList.toggle("open"); }
  });

  /* ---------- notifications dropdown feed ---------- */
  function loadFeed(dd) {
    const list = $(".feed-list", dd);
    fetch(dd.dataset.feed, { headers: { "X-Requested-With": "fetch" } }).then(r => r.json()).then(j => {
      list.innerHTML = j.html; icons(list);
    }).catch(() => { list.textContent = t("load_error", "Could not load."); });
  }

  /* ---------- inline validation ---------- */
  function validate(el) {
    if (!el.willValidate || el.type === "hidden") return true;
    const field = el.closest(".field");
    let msg = "";
    if (el.validity.valueMissing) msg = t("required", "This field is required.");
    else if (el.validity.typeMismatch && el.type === "email") msg = t("email", "Enter a valid email address.");
    else if (el.validity.tooShort) msg = t("too_short", "Too short.").replace("{n}", el.minLength);
    else if (el.validity.rangeUnderflow || el.validity.rangeOverflow) msg = t("range", "Value is out of range.");
    else if (!el.validity.valid) msg = el.validationMessage;
    if (field) {
      field.classList.toggle("invalid", !!msg);
      let err = field.querySelector(".field-error.js");
      if (msg) { if (!err) { err = document.createElement("p"); err.className = "field-error js"; field.appendChild(err); } err.textContent = msg; }
      else if (err) err.remove();
    }
    return !msg;
  }
  document.addEventListener("blur", (e) => { if (e.target.matches && e.target.matches("form[data-validate] input,form[data-validate] select,form[data-validate] textarea")) validate(e.target); }, true);
  document.addEventListener("submit", (e) => {
    const f = e.target; if (!f.matches("form[data-validate]")) return;
    let ok = true; $$("input,select,textarea", f).forEach(el => { if (!validate(el)) ok = false; });
    if (!ok) { e.preventDefault(); e.stopImmediatePropagation(); const b = f.querySelector(".is-loading"); if (b) b.classList.remove("is-loading"); const first = f.querySelector(".invalid input,.invalid select,.invalid textarea"); if (first) first.focus(); }
  });
  f_novalidate();
  function f_novalidate() { $$("form[data-validate]").forEach(f => f.setAttribute("novalidate", "")); }

  /* ---------- password strength + show/hide ---------- */
  $$("[data-pw-meter]").forEach(inp => {
    const bar = document.getElementById(inp.dataset.pwMeter); const lbl = document.getElementById(inp.dataset.pwMeter + "-label");
    inp.addEventListener("input", () => {
      const v = inp.value; let s = 0;
      if (v.length >= 6) s++; if (v.length >= 10) s++; if (/[A-Z]/.test(v) && /[a-z]/.test(v)) s++; if (/\d/.test(v)) s++; if (/[^A-Za-z0-9]/.test(v)) s++;
      const lv = [[0, "#BE123C", t("pw_weak", "Weak")], [2, "#D97706", t("pw_ok", "Okay")], [3, "#0F766E", t("pw_good", "Good")], [4, "#047857", t("pw_strong", "Strong")]];
      let cur = lv[0]; lv.forEach(l => { if (s >= l[0]) cur = l; });
      bar.style.width = Math.max(8, s * 20) + "%"; bar.style.background = cur[1]; if (lbl) lbl.textContent = v ? cur[2] : "";
    });
  });
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-pw-toggle]"); if (!b) return;
    const inp = document.getElementById(b.dataset.pwToggle); const show = inp.type === "password";
    inp.type = show ? "text" : "password"; b.innerHTML = `<i data-lucide="${show ? "eye-off" : "eye"}"></i>`; b.setAttribute("aria-label", show ? t("hide", "Hide password") : t("show", "Show password")); icons(b);
  });

  /* ---------- demo sign-in autofill ---------- */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-demo-user]"); if (!b) return;
    const f = b.closest("form") || $("#login-form");
    $("#id_username").value = b.dataset.demoUser; $("#id_password").value = b.dataset.demoPass;
    $("#login-form").requestSubmit();
  });

  /* ---------- favorites (fetch, no reload) ---------- */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-fav]"); if (!b) return; e.preventDefault();
    if (b.dataset.login) { window.location = b.dataset.login; return; }
    b.disabled = true;
    fetch(b.dataset.fav, { method: "POST", headers: { "X-CSRFToken": csrf(), "X-Requested-With": "fetch" } })
      .then(r => r.ok ? r.json() : Promise.reject()).then(j => {
        $$(`[data-fav="${b.dataset.fav}"]`).forEach(x => { x.classList.toggle("on", j.saved); x.setAttribute("aria-pressed", j.saved); });
        toast(j.message);
      }).catch(() => toast(t("error", "Something went wrong."), "error")).finally(() => { b.disabled = false; });
  });

  /* ---------- review helpful ---------- */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-helpful]"); if (!b) return; e.preventDefault();
    if (b.dataset.login) { window.location = b.dataset.login; return; }
    fetch(b.dataset.helpful, { method: "POST", headers: { "X-CSRFToken": csrf(), "X-Requested-With": "fetch" } })
      .then(r => r.ok ? r.json() : Promise.reject()).then(j => { b.classList.toggle("on", j.on); $(".n", b).textContent = j.count; })
      .catch(() => toast(t("error", "Something went wrong."), "error"));
  });

  /* ---------- compare tray ---------- */
  const CKEY = "tf_compare";
  const getCmp = () => { try { return JSON.parse(localStorage.getItem(CKEY) || "[]"); } catch (e) { return []; } };
  const setCmp = (v) => { try { localStorage.setItem(CKEY, JSON.stringify(v)); } catch (e) { } };
  function renderTray() {
    const tray = $("#compare-tray"); if (!tray) return;
    const ids = getCmp();
    $$("[data-compare]").forEach(c => { c.checked = ids.includes(c.value); });
    $("#compare-count", tray).textContent = ids.length;
    const go = $("#compare-go", tray);
    go.href = tray.dataset.url + "?ids=" + ids.join(",");
    go.classList.toggle("is-disabled", ids.length < 2);
    go.setAttribute("aria-disabled", ids.length < 2);
    tray.classList.toggle("show", ids.length > 0);
  }
  document.addEventListener("change", (e) => {
    const c = e.target.closest("[data-compare]"); if (!c) return;
    let ids = getCmp();
    if (c.checked) { if (ids.length >= 3) { c.checked = false; toast(t("cmp_max", "You can compare up to 3 tutors."), "info"); return; } ids.push(c.value); }
    else ids = ids.filter(x => x !== c.value);
    setCmp(ids); renderTray();
  });
  document.addEventListener("click", (e) => {
    if (e.target.closest("#compare-clear")) { setCmp([]); renderTray(); }
    const go = e.target.closest("#compare-go"); if (go && go.classList.contains("is-disabled")) { e.preventDefault(); toast(t("cmp_min", "Pick at least 2 tutors to compare."), "info"); }
  });
  renderTray();

  /* ---------- grid / list toggle ---------- */
  const grid = $("#tutor-grid");
  if (grid) {
    const apply = (v) => { grid.classList.toggle("list-view", v === "list"); $$("[data-view]").forEach(b => b.classList.toggle("on", b.dataset.view === v)); };
    let v = "grid"; try { v = localStorage.getItem("tf_view") || "grid"; } catch (e) { }
    apply(v);
    document.addEventListener("click", (e) => { const b = e.target.closest("[data-view]"); if (!b) return; apply(b.dataset.view); try { localStorage.setItem("tf_view", b.dataset.view); } catch (er) { } });
  }

  /* ---------- auto-submit selects (sort) ---------- */
  document.addEventListener("change", (e) => { if (e.target.matches("[data-autosubmit]")) e.target.form.requestSubmit(); });

  /* ---------- count-up ---------- */
  const io = "IntersectionObserver" in window ? new IntersectionObserver((ents) => {
    ents.forEach(en => {
      if (!en.isIntersecting) return; io.unobserve(en.target);
      const el = en.target, end = parseFloat(el.dataset.count), dec = (el.dataset.count.split(".")[1] || "").length;
      const dur = 900, t0 = performance.now();
      const step = (now) => { const p = Math.min(1, (now - t0) / dur), e2 = 1 - Math.pow(1 - p, 3); el.textContent = (end * e2).toFixed(dec).replace(/\B(?=(\d{3})+(?!\d))/g, "\u202f"); if (p < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    });
  }, { threshold: .3 }) : null;
  $$("[data-count]").forEach(el => { if (io) io.observe(el); else el.textContent = el.dataset.count; });

  /* ---------- countdown ---------- */
  function tick() {
    $$("[data-countdown]").forEach(el => {
      let s = Math.floor((new Date(el.dataset.countdown) - new Date()) / 1000);
      if (s <= 0) { el.textContent = t("now", "Starting now"); return; }
      const d = Math.floor(s / 86400); s %= 86400; const h = Math.floor(s / 3600); s %= 3600; const m = Math.floor(s / 60); const sec = s % 60;
      el.textContent = (d ? d + t("d", "d") + " " : "") + String(h).padStart(2, "0") + ":" + String(m).padStart(2, "0") + ":" + String(sec).padStart(2, "0");
    });
  }
  if ($("[data-countdown]")) { tick(); setInterval(tick, 1000); }

  /* ---------- copy link ---------- */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-copy]"); if (!b) return; e.preventDefault();
    const txt = b.dataset.copy || window.location.href;
    const done = () => toast(t("copied", "Link copied"));
    if (navigator.clipboard) navigator.clipboard.writeText(txt).then(done, () => window.prompt("", txt)); else { window.prompt("", txt); }
  });

  /* ---------- client tabs / segmented toggles ---------- */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-tab]"); if (!b) return; e.preventDefault();
    const group = b.closest("[data-tabs]"); const scope = document.getElementById(group.dataset.tabs) || document;
    $$("[data-tab]", group).forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-selected", x === b); });
    $$("[data-panel]", scope).forEach(p => p.classList.toggle("hidden", p.dataset.panel !== b.dataset.tab));
  });

  /* ---------- review histogram filter ---------- */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-rfilter]"); if (!b) return;
    const v = b.dataset.rfilter, on = !b.classList.contains("on");
    $$("[data-rfilter]").forEach(x => x.classList.remove("on")); if (on) b.classList.add("on");
    let shown = 0;
    $$("[data-rating]").forEach(r => { const vis = !on || r.dataset.rating === v; r.classList.toggle("hidden", !vis); if (vis) shown++; });
    const em = $("#reviews-empty"); if (em) em.classList.toggle("hidden", shown > 0);
  });

  /* ---------- weekly availability editor ---------- */
  document.addEventListener("click", (e) => {
    const c = e.target.closest("[data-slot]"); if (!c) return; e.preventDefault();
    c.classList.toggle("on"); c.setAttribute("aria-pressed", c.classList.contains("on"));
    const inp = c.querySelector("input"); inp.disabled = !c.classList.contains("on");
  });
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-copy-day]"); if (!b) return; e.preventDefault();
    const from = b.dataset.copyDay;
    const hours = $$(`[data-slot][data-day="${from}"]`).map(c => [c.dataset.hour, c.classList.contains("on")]);
    for (let d = 0; d < 5; d++) { if (String(d) === from) continue; hours.forEach(([h, on]) => { const c = $(`[data-slot][data-day="${d}"][data-hour="${h}"]`); if (c) { c.classList.toggle("on", on); c.querySelector("input").disabled = !on; } }); }
    toast(t("copied_days", "Copied to Mon–Fri. Don't forget to save."), "info");
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest("[data-clear-slots]")) return; e.preventDefault();
    $$("[data-slot]").forEach(c => { c.classList.remove("on"); c.querySelector("input").disabled = true; });
  });

  /* ---------- booking: live server-side quote ---------- */
  const bf = $("#booking-form");
  if (bf) {
    const upd = () => {
      const fd = new FormData(bf); const p = new URLSearchParams();
      ["duration", "package", "trial"].forEach(k => { if (fd.get(k)) p.set(k, fd.get(k)); });
      const isTrial = fd.get("trial") === "1";
      $$("[name=duration]", bf).forEach(r => { r.disabled = isTrial; }); $$("[name=package]", bf).forEach(r => { r.disabled = isTrial; });
      fetch(bf.dataset.quote + "?" + p.toString(), { headers: { "X-Requested-With": "fetch" } }).then(r => r.json()).then(q => {
        Object.keys(q).forEach(k => { $$(`[data-q="${k}"]`).forEach(el => { el.textContent = q[k]; }); });
        $$("[data-q-discount-row]").forEach(el => el.classList.toggle("hidden", !q.discount_pct || q.discount_pct === "0"));
      });
    };
    bf.addEventListener("change", upd); upd();
  }

  /* ---------- smart match quiz ---------- */
  const quiz = $("#quiz");
  if (quiz) {
    let step = 0; const panels = $$(".quiz-panel", quiz), bars = $$(".quiz-steps span", quiz);
    const show = () => { panels.forEach((p, i) => p.classList.toggle("on", i === step)); bars.forEach((b, i) => b.classList.toggle("on", i <= step)); $("#quiz-back").classList.toggle("hidden", step === 0); $("#quiz-next").classList.toggle("hidden", step === panels.length - 1); $("#quiz-submit").classList.toggle("hidden", step !== panels.length - 1); };
    $("#quiz-next").addEventListener("click", () => {
      const req = panels[step].querySelector("[data-required]");
      if (req && !panels[step].querySelector("input:checked")) { toast(t("pick_one", "Please choose an option."), "info"); return; }
      step = Math.min(step + 1, panels.length - 1); show();
    });
    $("#quiz-back").addEventListener("click", () => { step = Math.max(step - 1, 0); show(); });
    quiz.addEventListener("change", (e) => { if (e.target.type === "radio" && step < panels.length - 1 && e.target.closest(".option-grid")) setTimeout(() => { $("#quiz-next").click(); }, 180); });
    const rng = $("#quiz-rate"); if (rng) { const out = $("#quiz-rate-out"); const f = () => { out.textContent = Number(rng.value).toLocaleString("ru-RU").replace(/,/g, " ") + " ₸"; }; rng.addEventListener("input", f); f(); }
    show();
  }

  /* ---------- earnings estimator ---------- */
  const est = $("#estimator");
  if (est) {
    const h = $("#est-hours", est), r = $("#est-rate", est);
    const fmt = (n) => Math.round(n).toLocaleString("ru-RU").replace(/,/g, " ") + " ₸";
    const f = () => { $("#est-hours-out").textContent = h.value; $("#est-rate-out").textContent = fmt(r.value); $("#est-week").textContent = fmt(h.value * r.value); $("#est-month").textContent = fmt(h.value * r.value * 4.3); };
    h.addEventListener("input", f); r.addEventListener("input", f); f();
  }

  /* ---------- FAQ search ---------- */
  const fq = $("#faq-search");
  if (fq) fq.addEventListener("input", () => {
    const q = fq.value.toLowerCase().trim(); let n = 0;
    $$("#faq details").forEach(d => { const hit = !q || d.textContent.toLowerCase().includes(q); d.classList.toggle("hidden", !hit); if (hit) n++; if (q && hit) d.open = true; });
    $("#faq-empty").classList.toggle("hidden", n > 0);
  });

  /* ---------- inbox: live polling ---------- */
  const convo = $("#convo");
  if (convo && convo.dataset.poll) {
    const box = $("#msgs"); const scroll = () => { box.scrollTop = box.scrollHeight; }; scroll();
    let timer = null, busy = false;
    const poll = () => {
      if (busy || document.hidden) return; busy = true;
      const last = box.dataset.last || 0;
      fetch(convo.dataset.poll + "?after=" + last, { headers: { "X-Requested-With": "fetch" } }).then(r => r.json()).then(j => {
        if (j.html) { const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 80; box.insertAdjacentHTML("beforeend", j.html); icons(box); if (atBottom) scroll(); }
        if (j.last) box.dataset.last = j.last;
      }).catch(() => { }).finally(() => { busy = false; });
    };
    const start = () => { if (!timer) timer = setInterval(poll, 6000); };
    const stop = () => { clearInterval(timer); timer = null; };
    document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); else { poll(); start(); } });
    start();
    const form = $("#composer");
    form.addEventListener("submit", (e) => {
      const txt = form.body.value.trim(); const file = form.attachment && form.attachment.files.length;
      if (!txt && !file) { e.preventDefault(); e.stopImmediatePropagation(); form.body.focus(); return; }
      if (file) return; // normal POST for attachments
      e.preventDefault(); e.stopImmediatePropagation();
      const fd = new FormData(form);
      fetch(form.action, { method: "POST", body: fd, headers: { "X-CSRFToken": csrf(), "X-Requested-With": "fetch" } })
        .then(r => r.ok ? r.json() : Promise.reject()).then(() => { form.body.value = ""; poll(); setTimeout(scroll, 300); })
        .catch(() => toast(t("error", "Something went wrong."), "error"));
    });
    form.body.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
    $$("[data-starter]").forEach(b => b.addEventListener("click", () => { form.body.value = b.dataset.starter; form.body.focus(); }));
  }
  const ts = $("#thread-search");
  if (ts) ts.addEventListener("input", () => { const q = ts.value.toLowerCase(); $$(".thread").forEach(th => th.classList.toggle("hidden", !th.textContent.toLowerCase().includes(q))); });

  /* ---------- charts ---------- */
  function charts() {
    if (!window.Chart) return;
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.color = "#64748B"; Chart.defaults.borderColor = "#E2E8F0";
    Chart.defaults.plugins.legend.labels.boxWidth = 10; Chart.defaults.locale = "ru-RU"; Chart.defaults.elements.line.cubicInterpolationMode = "monotone"; Chart.defaults.plugins.legend.labels.usePointStyle = true;
    $$("canvas[data-chart]").forEach(cv => {
      const cfg = JSON.parse(document.getElementById(cv.dataset.chart).textContent);
      cfg.options = Object.assign({ responsive: true, maintainAspectRatio: false, animation: { duration: 700 } }, cfg.options || {});
      new Chart(cv, cfg);
    });
  }

  /* ---------- django messages -> toasts ---------- */
  $$("#django-messages li").forEach(li => toast(li.textContent, li.dataset.level === "error" ? "error" : (li.dataset.level === "info" ? "info" : "ok")));

  icons(); charts();
})();
