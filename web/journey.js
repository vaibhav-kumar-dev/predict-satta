"use strict";
// Views of Engine 6 (prediction analysis, what it learned) and the Journey tab (all engines together).
// Helpers ($, esc, pct, jd, pv, ...) and `state` come from app.js.

const KINDS = ["engine6", "engine5", "pattern", "main"];                       // newest first, everywhere
const KIND_COLOR = { engine6: "--viz-1", engine5: "--viz-2", pattern: "--viz-3", main: "--viz-4" };
const KIND_SHORT = { engine6: "Engine 6", engine5: "Engine 5", pattern: "Pattern", main: "4.0" };
const times = (x) => (x == null ? "–" : `${x.toFixed(2)}×`);
const swatch = (k) => `<i class="key" style="background:var(${KIND_COLOR[k]})"></i>`;

// ---------------------------------------------------------------- engine 6: today
function crowdIntro(d) {
  const c = d.compare_all;
  if (!c) return "";
  const find = (key, name) => ((d.themes.find((t) => t.key === key) || {}).rows || []).find((r) => r.name === name);
  const follow = find("follow", "X ke baad doosre market me aaya, 1-30 din pehle"), crowd = find("crowd", "formule: kal isi market");
  const row = (k, name) => `<tr><td>${name}</td><td class="num">${pct(c.engine40[k])}</td><td class="num"><b>${pct(c.pattern[k])}</b></td></tr>`;
  return `<div class="card"><h2>⬆⬆⬆ Engine ${esc(d.engine)}: bheed ke ulta</h2>
    <p>5 saal ke data me ek hi pakki aadat mili: <b>result un numbers se bachta hai jo log chart dekh kar nikaalte hain.</b> Engine 6 wahi number upar rakhta hai jin par bheed nahi hai.</p>
    <ul class="steps">
      ${follow ? `<li>Kal ke number X ke baad pichle 30 din me doosre market me jo number aaya tha, use ${follow.expected.toFixed(0)} baar aana chahiye tha; aaya sirf <b>${follow.came.toFixed(0)} baar</b>.</li>` : ""}
      ${crowd ? `<li>X par log-formule (palti, cut, 100-X, X+1 ...) laga kar bane number <b>${times(crowd.ratio)}</b> hi aate hain (random 1.00×). Jitne zyada formule ek number par, utna kam.</li>` : ""}
    </ul>
    <div class="table-wrap"><table><thead><tr><th>Same ${c.n.toLocaleString("en-IN")} result (2021–26, bina future dekhe)</th><th class="num">Engine 4.0</th><th class="num">Engine 6</th></tr></thead>
      <tbody>${row("top10", "Jodi Top-10 (random 10%)")}${row("andar5", "Andar top-5 (random 50%)")}${row("bahar5", "Bahar top-5 (random 50%)")}</tbody></table></div>
    <p class="muted small">Baaki engines par koi asar nahi: apni locked predictions, apna HIT/MISS record, apni files (data/engine6/). Patterns ka saboot: "Learning" tab. Sab engine ek saath: "Journey" tab.</p></div>`;
}

const reasons = (c) => `${c.up.map(esc).join("; ") || "–"}${c.down.length ? `<br><span class="muted">neeche: ${c.down.map(esc).join("; ")}</span>` : ""}`;

function e6Report(m) {
  const r = m.report;
  if (!r) return "";
  const n2 = (v) => `<b class="mono">${jd(v)}</b>`;
  const rows = (list) => list.map((c) => `<tr><td class="num">${c.rank}</td><td class="num">${n2(c.number)}</td><td class="num">${c.prob.toFixed(2)}%</td><td class="small">${reasons(c)}</td></tr>`).join("");
  const table = (list) => `<div class="table-wrap"><table><thead><tr><th class="num">Rank</th><th class="num">Number</th><th class="num">Asli chance</th><th>Kis wajah se</th></tr></thead><tbody>${rows(list)}</tbody></table></div>`;
  return `<div class="card"><h2>ENGINE 6 ANALYSIS: ${esc(m.name)} ${esc(r.date)} ${m.next ? "" : DRAFT_PILL}</h2>
    <p class="row">Chart ke khaas number (X): ${r.keys.map((k) => `<span class="pill">${esc(k.label)} <b>${jd(k.value)}</b></span>`).join(" ")}</p>
    <h3>🔥 Sabse upar: ${n2(r.strongest.number)}</h3><p>${esc(r.strongest.why)}</p>
    <h3>Top-10 aur unki wajah</h3>${table(r.top.slice(0, 10))}
    <details><summary>Rank 11 se 25 dekho</summary>${table(r.top.slice(10))}</details>
    <h3>🚫 Inse bacho: 10 number jin par sabse zyada bheed hai</h3>
    <p class="muted small">Test me aise number sirf ${r.avoid_rate.toFixed(2)}% baar aaye (random 1%).</p>
    <div class="table-wrap"><table><thead><tr><th class="num">Number</th><th>Chart me kya dikhta hai</th><th>Engine ne kyun neeche rakha</th></tr></thead>
      <tbody>${r.avoid.map((c) => `<tr><td class="num">${n2(c.number)}</td><td class="small">${c.facts.map(esc).join("<br>") || "–"}</td><td class="small">${c.down.map(esc).join("; ") || "–"}</td></tr>`).join("")}</tbody></table></div>
    <p class="muted small">"Asli chance" = 5 saal ke test me is rank wale number kitni baar aaye. "chance x1.30" = us baat ne number ka chance 1.30 guna kiya.</p>
    <h3>⚠️ Dhyan rakho</h3><p>${esc(r.uncertainty)}</p></div>`;
}

// ------------------------------------------------------------- engine 6: learning
function renderCrowd() {
  const d = state.dash, m = cur(), s = d.settings, cal = d.calibration;
  const cmp = Object.values(d.markets).filter((x) => x.ready).map((x) => `<tr><td><b>${esc(x.name)}</b></td>
      <td class="num">${pct(x.compare.engine40.top10)}</td><td class="num"><b>${pct(x.compare.pattern.top10)}</b></td>
      <td class="num">${pct((x.coverage.jodi.find((r) => r.n === 25) || {}).tested)}</td>
      <td class="num">${pct(x.compare.pattern.andar5)}</td><td class="num">${pct(x.compare.pattern.bahar5)}</td></tr>`).join("");
  const dc = m && m.decision;
  $("#tab-learning").innerHTML = `
    <div class="card"><h2>Engine 6 kaise sochta hai</h2>
      <ol class="steps">
        <li><b>X = chart ka khaas number:</b> isi market ka kal ka number, aakhri result, usse pehle wala.</li>
        <li><b>Har number ke liye ${s.patterns} sawaal:</b> X ke baad pehle aa chuka? chart me X ke upar ya bagal me tha? kitne log-formule isi par ishara karte hain? haal me kitni baar aaya? kitne din se nahi aaya? palti/cut parivar?</li>
        <li><b>Har sawaal ka weight data se:</b> ${s.learned_from.toLocaleString("en-IN")} results ek-ek karke dekhe; pehle prediction, phir result, phir weight me sudhaar. Purane result ki prediction me aage ka data kabhi nahi lagta.</li>
        <li><b>Andar/Bahar</b> inhi 100 numbers ke jod se bante hain (alag digit model se yeh behtar nikla).</li>
      </ol></div>
    <div class="card"><h2>List me jitna upar, utna zyada chance</h2>
      <p class="muted">${cal.draws.toLocaleString("en-IN")} results ka test: asli number Engine 6 ki list ke kis hisse me nikla. List bekaar hoti to har hissa 10% hota.</p>
      <div id="rankChart" class="viz-root"></div>
      <details><summary>Table me dekho</summary><div class="table-wrap"><table><thead><tr><th>Rank</th><th class="num">Asli number yahan nikla</th></tr></thead>
        <tbody>${cal.tens.map((v, i) => `<tr><td>${i * 10 + 1}–${i * 10 + 10}</td><td class="num">${pct(v)}</td></tr>`).join("")}</tbody></table></div></details>
      <h3>Saal ke hisaab se</h3>
      <div class="table-wrap"><table><thead><tr><th>Saal</th><th class="num">Results</th><th class="num">Top-10 (random 10%)</th><th class="num">Top-25 (random 25%)</th></tr></thead>
        <tbody>${cal.years.map((y) => `<tr><td>${y.year}</td><td class="num">${y.n}</td><td class="num"><b>${pct(y.top10)}</b></td><td class="num">${pct(y.top25)}</td></tr>`).join("")}</tbody></table></div></div>
    <div class="card"><h2>Har market me</h2>
      <div class="table-wrap"><table><thead><tr><th>Market</th><th class="num">4.0 Top-10</th><th class="num">E6 Top-10</th><th class="num">E6 Top-25</th><th class="num">E6 Andar-5</th><th class="num">E6 Bahar-5</th></tr></thead><tbody>${cmp}</tbody></table></div>
      ${dc ? `<p class="muted small">${esc(m.name)}: ${esc(dc.verdict)} (${esc(dc.level)}), pichle ${dc.prob_days} din me Top-10 ${pct(dc.prob)}, poore ${dc.all_n} din ${pct(dc.all_rate)} ${pv(dc.p_value)}.</p>` : ""}</div>
    <div class="card"><h2>Kya mila: kaunse number kam ya zyada aate hain</h2>
      <p class="muted">1.00× = random jitna. X = isi market ka kal ka number. "Umeed" = random hota to kitni baar aata.</p>
      ${d.themes.map((t) => `<h3>${esc(t.label)}</h3><div class="table-wrap"><table>
        <thead><tr><th>Kaise number</th><th class="num">Aaye</th><th class="num">Umeed</th><th class="num">Kitna guna</th><th class="num">Pichle saal</th></tr></thead>
        <tbody>${t.rows.map((r) => `<tr><td>${esc(r.name)}</td><td class="num">${r.came.toFixed(0)}</td><td class="num">${r.expected.toFixed(0)}</td><td class="num"><b>${times(r.ratio)}</b></td><td class="num">${times(r.ratio_new)}</td></tr>`).join("")}</tbody></table></div>`).join("")}</div>
    ${upgradeLog(d)}`;
  columnChart($("#rankChart"), cal.tens.map((v, i) => ({ name: `Rank ${i * 10 + 1}–${i * 10 + 10}`, tick: i * 10 + 10, value: v,
    tip: [{ color: "--viz-1", value: pct(v), label: "baar asli number yahan nikla" }, { value: "10.0%", label: "random" }] })),
  { label: "Engine 6 ki list me rank ke hisaab se asli number kitni baar nikla", max: 0.2, step: 0.05, ref: 0.1, refLabel: "random 10%", color: "--viz-1",
    xTitle: "list me rank (10 = sabse upar ke 10)" });
}

// ------------------------------------------------------------------- journey
const SHOW_DAYS = 40;

function journeyNext(j) {
  const kinds = KINDS.filter((k) => j.engines.some((e) => e.kind === k));
  const list = (k, l, common) => `<div class="next-row"><div class="small">${swatch(k)}<b>${KIND_SHORT[k]}</b>
      ${l.state === "locked" ? '<span class="pill good">LOCKED</span>' : '<span class="pill warn">KACCHI</span>'}</div>
    <div class="nums mono">${l.top10.map((v) => `<span class="${common.has(v) ? "both" : ""}">${jd(v)}</span>`).join("")}</div>
    <div class="muted small">Andar <b>${l.andar.join(" ")}</b> · Bahar <b>${l.bahar.join(" ")}</b></div></div>`;
  const box = (n) => {
    const common = new Set(n.common.map(([v]) => v)), later = kinds.filter((k) => !n.lists[k]);
    return `<div class="box"><div class="row" style="justify-content:space-between"><h3>${esc(n.name)} · ${esc(dayName(n.date))}</h3><span class="muted small" data-until="${esc(n.result_time)}"></span></div>
      ${kinds.filter((k) => n.lists[k]).map((k) => list(k, n.lists[k], common)).join("")}
      ${later.length ? `<div class="next-row small">${later.map((k) => `<span class="nowrap">${swatch(k)}${KIND_SHORT[k]}</span>`).join(" &nbsp; ")}
        <div class="muted">${n.waiting_for.length ? `${esc(n.waiting_for.join(", "))} ke result ke baad lock hogi` : "jaldi lock hogi"}</div></div>` : ""}
      ${n.common.length ? `<div class="next-row small">3 ya zyada engine me common: ${n.common.map(([v, ks]) => `<b class="mono">${jd(v)}</b> <span class="muted">(${ks.length})</span>`).join(" · ")}</div>` : ""}</div>`;
  };
  return `<div class="card"><h2>Aage ke predictions: sab engine ek saath</h2>
    <p class="muted small">LOCKED = result se pehle band, ab badlegi nahi. KACCHI = Engine 6 ki abhi tak ki list; beech ke result aane par badal sakti hai, record me nahi gini jaati.</p>
    <div class="next-grid">${j.next.map(box).join("")}</div>
    <p class="muted small">Common hone se chance khaas nahi badhta: test me chaaron engine wala number ${pct(j.common_test.all4, 2)} baar aaya, Engine 6 ka number jo Engine 5 me nahi tha ${pct(j.common_test.six_not_five, 2)}, random ${pct(j.common_test.random, 0)}.</p></div>`;
}

function journeyRecord(j) {
  const cell = (hits, n) => (n ? `<b>${pct(hits / n)}</b> <small class="muted">${hits}/${n}</small>` : '<span class="muted">abhi shuru</span>');
  const by = Object.fromEntries(j.engines.map((e) => [e.kind, e]));
  const kinds = KINDS.filter((k) => by[k]);
  const test6 = j.days.filter((d) => d.by.engine6 && d.by.engine6.test).map((d) => d.by.engine6);
  const live = kinds.map((k) => { const e = by[k], l = e.live; return `<tr><td class="nowrap">${swatch(k)}<b>${esc(e.name)}</b><br><small class="muted">${e.since ? `${esc(dayName(e.since))} se` : "abhi shuru"}</small></td>
      <td class="num">${cell(l.top10, l.n)}</td><td class="num">${cell(l.top25, l.n)}</td><td class="num">${cell(l.andar5, l.n)}</td><td class="num">${cell(l.bahar5, l.n)}</td><td class="num">${l.rank ?? "–"}</td></tr>`; }).join("");
  const c = (f) => test6.filter(f).length;
  const testRow = test6.length ? `<tr><td>Engine 6 ka <b>test</b>, inhi dino par<br><small class="muted">live nahi: tab yeh engine bana nahi tha</small></td>
      <td class="num">${cell(c((r) => r.rank <= 10), test6.length)}</td><td class="num">${cell(c((r) => r.rank <= 25), test6.length)}</td><td class="num">${cell(c((r) => r.andar), test6.length)}</td>
      <td class="num">${cell(c((r) => r.bahar), test6.length)}</td><td class="num">${(test6.reduce((a, r) => a + r.rank, 0) / test6.length).toFixed(1)}</td></tr>` : "";
  return `<div class="card"><h2>Safar: engine kitna sudhra</h2>
      <p class="muted">5 saal ke test me Top-10 me asli number kitni baar aaya. Har result ki prediction sirf usse pehle ke data se bani.</p>
      <div id="engineBars" class="viz-root"></div>
      <div class="table-wrap"><table><thead><tr><th>Engine aur uski nayi soch</th><th class="num">Top-10</th><th class="num">Top-25</th><th class="num">Andar-5</th><th class="num">Bahar-5</th></tr></thead>
        <tbody>${kinds.map((k) => `<tr><td class="idea"><b>${esc(by[k].name)}</b><br><small class="muted">${esc(by[k].idea)}</small></td>${["top10", "top25", "andar5", "bahar5"].map((q) => `<td class="num">${pct((by[k].tested || {})[q])}</td>`).join("")}</tr>`).join("")}
        <tr class="muted"><td>Random (bina engine ke)</td><td class="num">10%</td><td class="num">25%</td><td class="num">50%</td><td class="num">50%</td></tr></tbody></table></div></div>
    <div class="card"><h2>Live record: result se pehle lock hui predictions</h2>
      <div class="table-wrap"><table><thead><tr><th>Engine</th><th class="num">Top-10</th><th class="num">Top-25</th><th class="num">Andar top-5</th><th class="num">Bahar top-5</th><th class="num">Ausat rank</th></tr></thead>
        <tbody>${live}${testRow}<tr class="muted"><td>Random</td><td class="num">10%</td><td class="num">25%</td><td class="num">50%</td><td class="num">50%</td><td class="num">50.5</td></tr></tbody></table></div>
      <h3>Live Top-10 HIT, shuru se us din tak</h3>
      <div class="legend" id="trendLegend"></div><div id="trend" class="viz-root"></div>
      <details><summary>Table me dekho</summary><div id="trendTable" class="table-wrap"></div></details></div>`;
}

// Share of Top-10 hits of every engine's own locked predictions up to each day (from its 30th on).
function trendData(j) {
  const days = [...new Set(j.days.map((d) => d.date))].sort();
  const series = KINDS.map((k) => {
    let n = 0, hits = 0;
    const byDay = {};
    j.days.slice().reverse().forEach((d) => {
      const r = d.by[k];
      if (r && !r.test && !r.late) { n += 1; hits += r.rank <= 10 ? 1 : 0; }
      byDay[d.date] = n >= 30 ? hits / n : null;
    });
    return { kind: k, name: KIND_SHORT[k], color: KIND_COLOR[k], values: days.map((d) => byDay[d]) };
  }).filter((s) => s.values.some((v) => v != null));
  return { days, series };
}

function journeyDays(j) {
  const sel = state.journeyMarket || "all";
  const kinds = KINDS.filter((k) => j.engines.some((e) => e.kind === k));
  const all = j.days.filter((d) => sel === "all" || d.market === sel);
  const rows = state.journeyAll ? all : all.slice(0, SHOW_DAYS);
  const names = Object.fromEntries(j.next.map((n) => [n.market, n.name]));
  const cell = (r) => {
    if (!r) return '<td class="num muted">–</td>';
    const mark = r.rank <= 10 ? `<span class="pill good">HIT · ${r.rank}</span>` : `<span class="muted">MISS · ${r.rank}</span>`;
    return `<td class="num ${r.test ? "tested" : ""}">${mark}${r.late ? ' <small class="muted">late</small>' : ""}${r.test ? ' <small class="muted">test</small>' : ""}<br><small class="marks">A${tick(r.andar)} B${tick(r.bahar)}</small></td>`;
  };
  return `<div class="card"><h2>Din-ba-din: kisne kya bataya, kya aaya</h2>
    <p class="muted small">HIT = asli number Top-10 me tha; number = list me uska rank (100 me se). A/B = Andar/Bahar top-5. "test" = Engine 6 ka us din ka test (live record me nahi gina).</p>
    <div class="row"><select id="journeySel" aria-label="Market chuno"><option value="all">Saare markets</option>${Object.entries(names).map(([k, v]) => `<option value="${esc(k)}" ${k === sel ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></div>
    <div class="table-wrap"><table><thead><tr><th>Date</th><th>Market</th><th class="num">Result</th>${kinds.map((k) => `<th class="num">${KIND_SHORT[k]}</th>`).join("")}</tr></thead>
      <tbody>${rows.map((d) => `<tr><td class="nowrap">${esc(dayName(d.date))}</td><td>${esc(names[d.market] || d.market)}</td><td class="num"><b>${jd(d.actual)}</b></td>${kinds.map((k) => cell(d.by[k])).join("")}</tr>`).join("")}</tbody></table></div>
    ${all.length > rows.length ? `<button class="btn small-btn" id="journeyMore">Saare ${all.length} result dikhao</button>` : ""}</div>`;
}

function renderJourney() {
  const j = state.journey, box = $("#tab-journey");
  if (!j) { box.innerHTML = '<div class="card"><h2>Journey</h2><p class="muted">Journey ka data watcher ke agle round (10 min) me banega.</p></div>'; return; }
  box.innerHTML = journeyNext(j) + journeyRecord(j) + journeyDays(j) + `
    <div class="card"><h2>Galtiyan jo mili aur theek hui</h2>
      <div class="table-wrap"><table><thead><tr><th>Kab</th><th>Kya galat tha</th><th>Kyun hua</th><th>Kya theek kiya</th></tr></thead>
        <tbody>${j.mistakes.map((x) => `<tr><td class="nowrap">${esc(dayName(x.date))}</td><td class="small">${esc(x.what)}</td><td class="small">${esc(x.why)}</td><td class="small">${esc(x.fix)}</td></tr>`).join("")}</tbody></table></div></div>`;
  const by = Object.fromEntries(j.engines.map((e) => [e.kind, e]));
  barChart($("#engineBars"), KINDS.filter((k) => by[k] && by[k].tested).map((k) => ({ label: by[k].name, value: by[k].tested.top10, color: KIND_COLOR[k],
    tip: [{ color: KIND_COLOR[k], value: pct(by[k].tested.top10), label: "Top-10" }, { value: pct(by[k].tested.top25), label: "Top-25" }, { value: by[k].tested.n.toLocaleString("en-IN"), label: "result ka test" }] })),
  { label: "Har engine ki Top-10 me asli number kitni baar aaya (5 saal ka test)", max: 0.18, ref: 0.1, refLabel: "random 10%" });
  const { days, series } = trendData(j);
  if (series.length) {
    const top = Math.max(0.2, ...series.flatMap((s) => s.values.filter((v) => v != null)));
    $("#trendLegend").innerHTML = series.map((s) => `<span class="lg"><i class="stroke" style="background:var(${s.color})"></i>${esc(s.name)}</span>`).join("");
    trendChart($("#trend"), { label: "Live Top-10 HIT percentage, har engine", dates: days, series, max: Math.ceil(top * 20) / 20, step: 0.05, ref: 0.1, refLabel: "random 10%" });
    const weekly = days.map((d, i) => [d, i]).filter(([, i]) => (days.length - 1 - i) % 7 === 0).reverse();
    $("#trendTable").innerHTML = `<table><thead><tr><th>Date</th>${series.map((s) => `<th class="num">${esc(s.name)}</th>`).join("")}</tr></thead>
      <tbody>${weekly.map(([d, i]) => `<tr><td>${esc(dayName(d))}</td>${series.map((s) => `<td class="num">${pct(s.values[i])}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  } else {
    $("#trend").innerHTML = '<p class="muted">Chart ke liye abhi data kam hai.</p>';
  }
  $("#journeySel").addEventListener("change", (e) => { state.journeyMarket = e.target.value; renderJourney(); });
  if ($("#journeyMore")) $("#journeyMore").addEventListener("click", () => { state.journeyAll = true; renderJourney(); });
  tickCountdown();
}
