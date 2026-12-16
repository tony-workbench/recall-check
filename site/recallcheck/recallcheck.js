/* Recall Check page: capture, recognition boxes, confirmation, the four result states, correction and subscriptions. */
(function () {
  "use strict";
  const { el, fill, api, badge, drafts, evidenceList, missingList, envelopeFooter, showError, session } = DK;
  DK.header("recallcheck");
  DK.footer();

  const STATE_TEXT = { met: ["ok", "Met"], missing: ["warn", "Missing"], differs: ["info", "Differs"], near: ["warn", "Near: differs slightly"],
    manual_review: ["warn", "Manual review"], not_given: ["off", "Not given (optional)"] };
  const $ = (id) => document.getElementById(id);
  let recog = null;     // last recognition result
  let current = null;   // last check result
  let lastSample = "";

  function stateBadge(s) { const [tone, text] = STATE_TEXT[s] || ["info", s]; return el("span", { class: "badge " + tone }, text); }

  /* ---------- data source status: the offline demo states its snapshot time ---------- */
  async function loadSources() {
    try {
      const s = await api("GET", "/recalls/sources", null, "recall_sources_status");
      const live = s.live_enabled;
      $("snapshot").replaceChildren(
        el("strong", {}, live ? "Live mode. " : "Works offline. "),
        live ? "Official interfaces are queried directly." :
          "The notices are fictional copies. No live check is made, and none is shown as successful. ",
        el("ul", { class: "small" }, s.sources.map((x) => el("li", {}, x.title + ": " + x.state + ", copied " + (x.snapshot_at ? String(x.snapshot_at).slice(0, 10) : "unknown") +
          (x.publishable ? "" : " · background only, never used for alerts")))));
    } catch (e) { $("snapshot").textContent = "Data source status could not be loaded: " + e.message; }
  }

  /* ---------- first screen: evaluation numbers read from the evidence files, or "Pending evaluation" ---------- */
  const EVAL_TITLES = { "eval-200": "200-sample batch", "two-way": "Prompt only vs with rule checks", injections: "Injected faults and regression cases" };
  async function loadEvaluation() {
    const box = $("eval-lines");
    try {
      const ev = await api("GET", "/recalls/evaluation", null, "recall_evaluation_summary");
      box.replaceChildren(...Object.entries(ev.batches).map(([name, b]) => el("div", {},
        el("strong", {}, (EVAL_TITLES[name] || name) + ": "),
        b.state !== "measured" ? "Pending evaluation" :
          el("ul", { class: "small" }, b.lines.map((x) => el("li", {},
            (x.numerator == null ? "Pending evaluation" : x.numerator + " of " + x.denominator) + " · " + x.label))))));
    } catch (e) { box.textContent = "Pending evaluation"; }
  }

  /* ---------- capture ---------- */
  function b64(file) {
    return new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = bad; r.readAsDataURL(file); });
  }

  async function recognize(body, imageUrl) {
    const out = $("result");
    out.replaceChildren(el("p", { class: "muted" }, "Reading the label…"));
    try {
      if (!body.sample && !body.category) body.category = $("category").value;
      recog = await api("POST", "/recalls/recognize", body, "recognize_label");
      if (recog.data.category_suggestion) $("category").value = recog.data.category_suggestion;
      renderRecognition(recog, imageUrl);
      out.replaceChildren();
    } catch (e) { showError(out, e); }
  }

  for (const id of ["photo", "file"]) {
    $(id).addEventListener("change", async (ev) => {
      const f = ev.target.files[0]; if (!f) return;
      lastSample = "";
      const url = URL.createObjectURL(f);
      recognize({ image_base64: await b64(f), filename: f.name }, url);
    });
  }
  $("type-link").addEventListener("click", () => { $("typed-details").open = true; });
  $("samples").addEventListener("click", async (ev) => {
    const b = ev.target.closest("button[data-sample]"); if (!b) return;
    if (b.dataset.mode === "sample") return runSample(b.dataset.sample);
    lastSample = b.dataset.sample;
    const url = "/recallcheck/samples/" + b.dataset.sample + ".png";
    recognize({ sample: b.dataset.sample }, url);
  });

  /* ---------- recognition boxes over the image, editable values ---------- */
  function renderChars(f) {
    if (!f.chars.length) return el("span", { class: "muted" }, "nothing readable");
    return el("span", { class: "chars", "aria-label": "characters with confidence" }, f.chars.map((c) => c.low
      ? el("mark", { title: "low confidence " + Math.round(c.conf * 100) + "%" }, c.c)
      : el("span", { title: Math.round(c.conf * 100) + "%" }, c.c)));
  }

  // Each label goes level with the middle of its box; a label that would touch the one above moves down.
  function placeLabels(box, rail, pairs) {
    const place = () => {
      const top0 = box.getBoundingClientRect().top;
      let prev = -Infinity;
      const order = pairs.slice().sort((a, b) => a[0].getBoundingClientRect().top - b[0].getBoundingClientRect().top);
      for (const [frame, tag] of order) {
        const fr = frame.getBoundingClientRect();
        const y = Math.max(Math.round(fr.top - top0 + fr.height / 2 - tag.offsetHeight / 2), prev + 4, 0);
        tag.style.top = y + "px"; prev = y + tag.offsetHeight;
      }
      rail.style.height = Math.max(box.getBoundingClientRect().height, prev > 0 ? prev : 0) + "px";
    };
    const img = box.querySelector("img");
    if (img && !img.complete) img.addEventListener("load", place, { once: true });
    place();
    if (!placeLabels.bound) { placeLabels.bound = true; window.addEventListener("resize", () => placeLabels.current && placeLabels.current()); }
    placeLabels.current = place;
  }

  // Scroll to a new part only after the person has clicked or typed. A page opened from a link (?sample=, ?result=)
  // stays at its top: a scroll started on load is what showed a 2 px strip above the page on a Mac (the bounce at the edge).
  let userActed = false;
  for (const t of ["pointerdown", "keydown"]) document.addEventListener(t, () => { userActed = true; }, { capture: true, once: true });
  function bringIntoView(id) { if (userActed) $(id).scrollIntoView({ behavior: "smooth" }); }

  function renderRecognition(r, imageUrl) {
    $("recog").classList.remove("hidden");
    $("recog-label").textContent = r.data.recognition_label + " Original image kept privately as " + r.data.image_ref + ".";
    const [W, H] = r.data.image_size;
    const box = $("imgbox"), rail = $("imgrail");
    rail.replaceChildren();
    if (!imageUrl) box.replaceChildren(el("p", { class: "muted small" }, "The photo was not carried over; check each value below."));
    else box.replaceChildren(el("img", { src: imageUrl, alt: r.data.title || "label image" }));
    const pairs = [];
    for (const f of Object.values(r.data.fields)) {
      if (!imageUrl) break;
      const b = f.box; const low = f.low_confidence_chars.length || f.status === "unreadable";
      const frame = el("div", { class: "box" + (low ? " low" : ""), style: `left:${100 * b.x / W}%;top:${100 * b.y / H}%;width:${100 * b.w / W}%;height:${100 * b.h / H}%` });
      const tag = el("li", { class: low ? "low" : "" }, f.label + (f.status === "unreadable" ? " (unreadable)" : low ? " (check)" : ""));
      box.append(frame); rail.append(tag); pairs.push([frame, tag]);
    }
    placeLabels(box, rail, pairs);
    const holder = $("fields");
    holder.replaceChildren();
    for (const f of Object.values(r.data.fields)) {
      const input = el("input", { type: "text", id: "f-" + f.field, name: f.field, value: f.value, "aria-describedby": "fh-" + f.field });
      const help = el("div", { id: "fh-" + f.field, class: "small" });
      if (f.status === "unreadable" || !f.value) help.append(el("span", { class: "badge warn" }, "Unreadable"), " Retake this area or type the value.");
      else if (f.low_confidence_chars.length) help.append(el("span", { class: "badge warn" }, "Low confidence"),
        " Characters at position " + f.low_confidence_chars.map((i) => i + 1).join(", ") + " may be look-alikes (O/0, I/1, S/5, B/8).");
      else help.append(el("span", { class: "badge ok" }, "Read"), " All characters read with high confidence.");
      const row = el("div", { class: "field-row" }, el("label", { for: "f-" + f.field }, f.label), input,
        el("div", { class: "small" }, "As read: ", renderChars(f)), help);
      if (f.suggestion) row.append(el("button", { type: "button", class: "secondary", onclick: () => { input.value = f.suggestion; } }, "Use " + f.suggestion));
      if ((f.status === "unreadable" || !f.value) && lastSample && ["missing-number", "coffee-machine"].includes(lastSample)) {
        row.append(el("button", { type: "button", class: "secondary", onclick: () => retake(lastSample + "-retake", f.field) }, "Retake this area (sample)"));
      }
      holder.append(row);
    }
    if (!Object.keys(r.data.fields).length) {
      holder.append(el("div", { class: "notice warn" }, "Nothing could be read from this photo (" + (r.data.recognition_label || "unreadable") +
        "). Retake it, or type the values below."));
      $("typed-details").open = true;
    }
    $("confirmed").checked = false; $("check-btn").disabled = true;
    bringIntoView("recog");
  }

  async function retake(sample, field) {
    const r = await api("POST", "/recalls/recognize", { sample }, "recognize_label");
    const f = r.data.fields[field];
    if (f && f.value) {
      $("f-" + field).value = f.value;
      $("fh-" + field).replaceChildren(el("span", { class: "badge ok" }, "Retaken"), " Read as ", renderChars(f), ". Check it, then confirm.");
      recog.data.fields[field] = Object.assign({}, f, { retake_ref: r.data.image_ref });
    }
  }

  function imageRef(ref) { return /^blob_/.test(ref || "") ? ref : null; }

  $("confirmed").addEventListener("change", (e) => { $("check-btn").disabled = !e.target.checked; });
  $("confirm-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    if (!$("confirmed").checked) return;
    const ids = {};
    for (const f of Object.values(recog.data.fields)) {
      const v = $("f-" + f.field).value.trim(); if (!v) continue;
      ids[f.field] = { value: v, source: "recognized", confirmed: true, image_ref: imageRef(f.retake_ref || recog.data.image_ref), low_confidence_chars: f.low_confidence_chars };
    }
    check(ids, recog.data.recognized_text, !!lastSample);
  });

  const typed = $("typed-form");
  drafts.bind("recallcheck-typed", typed);
  typed.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const ids = {};
    for (const f of typed.elements) if (f.name && f.value.trim()) ids[f.name] = f.value.trim();
    if ($("category").value === "vehicle" && ids.brand) { ids.make = ids.brand; delete ids.brand; }
    check(ids, "");
  });

  /* ---------- the check and the four result states ---------- */
  const params = new URLSearchParams(location.search);
  async function check(identifiers, labelText, demo) {
    const out = $("result");
    out.replaceChildren(el("p", { class: "muted" }, "Checking the sources…"));
    const body = { category: $("category").value, identifiers, label_text: labelText || "" };
    if (demo) body.demo = true;   // a bundled sample label: checked against the demo snapshot as of its own date
    if (params.get("handoff")) body.handoff_id = params.get("handoff");
    if (params.get("item_title")) body.handoff = { item_title: params.get("item_title") };
    try {
      current = await api("POST", "/recalls/check", body, "check_recalls");
      renderResult(current);
    } catch (e) { showError(out, e); }
  }

  async function runSample(name) {
    const out = $("result");
    out.replaceChildren(el("p", { class: "muted" }, "Running the sample…"));
    try {
      current = await api("POST", "/recalls/sample", { name }, "run_recall_sample");
      $("category").value = current.data.category;
      lastSample = name;
      const s = current.data.sample;
      renderRecognition({ data: { recognition_label: "Simulated recognition: text was embedded in this image.", image_ref: "sample", image_size: [320, 170],
        fields: s.fields, title: name } }, s.image);
      renderResult(current);
    } catch (e) { showError(out, e); }
  }

  // The first table of each kind gets an id, so the page check can find it and picture it (?focus=conditions, ?focus=batch-table).
  function scrollTable(label, table, id) {
    const box = el("div", { class: "table-scroll", role: "region", "aria-label": label, tabindex: "0" }, table);
    if (id && !document.getElementById(id)) box.id = id;
    return box;
  }

  function conditionTable(c) {
    return el("table", { class: "conditions" },
      el("thead", {}, el("tr", {}, ["Notice condition", "Label value", "Evidence", "Result"].map((h) => el("th", { scope: "col" }, h)))),
      el("tbody", {}, c.conditions.map((x) => el("tr", {},
        el("td", {}, x.notice_condition),
        el("td", {}, x.label_value || el("span", { class: "muted" }, "not given")),
        el("td", {}, x.quote ? el("span", { class: "quote small" }, "“" + x.quote + "”") : ""),
        el("td", {}, stateBadge(x.state), x.note ? el("div", { class: "small muted" }, x.note) : null)))));
  }

  function candidateCard(c) {
    return el("div", { class: "card" },
      el("div", { class: "row" }, el("strong", {}, c.notice_number), c.fictional_notice ? el("span", { class: "sim" }, "fictional notice") : null,
        el("span", { class: "badge " + (c.verdict === "matches" ? "bad" : c.verdict === "possible" ? "warn" : "info") }, c.verdict_text)),
      el("div", { class: "small" }, c.title),
      scrollTable("Notice conditions", conditionTable(c), "conditions"),
      c.remedy_quote ? el("div", { class: "remedy" }, el("div", { class: "small muted" }, "Remedy, quoted from the original notice:"), "“" + c.remedy_quote + "”") : null,
      c.background_note ? el("p", { class: "notice warn" }, c.background_note) : null,
      c.model_level_only ? el("p", { class: "notice warn" }, "This notice is model level. It does not prove your vehicle is involved. ",
        el("a", { href: c.vin_lookup, target: "_blank", rel: "noopener" }, "Check your VIN at NHTSA's official lookup"), ". This app does not check VINs.") : null,
      el("p", { class: "small" }, "Official entry: ", el("a", { href: c.official_link, target: "_blank", rel: "noopener" }, c.official_link_title),
        c.notice_url ? [" · notice page (fictional): ", el("span", { class: "muted" }, c.notice_url)] : null));
  }

  function renderResult(r) {
    const d = r.data;
    const kids = [];
    kids.push(el("div", { class: "row" }, badge(r.status, d.status_text), r.stale ? badge("stale") : null),
      el("p", { class: "answer" }, d.summary));
    for (const w of d.source_warnings || []) kids.push(el("p", { class: "notice warn" }, w.text,
      w.link ? [" ", el("a", { href: w.link, target: "_blank", rel: "noopener" }, "Open the official page")] : null));
    if (d.handoff && Object.keys(d.handoff.prefill || {}).length) {
      kids.push(el("div", { class: "notice info" }, el("strong", {}, "Suggested from your order (not checked yet): "),
        el("ul", { class: "small" }, Object.entries(d.handoff.prefill).map(([k, v]) => el("li", {}, k + ": " + v.value + " · " + v.why))),
        el("button", { type: "button", class: "secondary", onclick: () => {
          for (const [k, v] of Object.entries(d.handoff.prefill)) if (typed.elements[k] && !typed.elements[k].value) typed.elements[k].value = v.value;
          $("typed-details").open = true; $("typed-details").scrollIntoView({ behavior: "smooth" });
        } }, "Copy into the form to confirm")));
    }
    const miss = missingList(r.missing.filter((m) => m.blocking));
    if (miss) kids.push(miss);
    if (d.candidates.length) kids.push(el("h3", {}, "What the notice says, next to your label"), ...d.candidates.map(candidateCard));
    kids.push(el("details", {}, el("summary", {}, "Sources checked (" + d.sources_checked.length + ")"), el("p", { class: "small muted" }, d.snapshot_notice.replace(/^Demo: demo snapshot dated \S+\.\s*/, "")),
      d.sources_checked.length ? el("ul", { class: "small" }, d.sources_checked.map((s) => el("li", {},
        s.title + " · " + (s.live ? "live" : "offline fixture (fictional)") + " · snapshot " + s.snapshot_at + " · last update " + s.last_update +
        " · coverage: " + s.coverage + " · " + s.records_returned + " record(s) for the query",
        el("details", {}, el("summary", {}, "Query"), el("ul", {}, s.query.map((q) => el("li", { class: "muted" }, q))))))) : el("p", { class: "muted small" }, "None.")));
    if (d.sources_unchecked.length) {
      kids.push(el("div", { class: "notice bad" }, el("strong", {}, "Not checked: "),
        el("ul", {}, d.sources_unchecked.map((u) => el("li", {}, u.source + ": " + u.reason))),
        el("button", { type: "button", onclick: () => retry(r) }, "Retry the check")));
    }
    if (d.referrals.length) kids.push(el("p", { class: "small" }, "Official channels: ",
      d.referrals.flatMap((x, i) => [i ? " · " : null, el("a", { href: x.url, target: "_blank", rel: "noopener" }, x.title)])));
    kids.push(correctionForm(r));
    kids.push(el("details", {}, el("summary", {}, "Evidence (" + r.evidence.length + ")"), evidenceList(r.evidence)));
    kids.push(envelopeFooter(r));
    $("result").replaceChildren(el("div", { class: "panel" }, kids));
    renderSave(r);
    bringIntoView("result");
  }

  async function retry(r) {
    const payload = { category: r.data.category, identifiers: r.data.query.identifiers };
    if (r.data.demo_snapshot) payload.demo = true;   // a demo check stays a demo check
    try { current = await api("POST", "/recalls/check", payload, "check_recalls"); renderResult(current); } catch (e) { showError($("result"), e); }
  }

  /* ---------- correction: a new result; the old one is marked stale; the page shows what changed ---------- */
  function correctionForm(r) {
    const f = el("form", { class: "row" },
      el("label", { for: "corr-field" }, "Correct a value"),
      el("select", { id: "corr-field" }, ["lot", "model", "serial", "production_date", "brand", "product_name", "best_by", "model_year"].map((k) => el("option", { value: k }, k))),
      el("input", { type: "text", id: "corr-value", "aria-label": "corrected value" }), el("button", { type: "submit", class: "secondary" }, "Recheck"));
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const corrections = {}; corrections["identifiers." + $("corr-field").value] = $("corr-value").value.trim();
      try {
        const out = await api("POST", "/results/" + r.result_id + "/correct", { corrections });
        current = out.result;
        renderResult(current);
        $("result").prepend(el("div", { class: "notice info" }, el("strong", {}, "What changed: "), "status " + out.old_status + " → " + out.new_status +
          ". The earlier result " + out.replaced + " is now marked out of date.",
          el("ul", { class: "small" }, out.changes.filter((c) => !c.field.startsWith("label.")).slice(0, 8).map((c) =>
            el("li", {}, c.field + ": " + JSON.stringify(c.before) + " → " + JSON.stringify(c.after))))));
      } catch (e) { showError($("result"), e); }
    });
    return f;
  }

  /* ---------- results first; sign in only to save and get alerts ---------- */
  function renderSave(r) {
    const box = $("save");
    box.classList.remove("hidden");
    if (!session.signedIn) {
      box.replaceChildren(el("h2", { id: "save-h" }, "Save this item"),
        el("p", {}, "The result above is complete without signing in. Sign in to save this item, get a to-do and choose alerts."),
        el("button", { type: "button", onclick: () => { const h = (window.prompt("Choose a name for your account (no password needed):") || "").trim(); if (h) DK.signIn(h).then(() => location.reload()).catch((e) => showError(box, e)); } }, "Sign in to save"),
        shareBox(r));
      return;
    }
    const alerts = ["new_notice", "notice_update", "retraction"];
    const form = el("form", {},
      el("label", { for: "nick" }, "Name for this item"), el("input", { type: "text", id: "nick", value: r.data.title || "" }),
      el("fieldset", {}, el("legend", {}, "Alerts you want (only from sources fit for publishing)"),
        alerts.map((a) => el("label", { class: "row small" }, el("input", { type: "checkbox", name: "alert", value: a, checked: a !== "new_notice" }), a.replace("_", " ")))),
      el("button", { type: "submit" }, "Save item"));
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const chosen = [...form.querySelectorAll("input[name=alert]:checked")].map((x) => x.value);
      try {
        await api("POST", "/recalls/items", { category: r.data.category, identifiers: r.data.query.identifiers, nickname: $("nick").value, alerts: chosen, result_id: r.result_id }, "save_recall_item");
        loadItems();
      } catch (e) { showError(box, e); }
    });
    box.replaceChildren(el("h2", { id: "save-h" }, "Save this item and choose alerts"), form, shareBox(r), el("h3", {}, "Saved items"), el("div", { id: "items" }));
    loadItems();
  }

  /* a list to share: statuses and conditions only; serial numbers and VINs are left out */
  function shareText(r) {
    if (r.data.sample && r.data.sample.share_redacted) return r.data.sample.share_redacted;
    const lines = ["Recall Check: " + r.data.status_text];
    for (const c of r.data.candidates.slice(0, 3)) {
      lines.push("- " + c.notice_number + ": " + c.verdict_text);
      for (const x of c.conditions) if (x.field !== "serial" && x.field !== "vin") lines.push("  " + x.field_name + ": " + x.state);
    }
    lines.push(r.data.snapshot_notice);
    return lines.join("\n");
  }
  function shareBox(r) {
    const text = shareText(r);
    return el("details", {}, el("summary", {}, "Share a redacted list"), el("pre", { class: "small" }, text),
      el("button", { type: "button", class: "secondary", onclick: () => navigator.clipboard && navigator.clipboard.writeText(text) }, "Copy"));
  }

  async function loadItems() {
    const holder = $("items"); if (!holder) return;
    try {
      const { items, shared_with_me } = await api("GET", "/recalls/items", null, "list_recall_items");
      holder.replaceChildren(items.length ? el("ul", { class: "plain" }, items.map((it) => el("li", {},
        el("strong", {}, it.nickname), " · " + it.category + " · alerts: " + (it.alerts.length ? it.alerts.join(", ") : "none (unsubscribed)") +
        " · " + it.alert_history.length + " alert(s)",
        el("div", { class: "row" },
          el("button", { type: "button", class: "secondary", onclick: () => setAlerts(it.item_id, []) }, "Unsubscribe"),
          el("button", { type: "button", class: "secondary", onclick: () => setAlerts(it.item_id, ["notice_update", "retraction"]) }, "Alerts on"),
          el("button", { type: "button", class: "danger", onclick: () => delItem(it.item_id) }, "Delete item"))))) : el("p", { class: "muted small" }, "No saved items yet."));
      if ((shared_with_me || []).length) holder.append(el("h4", {}, "Shared with you by your household (read only)"),
        el("ul", { class: "plain" }, shared_with_me.map((it) => el("li", {}, el("strong", {}, it.nickname || "item"), " · " + it.category + " · ",
          el("a", { href: "/recallcheck/?result=" + it.from_result }, "result")))));
    } catch (e) { showError(holder, e); }
  }
  async function setAlerts(id, alerts) { await api("POST", "/recalls/alerts", { item_id: id, alerts }, "set_recall_alerts"); loadItems(); }
  async function delItem(id) {
    if (!window.confirm("Delete this item, its image, alerts and to-dos?")) return;
    await api("POST", "/recalls/items/delete", { item_id: id }, "delete_recall_item"); loadItems();
  }

  /* ---------- batch: many items, one result each; nothing saved unless asked ---------- */
  const BATCH_COLS = ["ref", "category", "brand", "model", "lot", "serial", "production_date", "product_name"];
  function parseBatch(text) {
    const items = [];
    for (const line of text.split(/\n/)) {
      if (!line.trim()) continue;
      const cells = line.split(",").map((c) => c.trim());
      const it = { identifiers: {} };
      cells.forEach((v, i) => {
        if (!v) return;
        const m = v.match(/^([a-z_]+)=(.*)$/);
        if (m) { it.identifiers[m[1] === "year" ? "model_year" : m[1]] = m[2].trim(); return; }
        const col = BATCH_COLS[i]; if (!col) return;
        if (col === "ref" || col === "category") it[col] = v; else it.identifiers[col] = v;
      });
      if (it.category === "vehicle" && it.identifiers.brand) { it.identifiers.make = it.identifiers.brand; delete it.identifiers.brand; }
      items.push(it);
    }
    return items;
  }
  async function runBatch(body) {
    const out = $("batch-out");
    if ($("batch-save").checked) body.save = true;
    out.replaceChildren(el("p", { class: "muted" }, "Checking…"));
    try {
      const b = await api("POST", "/recalls/batch", body, "check_recalls_batch");
      fill(out, el("p", { class: "small" }, b.note), b.demo ? el("p", { class: "sim small" }, "Fictional sample items, demo snapshot.") : null,
        scrollTable("Batch results", el("table", {}, el("thead", {}, el("tr", {}, ["Item", "Result", "Notices", "Still needed", "Saved"].map((h) => el("th", { scope: "col" }, h)))),
          el("tbody", {}, b.items.map((it) => el("tr", {},
            el("td", { class: "nowrap" }, it.ref, " ", el("span", { class: "small muted" }, "(" + it.category + ")")),
            el("td", {}, it.status === "input_error" ? "Not checked: " + it.error : it.status_text,
              (it.source_warnings || []).map((w) => el("div", { class: "small muted" }, w.text))),
            el("td", { class: "nowrap" }, (it.matched_notice_numbers || []).join(", ") || (it.candidates || []).map((c) => c.notice_number).join(", ") || "-"),
            el("td", {}, (it.missing || []).map((m) => m.ask || m.reason).join("; ") || "-"),
            el("td", {}, it.saved ? el("a", { href: "/recallcheck/?result=" + it.result_id }, "saved") : "no")))))));
      const tb = out.querySelector(".table-scroll"); if (tb && !document.getElementById("batch-table")) tb.id = "batch-table";
    } catch (e) { showError(out, e); }
  }
  $("batch-run").addEventListener("click", () => runBatch({ items: parseBatch($("batch-text").value) }));
  $("batch-sample").addEventListener("click", () => runBatch({ sample: true }));

  /* ---------- entry points: ?sample=missing-number, ?batch=sample, ?result=<id>, ?from=home, ?handoff=<id>, ?item_title= ---------- */
  (async function init() {
    await loadSources();
    loadEvaluation();
    const q = params;
    if (q.get("item_title")) {
      // an order's item title only pre-fills the product name; the user confirms it against the label
      if (!typed.elements.product_name.value) typed.elements.product_name.value = q.get("item_title").slice(0, 120);
      $("typed-details").open = true;
    }
    if (q.get("batch") === "sample") { $("batch-details").open = true; return runBatch({ sample: true }); }   // the sample batch, opened from a link
    if (q.get("sample") === "missing-number") return runSample("missing-number");
    if (["look-alike", "child-seat", "vehicle", "food", "coffee-machine"].includes(q.get("sample"))) {
      lastSample = q.get("sample");
      return recognize({ sample: lastSample }, "/recallcheck/samples/" + lastSample + ".png");
    }
    if (q.get("result")) {
      try { current = await api("GET", "/results/" + q.get("result")); renderResult(current); } catch (e) { showError($("result"), e); }
      return;
    }
    if (q.get("from") === "home") {
      let h = null;
      try { h = JSON.parse(sessionStorage.getItem("dk.handoff") || "null"); } catch (e) { h = null; }
      const boxes = (h && h.recognized && h.recognized.boxes) || [];
      if (boxes.length) {
        const fields = {};
        for (const b of boxes) {
          const chars = (b.chars || []).map((c, i) => ({ i, c: c.c, conf: c.conf, low: c.conf < 0.8 }));
          fields[b.field] = { field: b.field, label: b.label, value: b.text || "", chars, status: b.status || "read",
            low_confidence_chars: chars.filter((c) => c.low).map((c) => c.i), suggestion: null, box: b };
        }
        recog = { data: { recognition_label: (h.recognized.label || "") + " Carried over from the home page.", image_ref: "home page",
          image_size: [320, 170], title: h.filename || "label", fields, recognized_text: h.recognized.text || "" } };
        lastSample = "";
        renderRecognition(recog, null);
      } else if (h && h.text) {
        // pasted text: copy "Label: value" lines into the typed form; the user checks them before pressing Check
        const names = { "brand": "brand", "make": "brand", "product": "product_name", "model": "model", "serial number": "serial",
          "lot": "lot", "lot code": "lot", "production date": "production_date", "best by": "best_by", "upc": "upc", "model year": "model_year", "vin": "vin" };
        for (const line of h.text.split(/\n/)) {
          const m = line.match(/^\s*([A-Za-z ]+):\s*(.+)$/);
          const key = m && names[m[1].trim().toLowerCase()];
          if (key && typed.elements[key] && !typed.elements[key].value) typed.elements[key].value = m[2].trim();
        }
        $("typed-details").open = true;
      } else { $("typed-details").open = true; }
    }
  })();
})();
