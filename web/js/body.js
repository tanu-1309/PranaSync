// Home, "Your body at a glance": a drawn human figure with a beating heart and the blood's loop, the person's own readings grouped by the part of the body they are usually
// linked with, a short summary and the scores. Nothing here diagnoses: a colour says where a READING sits against its usual range, never that an organ is unwell.
// All drawing is SVG made here (no pictures from outside). The list of buttons is the accessible control; clicking the figure does the same thing.
import { h, s, clear, api, fmtDate } from "./ui.js";
import { view3d, CREDIT } from "./body3d.js";

const WORD = { outside: "Outside the usual range", watch: "Close to the edge", ok: "Within the usual range", info: "Shown, not compared with a range", none: "No readings yet" };
const SHORT = { outside: "Outside", watch: "Near the edge", ok: "Usual", info: "Shown", none: "No data" };
const RANK = { outside: 0, watch: 1, ok: 2, info: 3, none: 4 };
const FLAG = { outside: "outside", watch: "watch", within: "ok" };

// reading keys from the record (ref) and from uploaded documents (up), per part of the body; `area` is one of the three risk classes
const SYSTEMS = [
  { id: "heart", name: "Heart", ref: ["resting_hr", "ldl_cholesterol", "total_cholesterol", "triglycerides", "hdl_cholesterol"], up: ["resting_hr", "ldl", "total_chol", "triglycerides", "hdl"], area: "heart", about: "Heart rate and the blood fats that matter for the heart and its arteries." },
  { id: "vessels", name: "Blood vessels", ref: ["bp"], up: ["sbp", "dbp"], area: "blood_pressure", about: "The pressure of blood against the walls of your arteries as the heart pumps it round." },
  { id: "pancreas", name: "Blood sugar", ref: ["hba1c", "fasting_glucose"], up: ["hba1c", "fasting_glucose", "fasting_insulin"], area: "diabetes", about: "Sugar in the blood. The pancreas makes insulin, which moves sugar into the body’s cells." },
  { id: "blood", name: "Blood", ref: ["hemoglobin", "ferritin", "wbc", "platelets", "vitamin_b12", "sodium", "potassium"], up: [], about: "Red and white cells, iron stores, salts and vitamin B12 carried in the blood." },
  { id: "lungs", name: "Lungs", ref: ["spo2"], up: ["smoking"], about: "How much oxygen your blood carries after passing the lungs." },
  { id: "liver", name: "Liver", ref: ["alt", "ast"], up: [], about: "Two enzymes often used to keep an eye on the liver." },
  { id: "kidneys", name: "Kidneys", ref: ["creatinine", "egfr", "urine_albumin_creatinine"], up: ["egfr"], about: "How well the kidneys filter the blood." },
  { id: "thyroid", name: "Thyroid", ref: ["tsh"], up: ["tsh"], about: "The thyroid sets the pace of much of the body’s metabolism." },
  { id: "hormones", name: "Hormones and cycle", ref: ["cycle_length"], up: ["testosterone", "lh", "fsh", "lh_fsh_ratio"], about: "Reproductive hormones and cycle length." },
  { id: "brain", name: "Sleep", ref: ["sleep_hours"], up: ["sleep_hours"], about: "How long you sleep." },
  { id: "bones", name: "Bones", ref: ["vitamin_d"], up: ["vitamin_d"], about: "Vitamin D helps the body use calcium for bones." },
  { id: "movement", name: "Weight and movement", ref: ["bmi", "steps", "active_minutes"], up: ["bmi", "steps", "active_minutes", "exercise_sessions", "alcohol"], about: "Body mass index and how much you move." },
];

const short = (label) => label.replace(/ \([^)]*\)$/, "");                                 // the unit is already shown beside the value
const inText = (label) => (/^[A-Z][a-z]+( |$)/.test(label) ? label[0].toLowerCase() + label.slice(1) : label);   // HbA1c, LDL and HDL keep their capitals

// the readings of one part of the body: the record's compared values first, then values from uploaded documents that the record does not already have
function readings(sys, p, risk) {
  const out = (p.reference?.items || []).filter((i) => sys.ref.includes(i.key)).map((i) => ({
    label: short(i.label), value: `${i.value_text ?? i.value}${i.unit ? ` ${i.unit}` : ""}`, status: FLAG[i.flag] || "info", range: i.reference_text || "", when: i.as_of || "" }));
  const have = new Set((p.reference?.items || []).map((i) => i.key));
  const alias = { ldl: "ldl_cholesterol", hdl: "hdl_cholesterol", total_chol: "total_cholesterol", sbp: "bp", dbp: "bp" };
  const uploaded = [...(risk?.extra_known || []), ...((p.reference?.items || []).length ? [] : risk?.known || [])];   // a person with no longitudinal record: everything comes from documents
  uploaded.filter((k) => sys.up.includes(k.key) && !have.has(alias[k.key] || k.key)).forEach((k) => out.push({ label: k.label, value: k.text, status: "info", range: "", when: k.from ? `from ${k.from}` : "from your documents" }));
  return out;
}

const statusOf = (rows) => (rows.length ? rows.reduce((best, r) => (RANK[r.status] < RANK[best] ? r.status : best), "none") : "none");

// ---------------------------------------------------------------- the drawing
const path = (d, cls, extra = {}) => s("path", { d, class: cls, ...extra });

function organ(id, label, ...kids) {
  return s("g", { class: "bm-organ", "data-sys": id }, s("title", null, label), ...kids);
}

function figure(female) {
  const skin = [
    s("ellipse", { cx: 200, cy: 56, rx: 34, ry: 42, class: "bm-skin" }),
    path("M186 94 L186 112 C176 122 150 124 134 132 C116 142 110 160 108 182 L96 262 C92 296 84 330 78 356 C74 372 78 386 88 388 C98 390 102 378 106 362 L124 292 L138 226 L146 300 C148 322 142 346 140 370 L146 452 C150 500 148 540 150 588 L146 622 C144 636 168 640 182 634 C186 630 184 620 182 612 L186 560 L192 470 L200 392 L208 470 L214 560 L218 612 C216 620 214 630 218 634 C232 640 256 636 254 622 L250 588 C252 540 250 500 254 452 L260 370 C258 346 252 322 254 300 L262 226 L276 292 L294 362 C298 378 302 390 312 388 C322 386 326 372 322 356 C316 330 308 296 304 262 L292 182 C290 160 284 142 266 132 C250 124 224 122 214 112 L214 94 Z", "bm-skin"),
  ];
  // arteries carry blood away from the heart (red), veins bring it back (blue); the moving dashes show the direction
  const arteries = ["M210 188 C208 168 202 150 196 120 L196 78", "M210 188 C224 166 262 150 280 176 L298 262 L312 366", "M210 188 C190 160 140 150 122 180 L106 262 L90 368",
    "M210 188 C204 214 196 250 196 300 L196 372", "M196 372 C182 400 168 430 168 470 L166 616", "M196 372 C214 400 230 430 230 470 L232 616", "M210 190 C238 182 246 196 236 208"];
  const veins = ["M204 82 L204 122 C206 152 212 170 216 190", "M318 360 L304 262 L286 184 C268 164 232 172 218 190", "M84 362 L98 262 L116 186 C134 160 196 168 208 190",
    "M204 372 L204 300 C204 250 210 222 216 192", "M158 616 L160 470 C160 430 176 400 204 372", "M240 616 L238 470 C236 430 224 400 204 372", "M168 204 C160 190 184 178 208 190"];
  return s("svg", { viewBox: "60 6 280 640", class: "bm-svg", "aria-hidden": "true", focusable: "false" },
    ...skin,
    s("g", { class: "bm-flow" }, ...veins.map((d) => path(d, "bm-vein")), ...arteries.map((d) => path(d, "bm-artery"))),
    organ("brain", "Sleep", path("M176 46 C174 28 192 20 200 28 C208 20 228 28 224 46 C230 56 218 68 208 64 C204 70 196 70 192 64 C182 68 170 56 176 46 Z", "bm-shape"), path("M200 28 L200 66 M184 44 C190 40 194 46 190 52 M216 44 C210 40 206 46 210 52", "bm-fold")),
    organ("thyroid", "Thyroid", path("M186 108 C180 104 178 122 190 122 C196 120 198 114 200 114 C202 114 204 120 210 122 C222 122 220 104 214 108 C208 112 204 110 200 110 C196 110 192 112 186 108 Z", "bm-shape")),
    organ("lungs", "Lungs", path("M190 158 C170 156 152 184 150 220 C150 236 160 238 176 228 C190 222 194 212 192 196 Z", "bm-shape"), path("M210 158 C230 156 248 184 250 220 C250 236 240 238 224 228 C214 222 208 214 208 196 Z", "bm-shape")),
    organ("liver", "Liver", path("M160 236 C178 228 214 230 218 242 C206 262 186 270 168 272 C154 268 152 244 160 236 Z", "bm-shape")),
    organ("pancreas", "Blood sugar (pancreas)", path("M184 276 C196 266 214 272 232 262 C242 258 246 268 236 274 C220 284 202 280 190 286 C182 288 178 282 184 276 Z", "bm-shape")),
    organ("kidneys", "Kidneys", path("M170 290 C158 288 154 308 160 318 C166 328 178 322 174 312 C172 306 178 292 170 290 Z", "bm-shape"), path("M230 290 C242 288 246 308 240 318 C234 328 222 322 226 312 C228 306 222 292 230 290 Z", "bm-shape")),
    female ? organ("hormones", "Hormones and cycle", s("ellipse", { cx: 180, cy: 350, rx: 9, ry: 7, class: "bm-shape" }), s("ellipse", { cx: 220, cy: 350, rx: 9, ry: 7, class: "bm-shape" }), path("M189 348 C196 342 204 342 211 348 M190 350 C192 366 196 370 200 372 C204 370 208 366 210 350", "bm-fold"))
      : organ("hormones", "Hormones", s("ellipse", { cx: 200, cy: 356, rx: 14, ry: 9, class: "bm-shape" })),
    organ("bones", "Bones", path("M170 398 C164 396 162 406 168 408 L164 486 C158 488 160 498 167 496 C174 500 180 492 174 486 L178 408 C184 404 178 394 170 398 Z", "bm-shape")),
    organ("movement", "Weight and movement", path("M236 478 C250 494 250 530 238 562 C226 548 222 506 236 478 Z", "bm-shape")),
    organ("blood", "Blood", path("M115 232 C108 244 104 250 104 257 A11 11 0 0 0 126 257 C126 250 122 244 115 232 Z", "bm-shape bm-drop")),
    organ("vessels", "Blood vessels", s("circle", { cx: 285, cy: 230, r: 11, class: "bm-shape" }), s("circle", { cx: 285, cy: 230, r: 4, class: "bm-lumen" })),
    organ("heart", "Heart", s("g", { class: "bm-beat" }, path("M212 214 C196 202 190 192 193 183 C196 173 208 172 212 181 C216 172 230 173 232 184 C234 195 224 204 212 214 Z", "bm-shape bm-heart"))),
    s("g", { class: "bm-marks" }));
}

// small numbered markers on the figure, coloured and lettered by status so colour is never the only sign
const SPOT = { brain: [228, 30], thyroid: [224, 110], lungs: [150, 190], heart: [236, 178], liver: [152, 250], pancreas: [246, 262], kidneys: [152, 306], hormones: [234, 350], bones: [150, 440], movement: [256, 520], blood: [96, 232], vessels: [300, 214] };

// ---------------------------------------------------------------- the section
export function bodySection(p) {
  const female = (p.profile?.sex || "").toLowerCase() !== "male";
  const host = h("section", { class: "hp bm", id: "body-home", "aria-labelledby": "bm-h" });
  let chosen = null, paused = false;

  function draw(risk) {
    const systems = SYSTEMS.map((sys) => { const rows = readings(sys, p, risk); return { ...sys, rows, status: statusOf(rows) }; });
    const R = p.reference?.items || [], within = R.filter((i) => i.flag === "within").length, look = R.filter((i) => i.flag !== "within");
    const areas = risk?.available ? risk.areas : [];
    const bpm = R.find((i) => i.key === "resting_hr")?.value || Number(String((risk?.known || []).find((k) => k.key === "resting_hr")?.text || "").match(/[\d.]+/)?.[0]) || null;
    if (!chosen) chosen = ([...systems].filter((x) => x.rows.length).sort((a, b) => RANK[a.status] - RANK[b.status])[0] || systems[0]).id;

    const three = view3d(female);
    const svg = three ? null : figure(female);
    if (svg) {
      const marks = svg.querySelector(".bm-marks");
      systems.forEach((sys, i) => {
        const [x, y] = SPOT[sys.id];
        marks.append(s("g", { class: `bm-mark st-${sys.status}`, "data-sys": sys.id }, s("circle", { cx: x, cy: y, r: 11 }), s("text", { x, y: y + 4, "text-anchor": "middle" }, String(i + 1))));
      });
      svg.querySelectorAll(".bm-organ").forEach((g) => { const sys = systems.find((x) => x.id === g.dataset.sys); if (sys) g.classList.add(`st-${sys.status}`); });
      svg.addEventListener("click", (e) => { const g = e.target.closest("[data-sys]"); if (g) choose(g.dataset.sys); });
      if (bpm) svg.style.setProperty("--beat", `${(60 / bpm).toFixed(2)}s`);
    } else {
      three.setData(Object.fromEntries(systems.map((x) => [x.id, x.status])), bpm);
      three.onPick = (id) => choose(id);
    }

    const detail = h("div", { class: "bm-detail", "aria-live": "polite" });
    const list = h("ol", { class: "bm-list", "aria-label": "Parts of the body" }, systems.map((sys) => h("li", null, h("button", { type: "button", class: `bm-pick st-${sys.status}`, "data-sys": sys.id, "aria-pressed": "false", onclick: () => choose(sys.id) },
      h("span", { class: "bm-name" }, sys.name), h("span", { class: "bm-tag" }, SHORT[sys.status])))));

    function choose(id) {
      chosen = id;
      three?.select(id);
      const sys = systems.find((x) => x.id === id);
      host.querySelectorAll("[data-sys]").forEach((el) => el.classList.toggle("sel", el.dataset.sys === id));
      host.querySelectorAll(".bm-pick").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.sys === id)));
      const compared = sys.rows.filter((r) => r.status !== "info"), good = compared.filter((r) => r.status === "ok").length;
      const area = areas.find((a) => a.area === sys.area);
      clear(detail);
      const parts = [
        h("h3", null, sys.name), h("p", { class: `bm-state st-${sys.status}` }, WORD[sys.status]), h("p", { class: "bm-about" }, sys.about),
        compared.length ? h("p", { class: "bm-score" }, h("b", null, `${good} of ${compared.length}`), ` reading${compared.length === 1 ? "" : "s"} here in the usual range`) : null,
        area && area.level !== "unknown" ? h("div", { class: "bm-risk" }, h("p", null, h("b", null, `${area.label}: ${area.level_text}`), ` · evidence ${area.evidence_text}`),
          h("ul", null, (area.drivers || []).slice(0, 4).map((d) => h("li", null, d.text)))) : null,
        sys.rows.length ? h("ul", { class: "bm-rows" }, sys.rows.map((r) => h("li", { class: `st-${r.status}` },
          h("span", { class: "bm-l" }, r.label), h("b", null, r.value), h("span", { class: "bm-s" }, SHORT[r.status]), h("small", null, [r.range, r.when].filter(Boolean).join(" · ")))))
          : h("p", { class: "note" }, "No readings for this yet. A lab report or visit note with them can be added on the Upload page."),
        h("p", { class: "bm-links" }, h("a", { href: "#/records/trends" }, "How these changed"), " · ", h("a", { href: "#/records/labs" }, "All your levels"), " · ", h("a", { href: "#/upload" }, "Add a document"))];
      detail.append(...parts.filter(Boolean));              // append() would print a missing part as the word "null"
    }

    const legend = h("p", { class: "bm-legend" }, h("span", { class: "k art" }), "away from the heart ", h("span", { class: "k vein" }), "back to the heart");
    const rate = h("p", { class: "bm-bpm" }, bpm ? `The heart beats at your recorded resting rate, ${Math.round(bpm)} beats a minute.` : "No resting heart rate recorded, so the heart beats at a typical pace.");
    let stage;
    if (three) {
      const button = (label, run, cls = "") => h("button", { type: "button", class: `bm3-btn ${cls}`, onclick: () => { run(); sync(); } }, label);
      const pauseB = button("Pause", () => three.toggle("play"), "bm-pause"), spinB = button("Auto-rotate", () => three.toggle("spin")), skinB = button("Skin", () => three.toggle("skin")), boneB = button("Pelvis", () => three.toggle("bones")), statusB = button("Colour by status", () => three.toggle("status"));
      const sync = () => { const st = three.state(); pauseB.textContent = st.paused ? "Play" : "Pause"; pauseB.setAttribute("aria-pressed", String(st.paused)); spinB.setAttribute("aria-pressed", String(st.spin)); skinB.setAttribute("aria-pressed", String(st.skin)); boneB.setAttribute("aria-pressed", String(st.bones)); statusB.setAttribute("aria-pressed", String(st.status)); };
      sync();
      stage = h("div", { class: "bm-stage bm-stage3" }, three.el,
        h("div", { class: "bm3-bar", role: "group", "aria-label": "3D view controls" }, button("⟲ Turn left", () => three.turn(-0.5)), button("Turn right ⟳", () => three.turn(0.5)), button("Zoom in", () => three.zoom(0.82)), button("Zoom out", () => three.zoom(1.22)),
          button("Look closer at the chosen part", () => three.focus(chosen), "bm3-focus"), button("Whole body", () => three.reset()), spinB, pauseB, skinB, boneB, statusB),
        h("p", { class: "bm3-hint" }, "Drag to turn the body. Click an organ or a number. The edge of each organ shows its status colour."), rate, legend,
        h("p", { class: "bm3-credit" }, "This is a reference body, not a scan of you. ", CREDIT));
    } else {
      const pause = h("button", { type: "button", class: "btn ghost bm-pause", "aria-pressed": String(paused), onclick: () => { paused = !paused; stage.classList.toggle("paused", paused); pause.textContent = paused ? "Play the animation" : "Pause the animation"; pause.setAttribute("aria-pressed", String(paused)); } }, paused ? "Play the animation" : "Pause the animation");
      stage = h("div", { class: `bm-stage${paused ? " paused" : ""}` }, svg, rate, legend, pause);
    }

    const prof = p.profile || {};
    const meds = (p.meds || []).filter((m) => !m.end && m.status !== "Stopped");
    const about = [["Age", prof.age != null ? Math.round(prof.age) : null], ["Sex", prof.sex], ["Blood group", prof.blood], ["Height", prof.height ? `${prof.height} cm` : null], ["Family history", prof.family], ["Allergies", prof.allergies],
      ["Medicines now", meds.length ? meds.map((m) => `${m.name} ${m.dose || ""}`.trim()).join(", ") : null], ["Record covers", p.window?.[0] && p.mode !== "uploads" ? `${fmtDate(p.window[0], "month")} to ${fmtDate(p.window[1], "month")}` : null]].filter(([, v]) => v !== null && v !== undefined && v !== "");

    const names = (arr) => arr.slice(0, 4).map((i) => inText(short(i.label))).join(", ") + (arr.length > 4 ? ` and ${arr.length - 4} more` : "");
    const out = R.filter((i) => i.flag === "outside"), near = R.filter((i) => i.flag === "watch");
    const summary = !R.length ? "Your readings come from the documents you uploaded. Choose a part of the body to see them."
      : !look.length ? `All ${R.length} readings we could compare are in their usual range.`
        : [out.length ? `Outside the usual range: ${names(out)}.` : "", near.length ? `Close to the edge: ${names(near)}.` : "", `The other ${within} are in their usual range.`].filter(Boolean).join(" ");

    clear(host);
    host.append(
      h("h2", { id: "bm-h" }, "Your body at a glance"),
      h("p", { class: "standfirst" }, summary),
      h("ul", { class: "bm-scores", "aria-label": "Your scores" },
        R.length ? h("li", null, h("small", null, "Readings in usual range"), h("b", null, `${within} of ${R.length}`)) : null,
        areas.map((a) => h("li", { class: `lv-${a.level}` }, h("small", null, a.label), h("b", null, a.level === "unknown" ? "Not enough data" : a.level_text), h("span", null, `evidence ${a.evidence_text}`)))),
      h("div", { class: `bm-grid${three ? " has3d" : ""}` }, stage, h("div", { class: "bm-side" }, list), detail),
      h("div", { class: "bm-you" }, h("h3", null, "About you"), h("dl", null, about.flatMap(([k, v]) => [h("dt", null, k), h("dd", null, String(v))])), h("a", { href: "#/account" }, "Correct any of these")),
      h("p", { class: "fine" }, "The figure groups your readings by the part of the body they are usually linked with. It is a drawing, not a scan of you. A colour says where a reading sits against its usual range; it does not mean that part of the body is unwell, and it is not a diagnosis. Please discuss anything here with a healthcare professional."));
    choose(chosen);
  }

  draw(null);
  api("risk", { fresh: true }).then((r) => draw(r)).catch(() => {});
  return host;
}
