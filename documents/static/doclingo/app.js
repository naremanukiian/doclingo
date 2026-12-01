/* DocLingo front-end: guilloche generator, holographic seal, command palette, live updates, toasts. */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const root = document.documentElement;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  // interface strings come from the server, already translated (documents/context.py)
  let STR = {};
  try { STR = JSON.parse(document.getElementById("ui-strings").textContent); } catch (e) { /* page without strings */ }
  const T = (k, ...args) => { let s = STR[k] || k; args.forEach(a => { s = s.replace("%s", a); }); return s; };

  /* ------------------------------------------------------------ guilloche (security-print) curves */
  // Hypotrochoid: the curve drawn by a point on a circle rolling inside another — the basis of banknote rosettes.
  function hypotrochoid(cx, cy, R, r, d, scale, phase = 0, steps = 1400) {
    const k = (R - r) / r;
    const turns = r / gcd(R, r);
    let p = "";
    for (let i = 0; i <= steps; i++) {
      const t = (i / steps) * 2 * Math.PI * turns;
      const x = cx + scale * ((R - r) * Math.cos(t + phase) + d * Math.cos(k * t - phase));
      const y = cy + scale * ((R - r) * Math.sin(t + phase) - d * Math.sin(k * t - phase));
      p += (i ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1);
    }
    return p + "Z";
  }
  function gcd(a, b) { return b ? gcd(b, a % b) : a; }

  function rosettePaths(cx, cy, size, layers = 7, seed = 0) {
    const out = [];
    for (let i = 0; i < layers; i++) {
      const R = 96, r = 36 + ((i + seed) % 3) * 4, d = 58 - i * 3.5;
      out.push(hypotrochoid(cx, cy, R, r, d, size / 340, i * 0.09 + seed));
    }
    return out;
  }

  function rosetteSVG(size, color, opts = {}) {
    const c = size / 2;
    const paths = rosettePaths(c, c, size, opts.layers || 7, opts.seed || 0)
      .map(d => `<path d="${d}" fill="none" stroke="${color}" stroke-width="${opts.w || 0.6}"/>`).join("");
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}">${paths}</svg>`;
  }

  // Seamless paper tile: a rosette in the middle and quarter rosettes in the corners.
  function paperTile(color) {
    const S = 520, h = S / 2, w = 0.45;
    let paths = "";
    for (const [x, y, seed] of [[h, h, 0], [0, 0, 1], [S, 0, 1], [0, S, 1], [S, S, 1]]) {
      paths += rosettePaths(x, y, 300, 5, seed).map(d => `<path d="${d}" fill="none" stroke="${color}" stroke-width="${w}"/>`).join("");
    }
    // fine wave lines (microline security background)
    for (let i = 0; i < 26; i++) {
      let d = "";
      for (let x = 0; x <= S; x += 8) {
        const y = i * 20 + 6 * Math.sin((x / S) * 4 * Math.PI + i * 0.6);
        d += (x ? "L" : "M") + x + " " + y.toFixed(1);
      }
      paths += `<path d="${d}" fill="none" stroke="${color}" stroke-width="0.3" opacity=".6"/>`;
    }
    return `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${S} ${S}">${paths}</svg>`)}")`;
  }

  function paintPaper() {
    const color = getComputedStyle(root).getPropertyValue("--guilloche").trim() || "#8FAEA2";
    root.style.setProperty("--paper-pattern", paperTile(color));
    root.style.setProperty("--paper-pattern-faint", paperTile("rgba(143,174,162,.35)"));
    $$("[data-guilloche]").forEach(el => {
      const size = +el.dataset.size || 400;
      el.innerHTML = rosetteSVG(size, el.dataset.color || color, { layers: +el.dataset.layers || 9, w: +el.dataset.w || 0.7, seed: +el.dataset.seed || 0 });
      const svg = el.firstElementChild;
      svg.setAttribute("class", "rosette-svg");
      svg.setAttribute("aria-hidden", "true");
      svg.style.width = "100%"; svg.style.height = "100%";
    });
  }

  /* ------------------------------------------------------------ theme: paper / UV lamp */
  function setTheme(t) {
    root.dataset.theme = t;
    try { localStorage.setItem("dl-theme", t); } catch (e) { /* storage may be blocked */ }
    const btn = $("#theme-btn");
    if (btn) btn.setAttribute("aria-label", t === "uv" ? T("theme_light") : T("theme_dark"));
    paintPaper();
  }
  function toggleTheme() {
    const next = root.dataset.theme === "uv" ? "paper" : "uv";
    if (document.startViewTransition && !reduced) document.startViewTransition(() => setTheme(next));
    else setTheme(next);
  }

  /* ------------------------------------------------------------ holographic seal follows the pointer */
  function initSeal() {
    $$(".seal").forEach(seal => {
      const disc = $(".disc", seal);
      if (!disc || reduced) return;
      const move = e => {
        const r = seal.getBoundingClientRect();
        const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
        seal.style.setProperty("--rx", ((0.5 - y) * 26).toFixed(1) + "deg");
        seal.style.setProperty("--ry", ((x - 0.5) * 26).toFixed(1) + "deg");
        seal.style.setProperty("--gx", (x * 100).toFixed(0) + "%");
        seal.style.setProperty("--gy", (y * 100).toFixed(0) + "%");
        disc.style.setProperty("--foil-angle", (x * 180 + y * 180).toFixed(0) + "deg");
      };
      seal.addEventListener("pointermove", move);
      seal.addEventListener("pointerleave", () => { seal.style.setProperty("--rx", "0deg"); seal.style.setProperty("--ry", "0deg"); });
      // the page itself also tilts the seal slightly, so it shimmers while scrolling on touch devices
      addEventListener("scroll", () => disc.style.setProperty("--foil-angle", (scrollY / 3 % 360) + "deg"), { passive: true });
    });
  }

  /* ------------------------------------------------------------ live updates (Server-Sent Events) */
  function initLive() {
    const url = document.body.dataset.stream;
    if (!url || !window.EventSource) return;
    const start = document.body.dataset.status;
    const es = new EventSource(url);
    es.addEventListener("status", e => {
      const d = JSON.parse(e.data);
      const bar = $("#meter"); if (bar) bar.style.width = d.progress + "%";
      const pb = $("[role=progressbar]"); if (pb) pb.setAttribute("aria-valuenow", d.progress);
      const st = $("#stage"); if (st) st.textContent = d.stage || T("waiting_worker");
      if (d.status !== start) { es.close(); location.reload(); }
    });
    es.addEventListener("audit", e => {
      const d = JSON.parse(e.data);
      if (d.action === "downloaded") return;
      if (d.actor === document.body.dataset.user && (d.action === "edited")) return;  // our own autosaves
      if (d.actor === document.body.dataset.user && document.body.dataset.editUrl) return;
      es.close();
      toast(`${d.actor}: ${d.action.replaceAll("_", " ")}`);
      setTimeout(() => location.reload(), 900);
    });
  }

  /* ------------------------------------------------------------ toasts */
  function toast(text, kind = "success") {
    let host = $(".toasts");
    if (!host) { host = document.createElement("div"); host.className = "toasts"; host.setAttribute("role", "status"); document.body.append(host); }
    const t = document.createElement("div");
    t.className = "toast " + kind; t.textContent = text;
    host.append(t);
    setTimeout(() => { t.classList.add("leaving"); setTimeout(() => t.remove(), 350); }, kind === "error" ? 7000 : 4200);
  }

  /* ------------------------------------------------------------ command palette (Ctrl/⌘ K) */
  function initPalette() {
    const pal = $("#palette");
    if (!pal) return;
    const input = $("input", pal), list = $("ul", pal);
    const base = JSON.parse($("#palette-data").textContent);
    let jobs = null, items = [], sel = 0;

    async function loadJobs() {
      if (jobs || !base.signedIn) return;
      try {
        const r = await fetch("/api/jobs/", { headers: { Accept: "application/json" } });
        jobs = r.ok ? (await r.json()).jobs : [];
      } catch (e) { jobs = []; }
      render();
    }
    function score(q, s) {
      s = s.toLowerCase(); if (!q) return 1;
      let i = 0, sc = 0;
      for (const ch of q) { const j = s.indexOf(ch, i); if (j < 0) return 0; sc += j === i ? 2 : 1; i = j + 1; }
      return sc + (s.startsWith(q) ? 5 : 0);
    }
    function render() {
      const q = input.value.trim().toLowerCase();
      const pool = [
        ...base.actions.map(a => ({ ...a, group: T("go_to") })),
        ...(jobs || []).map(j => ({ label: j.file, hint: (j.certificate_number || j.status.replaceAll("_", " ")) + (j.document_type ? " · " + j.document_type.replace("_", " ") : ""), href: "/jobs/" + j.id + "/", group: T("documents") })),
        { label: root.dataset.theme === "uv" ? T("theme_light") : T("theme_dark"), hint: "T", run: toggleTheme, group: T("settings") },
      ];
      if (/^dl-\d{6,}/i.test(q)) pool.unshift({ label: T("verify_cert", q.toUpperCase()), href: "/verify/" + encodeURIComponent(q.toUpperCase()) + "/", group: T("verify") });
      items = pool.map(it => ({ it, s: score(q, it.label + " " + (it.hint || "")) })).filter(x => x.s > 0)
        .sort((a, b) => b.s - a.s).slice(0, 12).map(x => x.it);
      sel = Math.min(sel, Math.max(0, items.length - 1));
      let html = "", g = null;
      items.forEach((it, i) => {
        if (it.group !== g) { g = it.group; html += `<li class="group" role="presentation">${esc(g)}</li>`; }
        html += `<li role="option" id="pal-${i}" data-i="${i}" aria-selected="${i === sel}"><span>${esc(it.label)}</span><span class="k">${esc(it.hint || "")}</span></li>`;
      });
      input.setAttribute("aria-activedescendant", items.length ? "pal-" + sel : "");
      list.innerHTML = html || `<li class="group" role="presentation">${esc(T("no_matches"))}</li>`;
    }
    const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
    let back = null;
    function open() { back = document.activeElement; pal.classList.add("open"); input.value = ""; sel = 0; render(); input.focus(); loadJobs(); }
    function close() { pal.classList.remove("open"); if (back && back.focus) back.focus(); }
    function go(i) { const it = items[i]; if (!it) return; close(); if (it.run) it.run(); else location.href = it.href; }

    $$("[data-open-palette]").forEach(b => b.addEventListener("click", open));
    addEventListener("keydown", e => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); pal.classList.contains("open") ? close() : open(); }
      else if (e.key === "/" && !/input|textarea|select/i.test(document.activeElement.tagName)) { e.preventDefault(); open(); }
      else if (pal.classList.contains("open")) {
        if (e.key === "Escape") close();
        else if (e.key === "ArrowDown") { sel = (sel + 1) % Math.max(items.length, 1); render(); e.preventDefault(); }
        else if (e.key === "ArrowUp") { sel = (sel - 1 + items.length) % Math.max(items.length, 1); render(); e.preventDefault(); }
        else if (e.key === "Enter") { e.preventDefault(); go(sel); }
      }
    });
    input.addEventListener("input", () => { sel = 0; render(); });
    list.addEventListener("click", e => { const li = e.target.closest("li"); if (li) go(+li.dataset.i); });
    pal.addEventListener("click", e => { if (e.target === pal) close(); });
  }


  /* ------------------------------------------------------------ small shared widgets */
  // tabs (WAI-ARIA pattern): arrow keys move between tabs, the choice is kept in the URL hash
  function initTabs() {
    $$("[data-tabs]").forEach(box => {
      const tabs = $$("[role=tab]", box);
      const show = (tab, focus) => {
        tabs.forEach(t => {
          const on = t === tab;
          t.setAttribute("aria-selected", on); t.tabIndex = on ? 0 : -1;
          const panel = document.getElementById(t.getAttribute("aria-controls"));
          panel.hidden = !on;
          if (on) $$("iframe[data-src]", panel).forEach(f => { f.src = f.dataset.src; f.removeAttribute("data-src"); });
        });
        if (focus) tab.focus();
        if (tab.dataset.tab) history.replaceState(null, "", "#" + tab.dataset.tab);
      };
      tabs.forEach((t, i) => {
        t.addEventListener("click", () => show(t));
        t.addEventListener("keydown", e => {
          const n = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
          if (n) { e.preventDefault(); show(tabs[(i + n + tabs.length) % tabs.length], true); }
          if (e.key === "Home") { e.preventDefault(); show(tabs[0], true); }
          if (e.key === "End") { e.preventDefault(); show(tabs[tabs.length - 1], true); }
        });
      });
      const wanted = location.hash.slice(1) || box.dataset.default;
      show(tabs.find(t => t.dataset.tab === wanted) || tabs.find(t => t.getAttribute("aria-selected") === "true") || tabs[0]);
      box.showTab = key => { const t = tabs.find(x => x.dataset.key === key || x.dataset.tab === key); if (t) show(t, true); };
    });
  }

  // modal dialogs: native <dialog> gives focus trapping and Esc; we add openers, closers and backdrop click
  function initDialogs() {
    $$("[data-dialog]").forEach(b => b.addEventListener("click", () => {
      const d = document.getElementById(b.dataset.dialog);
      if (!d) return;
      $$("details.menu[open]").forEach(m => m.open = false);
      d.showModal();
      const first = $("textarea, input:not([type=hidden])", d); if (first) first.focus();
    }));
    $$("dialog").forEach(d => {
      $$("[data-close]", d).forEach(b => b.addEventListener("click", () => d.close()));
      d.addEventListener("click", e => { if (e.target === d) d.close(); });
      $$("form", d).forEach(f => f.addEventListener("submit", () => $$("button[type=submit]", f).forEach(b => { b.disabled = true; })));
    });
  }

  // A form posted twice (double-click, or a demo chip + the Sign in button) sends a stale CSRF token the second
  // time, because signing in rotates it -> "403 CSRF verification failed". Let each page post a form only once.
  function initSubmitOnce() {
    document.addEventListener("submit", e => {
      const f = e.target;
      if (e.defaultPrevented || (f.method || "").toLowerCase() !== "post") return;   // fetch/XHR forms handle themselves
      if (f.dataset.sent) { e.preventDefault(); return; }
      f.dataset.sent = "1";
    });
    // back/forward cache restores the page as it was: allow posting again
    addEventListener("pageshow", e => { if (e.persisted) $$("form[data-sent]").forEach(f => delete f.dataset.sent); });
  }

  // <details> menus: close on outside click and Escape, like a real menu
  function initMenus() {
    document.addEventListener("click", e => $$("details.menu[open]").forEach(m => { if (!m.contains(e.target)) m.open = false; }));
    document.addEventListener("keydown", e => {
      if (e.key !== "Escape") return;
      $$("details.menu[open]").forEach(m => { m.open = false; $("summary", m).focus(); });
    });
  }

  function initSmall() {
    $$("select[data-autosubmit]").forEach(s => s.addEventListener("change", () => s.form.submit()));
    $$("[data-reveal]").forEach(b => b.addEventListener("click", () => {
      const i = document.getElementById(b.dataset.reveal), show = i.type === "password";
      i.type = show ? "text" : "password"; b.setAttribute("aria-pressed", show);
    }));
    $$("[data-demo]").forEach(b => b.addEventListener("click", () => {
      $("#id_username").value = b.dataset.demo; $("#id_password").value = b.dataset.demo;
      $("#id_password").form.requestSubmit();
    }));
    $$("[data-copy]").forEach(b => b.addEventListener("click", () =>
      navigator.clipboard.writeText(b.dataset.copy).then(() => toast(T("copied")), () => toast(T("copy_failed"), "error"))));
  }

  /* ------------------------------------------------------------ new translation: checks before uploading */
  function initUpload() {
    const form = $("form[data-upload]");
    if (!form) return;
    const input = $("input[type=file]", form), drop = $(".drop", form), preview = $(".preview", form);
    const bar = $(".upload-bar i", form), picked = $(".picked", form), err = $("#file-err");
    const src = $("[name=source_lang]", form), tgt = $("[name=target_lang]", form), langErr = $("#lang-err");
    const exts = (form.dataset.exts || "").split(","), max = +form.dataset.maxBytes || 20e6;
    const btn = $("button[type=submit]", form);

    const checkFile = () => {
      const f = input.files[0];
      let msg = "";
      if (f) {
        const ext = "." + f.name.split(".").pop().toLowerCase();
        if (!exts.includes(ext)) msg = T("bad_type");
        else if (f.size > max) msg = T("too_big");
      }
      err.textContent = msg;
      drop.classList.toggle("invalid", !!msg);
      input.setAttribute("aria-invalid", msg ? "true" : "false");
      return f && !msg;
    };
    const checkLangs = () => {
      const same = src.value === tgt.value;
      langErr.textContent = same ? T("same_lang") : "";
      tgt.setAttribute("aria-invalid", same ? "true" : "false");
      return !same;
    };
    const showFile = () => {
      const f = input.files[0];
      preview.innerHTML = ""; drop.classList.remove("has-preview", "has-file");
      if (!f) { picked.textContent = ""; return; }
      const ok = checkFile();
      picked.textContent = ok ? T("ready_file", f.name) : "";
      drop.classList.toggle("has-file", ok);
      if (ok && f.type.startsWith("image/")) {
        const img = new Image(); img.src = URL.createObjectURL(f); img.alt = ""; preview.append(img);
        drop.classList.add("has-preview");
      }
    };
    ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, () => drop.classList.remove("over")));
    drop.addEventListener("drop", e => { e.preventDefault(); if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; showFile(); } });
    input.addEventListener("change", showFile);
    [src, tgt].forEach(s => s.addEventListener("change", checkLangs));
    const swap = $("[data-swap]", form);
    if (swap) swap.addEventListener("click", () => { [src.value, tgt.value] = [tgt.value, src.value]; checkLangs(); });

    form.addEventListener("submit", e => {
      const okFile = checkFile() && input.files.length, okLang = checkLangs();
      if (!input.files.length) { err.textContent = T("bad_type"); drop.classList.add("invalid"); }
      if (!okFile || !okLang) { e.preventDefault(); (okFile ? tgt : input).focus(); drop.scrollIntoView({ block: "center", behavior: reduced ? "auto" : "smooth" }); return; }
      if (!window.XMLHttpRequest) return;
      e.preventDefault();
      btn.disabled = true; btn.textContent = T("uploading");
      drop.classList.add("uploading");
      const xhr = new XMLHttpRequest();
      xhr.open("POST", form.action || location.href);
      xhr.upload.onprogress = ev => { if (ev.lengthComputable) bar.style.width = (ev.loaded / ev.total * 100).toFixed(0) + "%"; };
      xhr.upload.onload = () => { btn.textContent = T("reading"); bar.style.width = "100%"; };
      xhr.onload = () => {
        if (xhr.responseURL && xhr.responseURL !== location.href) location.href = xhr.responseURL;
        else { document.open(); document.write(xhr.responseText); document.close(); }
      };
      xhr.onerror = () => { btn.disabled = false; btn.textContent = T("upload"); drop.classList.remove("uploading"); toast(T("upload_failed"), "error"); };
      xhr.send(new FormData(form));
    });
  }

  /* ------------------------------------------------------------ review workspace */
  const csrf = () => (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || ($("input[name=csrfmiddlewaretoken]") || {}).value || "";
  let saving = 0, lastSaved = null;

  function setSaveState(text, cls = "") {
    $$("[data-save-state]").forEach(el => { el.textContent = text; el.className = "save-state " + cls; });
  }
  setInterval(() => {
    if (lastSaved && !saving) {
      const s = Math.round((Date.now() - lastSaved) / 1000);
      setSaveState(s < 5 ? T("saved_now") : s < 60 ? T("saved_s", s) : T("saved_m", Math.round(s / 60)), "ok");
    }
  }, 5000);

  async function post(url, data) {
    const fd = new FormData();
    Object.entries(data).forEach(([k, v]) => fd.append(k, v));
    const r = await fetch(url, { method: "POST", body: fd, headers: { "X-CSRFToken": csrf(), "X-Requested-With": "fetch" }, credentials: "same-origin" });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(body.error || `HTTP ${r.status}`);
    return body;
  }

  async function save(data) {
    const url = document.body.dataset.editUrl;
    if (!url) return;
    saving++; setSaveState(T("saving"), "busy");
    try {
      const state = await post(url, data);
      lastSaved = Date.now();
      applyState(state);
      setSaveState(T("saved_now"), "ok");
      // the PDF preview is stale now: reload it the next time the tab is opened
      $$("#panel-final iframe[src]").forEach(f => { f.dataset.src = f.src.split("&_=")[0] + "&_=" + Date.now(); f.removeAttribute("src"); });
    } catch (err) {
      setSaveState(T("not_saved"), "err");
      toast(T("couldnt_save", err.message), "error");
    } finally { saving--; }
  }

  function applyState(state) {
    Object.entries(state.items || {}).forEach(([ref, it]) => {
      const row = document.getElementById(ref);
      $$(`.box[data-ref="${ref}"]`).forEach(el => el.classList.toggle("flagged", it.flagged));
      if (!row) return;
      if (row.classList.contains("row-flagged") && !it.flagged) row.classList.add("just-resolved");
      row.classList.toggle("row-flagged", it.flagged);
      const flag = $(".flag", row);
      if (flag && !it.flagged) flag.classList.add("resolved");
      const ta = $("textarea", row);
      if (ta && document.activeElement !== ta && ta.value !== it.text) ta.value = it.text;
      if (it.edited) { const m = $("[data-method]", row); if (m) m.textContent = T("corrected"); }
    });
    updateDock(state.flagged_count, state.gate || []);
  }

  function initAutosave() {
    if (!document.body.dataset.editUrl) return;
    $$("textarea[name^=field-], textarea[name^=block-]").forEach(ta => {
      let timer;
      ta.dataset.saved = ta.value;
      const flush = () => { clearTimeout(timer); if (ta.value !== ta.dataset.saved) { ta.dataset.saved = ta.value; save({ [ta.name]: ta.value }); } };
      ta.addEventListener("input", () => { setSaveState(T("editing"), "busy"); clearTimeout(timer); timer = setTimeout(flush, 900); });
      ta.addEventListener("blur", flush);
      ta.addEventListener("focus", () => focusRow(ta.closest(".item"), false));
    });
    $$("input[type=checkbox][name^=verify-]").forEach(cb => cb.addEventListener("change", () => { if (cb.checked) save({ [cb.name]: "on" }); }));
    // without JavaScript the form posts normally; with it, autosave makes submitting unnecessary
    $$("form.items").forEach(f => f.addEventListener("submit", e => { e.preventDefault(); $$("textarea", f).forEach(t => t.dispatchEvent(new Event("blur"))); }));
    addEventListener("beforeunload", e => { if (saving) { e.preventDefault(); e.returnValue = ""; } });
  }

  function autosize() {
    $$("textarea").forEach(ta => {
      const fit = () => { ta.style.height = "auto"; ta.style.height = ta.scrollHeight + 2 + "px"; };
      ta.addEventListener("input", fit); fit();
      // textareas inside hidden tabs measure 0: fit again once visible
      new IntersectionObserver(es => es.forEach(en => en.isIntersecting && fit())).observe(ta);
    });
  }

  function initRetranslate() {
    const url = document.body.dataset.retranslateUrl;
    $$("[data-retranslate]").forEach(btn => btn.addEventListener("click", async () => {
      const ref = btn.dataset.retranslate, row = document.getElementById(ref), ta = row && $("textarea", row);
      btn.disabled = true; const label = btn.textContent; btn.textContent = T("translating");
      try {
        const res = await post(url, { item: ref });
        if (ta) { ta.value = res.text; ta.dispatchEvent(new Event("input")); ta.classList.add("flash"); setTimeout(() => ta.classList.remove("flash"), 900); }
        const m = $("[data-method]", row); if (m) m.textContent = T("machine_translation", res.engine);
        toast(T("new_translation_from", res.engine));
      } catch (err) { toast(err.message, "error"); }
      finally { btn.disabled = false; btn.textContent = label; }
    }));
  }

  // original <-> translation: hovering either side highlights the other; clicking a box opens its item
  function initLinked() {
    $$(".box[data-ref]").forEach(box => {
      const ref = box.dataset.ref;
      box.addEventListener("mouseenter", () => { const r = document.getElementById(ref); if (r) r.classList.add("hl"); });
      box.addEventListener("mouseleave", () => { const r = document.getElementById(ref); if (r) r.classList.remove("hl"); });
      box.addEventListener("click", () => {
        const row = document.getElementById(ref); if (!row) return;
        const ws = $(".ws-items"); if (row.offsetParent === null && ws) setFilter("all");
        focusRow(row, true);
        const ta = $("textarea", row); if (ta) ta.focus({ preventScroll: true });
      });
    });
    $$(".item[data-ref]").forEach(row => {
      const boxes = () => $$(`.box[data-ref="${row.id}"]`);
      row.addEventListener("mouseenter", () => boxes().forEach(b => b.classList.add("hl")));
      row.addEventListener("mouseleave", () => { if (!row.classList.contains("current")) boxes().forEach(b => b.classList.remove("hl")); });
    });
  }

  function setFilter(mode) {
    const ws = $(".ws-items"); if (!ws) return;
    ws.dataset.filter = mode;
    $$("[data-filter-btn]", ws).forEach(b => b.setAttribute("aria-pressed", b.dataset.filterBtn === mode));
    $$(".item.just-resolved", ws).forEach(r => r.classList.remove("just-resolved"));
  }
  function initFilter() {
    $$("[data-filter-btn]").forEach(b => b.addEventListener("click", () => setFilter(b.dataset.filterBtn)));
  }

  // review dock: step through highlighted items with J / K, confirm with V
  const flaggedRows = () => $$(".item.row-flagged[id]");
  function focusRow(row, scroll = true) {
    $$(".item.current").forEach(r => r.classList.remove("current"));
    $$(".box.hl").forEach(x => x.classList.remove("hl"));
    if (!row) return;
    row.classList.add("current");
    const boxes = $$(`.box[data-ref="${row.id}"]`);
    boxes.forEach(x => x.classList.add("hl"));
    if (scroll) row.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "center" });
    // bring the matching place on the original into view inside its own scroll box
    const box = boxes[0], pane = box && box.closest(".pane");
    if (pane) {
      const b = box.getBoundingClientRect(), p = pane.getBoundingClientRect();
      if (b.top < p.top + 20 || b.bottom > p.bottom - 20) pane.scrollBy({ top: b.top - p.top - p.height / 3, behavior: reduced ? "auto" : "smooth" });
    }
  }
  function step(dir) {
    const rows = flaggedRows();
    if (!rows.length) { toast(T("nothing_left")); return; }
    const current = $(".item.current");
    let i = current ? rows.indexOf(current) : -1;
    if (i < 0) i = dir > 0 ? -1 : 0;
    focusRow(rows[(i + dir + rows.length) % rows.length]);
  }
  function verifyCurrent() {
    const row = $(".item.current.row-flagged") || flaggedRows()[0];
    if (!row) return;
    focusRow(row);
    const cb = $("input[type=checkbox][name^=verify-]", row);
    if (cb && !cb.checked) { cb.checked = true; cb.dispatchEvent(new Event("change")); }
    setTimeout(() => step(1), 350);
  }
  function editCurrent() {
    const row = $(".item.current") || flaggedRows()[0];
    if (!row) return;
    focusRow(row);
    const ta = $("textarea", row); if (ta) { ta.focus({ preventScroll: true }); ta.select(); }
  }
  function updateDock(count, gate) {
    $$("[data-dock-count], [data-dock-count-mirror], [data-tab-count]").forEach(el => { el.textContent = count; });
    const tc = $("[data-tab-count]"); if (tc) tc.hidden = count === 0;
    const label = $("[data-dock-label]"); if (label) label.textContent = count === 1 ? T("left_one") : T("left_many");
    const meter = $(".checked-meter"); if (meter) { const total = +meter.dataset.total || 1; $("i", meter).style.width = Math.round(100 * (1 - count / total)) + "%"; }
    const ready = count === 0 && !gate.length;
    const dock = $("#dock"); if (dock) dock.classList.toggle("all-done", ready);
    $$("[data-gated]").forEach(b => { b.disabled = gate.length > 0; });
    $$("[data-gate-note]").forEach(n => { n.hidden = !gate.length; });
    if (ready && dock && !dock.dataset.celebrated) { dock.dataset.celebrated = "1"; toast(T("all_checked")); }
  }
  function initDock() {
    const dock = $("#dock");
    if (!dock) return;
    document.body.classList.add("has-dock");
    // toasts sit just above the dock (CSS reads --dock-h); its height changes as it wraps or switches to "all done"
    const setH = () => root.style.setProperty("--dock-h", dock.offsetHeight + "px");
    setH(); if (window.ResizeObserver) new ResizeObserver(setH).observe(dock);
    $$("[data-dock]", dock).forEach(b => b.addEventListener("click", () =>
      ({ next: () => step(1), prev: () => step(-1), verify: verifyCurrent, edit: editCurrent })[b.dataset.dock]()));
    $$("[data-dock-action]", dock).forEach(b => b.addEventListener("click", () => {
      const real = $(`[data-action="${b.dataset.dockAction}"]`); if (real) real.click();
    }));
    const n = +$("[data-dock-count]", dock).textContent;
    dock.classList.toggle("all-done", n === 0 && !$("[data-gate-note]"));
  }

  // zoom the original; Ctrl + scroll works too
  function initZoom() {
    $$("[data-zoom-scope]").forEach(scope => {
      const pane = $(".pane", scope), out = $("output", scope), inner = pane && pane.firstElementChild;
      if (!inner) return;
      let level = 1;
      const apply = () => { inner.style.width = (level * 100) + "%"; out.textContent = Math.round(level * 100) + "%"; scope.classList.toggle("zoomed", level > 1); };
      $$("[data-zoom]", scope).forEach(b => b.addEventListener("click", () => { level = Math.min(3, Math.max(1, level + 0.5 * +b.dataset.zoom)); apply(); }));
      pane.addEventListener("wheel", e => { if (!e.ctrlKey) return; e.preventDefault(); level = Math.min(3, Math.max(1, level - e.deltaY * 0.002)); apply(); }, { passive: false });
    });
  }

  /* ------------------------------------------------------------ live updates (Server-Sent Events) */
  function initLive() {
    const url = document.body.dataset.stream;
    if (!url || !window.EventSource) return;
    const start = document.body.dataset.status;
    const es = new EventSource(url);
    es.addEventListener("status", e => {
      const d = JSON.parse(e.data);
      const bar = $("#meter"); if (bar) bar.style.width = d.progress + "%";
      const pb = $("[role=progressbar]"); if (pb) pb.setAttribute("aria-valuenow", d.progress);
      const st = $("#stage"); if (st) st.textContent = d.stage || T("waiting_worker");
      if (d.status !== start) { es.close(); location.reload(); }
    });
    es.addEventListener("audit", e => {
      const d = JSON.parse(e.data);
      if (d.action === "downloaded" || d.action === "edited") return;
      if (d.actor === document.body.dataset.user) return;   // our own actions reload the page anyway
      es.close();
      setTimeout(() => location.reload(), 900);
    });
  }

  /* ------------------------------------------------------------ keyboard shortcuts */
  function initShortcuts() {
    const help = $("#shortcuts");
    addEventListener("keydown", e => {
      const a = document.activeElement;
      const typing = /input|textarea|select/i.test(a.tagName) || a.isContentEditable || $("dialog[open]");
      if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key.toLowerCase();
      if (k === "?" && help) { help.showModal(); e.preventDefault(); return; }
      const tabs = $("[data-tabs]");
      if (tabs && tabs.showTab && /^[123]$/.test(k) && $("[data-key]", tabs)) { tabs.showTab(k); e.preventDefault(); return; }
      if ($("#dock") && !$("#panel-check[hidden]")) {
        if (k === "j") { step(1); e.preventDefault(); }
        else if (k === "k") { step(-1); e.preventDefault(); }
        else if (k === "v") { verifyCurrent(); e.preventDefault(); }
        else if (k === "e") { editCurrent(); e.preventDefault(); }
      }
      if (k === "t") toggleTheme();
    });
  }

  /* ------------------------------------------------------------ boot */
  document.addEventListener("DOMContentLoaded", () => {
    paintPaper();
    const tb = $("#theme-btn"); if (tb) tb.addEventListener("click", toggleTheme);
    initSeal(); initPalette(); initTabs(); initDialogs(); initMenus(); initSmall(); initUpload();
    initAutosave(); autosize(); initRetranslate(); initLinked(); initFilter(); initDock(); initZoom();
    initLive(); initShortcuts(); initSubmitOnce();
    const msgs = $("#dj-messages");
    if (msgs) JSON.parse(msgs.textContent).forEach(m => toast(m.text, m.level));
  });
  window.DocLingo = { toast, rosetteSVG };
})();
