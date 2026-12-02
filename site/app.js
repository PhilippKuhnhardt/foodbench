// foodbench dashboard: reads data/index.json and one version's data/<version>.json and draws the charts
// and tables for the chosen nutrient and input. No build step, no libraries.

const state = { data: null, version: "latest", target: "carbs", mode: "photo_text", tools: false, estimator: "" };
const UNITS = { carbs: "g", fat: "g", protein: "g", kcal: "kcal", fpe: "FPE" };
const TARGET_NAMES = { carbs: "Carbs", fat: "Fat", protein: "Protein", kcal: "Energy", fpe: "FPE" };
const MODE_NAMES = { photo: "Photo", photo_text: "Photo + text", text: "Text" };
const VENDORS = { openai: "OpenAI", anthropic: "Anthropic", google: "Google", other: "Other", baseline: "Baseline" };
const SVG = "http://www.w3.org/2000/svg";
const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = tag.startsWith("svg:") ? document.createElementNS(SVG, tag.slice(4)) : document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "style") Object.assign(node.style, value);
    else if (key === "class" && !(node instanceof SVGElement)) node.className = value;
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child !== null && child !== undefined && child !== false) node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

const digits = (target) => (target === "fpe" ? 2 : target === "kcal" ? 0 : 1);
const fmt = (value, target, sign = false) =>
  value === null || value === undefined ? "–" : `${sign && value > 0 ? "+" : ""}${value.toFixed(digits(target))}`;
const pct = (value) => (value === null || value === undefined ? "–" : `${Math.round(value * 100)} %`);

async function load(path) {
  const response = await fetch(path, { cache: "no-cache" });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}

function readHash() {
  const params = new URLSearchParams(location.hash.slice(1));
  for (const key of ["version", "target", "mode", "estimator"]) if (params.get(key)) state[key] = params.get(key);
  state.tools = params.get("tools") === "1";
}

function writeHash() {
  const params = new URLSearchParams({ version: state.version, target: state.target, mode: state.mode });
  if (state.tools) params.set("tools", "1");
  if (state.estimator) params.set("estimator", state.estimator);
  history.replaceState(null, "", `#${params}`);
}

function info(name) {
  return state.data.estimators.find((e) => e.name === name) || { name, tools: [], web_search: false, provider: "", model: "" };
}

function vendor(entry) {
  if (entry.provider === "baseline") return "baseline";
  if (entry.provider === "openai" || entry.model.startsWith("openai/")) return "openai";
  if (entry.provider === "anthropic" || entry.model.startsWith("anthropic/")) return "anthropic";
  if (entry.model.startsWith("google/") || entry.model.startsWith("gemini")) return "google";
  return "other";
}

// The scores shown: the chosen nutrient and input, model-only unless the tools box is ticked, best first.
function rows() {
  return state.data.scores
    .filter((s) => s.target === state.target && s.mode === state.mode)
    .filter((s) => {
      const e = info(s.estimator);
      return state.tools || (e.tools.length === 0 && !e.web_search);
    })
    .sort((a, b) => a.mae - b.mae);
}

function empty(node, text) {
  node.replaceChildren(el("p", { class: "empty" }, text));
}

function legend(list) {
  const used = [...new Set(list.map((s) => vendor(info(s.estimator))))];
  return el("div", { class: "legend" }, used.map((v) => el("span", { class: v }, VENDORS[v])));
}

function drawError(list) {
  const unit = UNITS[state.target];
  $("headline").textContent = `${TARGET_NAMES[state.target]} error (${unit})`;
  $("headline-sub").textContent =
    `Mean absolute error per meal, ${MODE_NAMES[state.mode].toLowerCase()}, ` +
    `${state.data.meals.with_target[state.target] ?? 0} meals with known ${TARGET_NAMES[state.target].toLowerCase()}. ` +
    "Lower is better; the line is the 95 % interval.";
  if (!list.length) return empty($("chart-error"), "No results for this choice yet.");
  const scale = Math.max(...list.map((s) => (s.mae_ci ? s.mae_ci[1] : s.mae))) * 1.12 || 1;
  const bars = el(
    "div",
    { class: "bars" },
    list.flatMap((s) => {
      const v = vendor(info(s.estimator));
      const ci = s.mae_ci;
      return [
        el("div", { class: "label", title: s.estimator }, s.estimator),
        el(
          "div",
          { class: `track ${v}` },
          el("span", { class: "fill", style: { left: "0", width: `${(s.mae / scale) * 100}%` } }),
          ci ? el("span", { class: "ci", style: { left: `${(ci[0] / scale) * 100}%`, width: `${((ci[1] - ci[0]) / scale) * 100}%` } }) : null,
          el("span", { class: "value", style: { left: `calc(${((ci ? ci[1] : s.mae) / scale) * 100}% + 6px)` } }, fmt(s.mae, state.target)),
        ),
      ];
    }),
  );
  $("chart-error").replaceChildren(bars, legend(list));
}

function drawBias(list) {
  $("bias-sub").textContent =
    state.target === "carbs"
      ? "Mean signed error. Right of zero: estimates too high, which means too much insulin."
      : "Mean signed error. Right of zero: estimates too high.";
  if (!list.length) return empty($("chart-bias"), "No results yet.");
  const sorted = [...list].sort((a, b) => a.bias - b.bias);
  const reach = Math.max(...sorted.map((s) => Math.abs(s.bias))) * 1.35 || 1;
  const at = (value) => `${50 + (value / reach) * 50}%`;
  const bars = el(
    "div",
    { class: "bars" },
    sorted.flatMap((s) => {
      const v = vendor(info(s.estimator));
      const left = s.bias < 0 ? at(s.bias) : "50%";
      const width = `${(Math.abs(s.bias) / reach) * 50}%`;
      const label = s.bias < 0 ? { right: `calc(50% + 6px + ${width})` } : { left: `calc(50% + 6px + ${width})` };
      return [
        el("div", { class: "label", title: s.estimator }, s.estimator),
        el(
          "div",
          { class: `track ${v}` },
          el("span", { class: "zero", style: { left: "50%" } }),
          el("span", { class: "fill", style: { left, width } }),
          el("span", { class: "value", style: label }, fmt(s.bias, state.target, true)),
        ),
      ];
    }),
  );
  $("chart-bias").replaceChildren(bars);
}

function drawCost(list) {
  const points = list.filter((s) => s.cost_usd !== null && s.cost_usd !== undefined);
  if (!points.length) return empty($("chart-cost"), "No cost data yet.");
  const width = 520;
  const height = 300;
  const pad = { left: 44, right: 16, top: 12, bottom: 34 };
  const maxX = Math.max(...points.map((s) => s.cost_usd)) * 1.15 || 1;
  const maxY = Math.max(...points.map((s) => s.mae)) * 1.15 || 1;
  const x = (value) => pad.left + (value / maxX) * (width - pad.left - pad.right);
  const y = (value) => height - pad.bottom - (value / maxY) * (height - pad.top - pad.bottom);
  const ticks = (max) => [0, 0.25, 0.5, 0.75, 1].map((f) => f * max);
  const svg = el(
    "svg:svg",
    { viewBox: `0 0 ${width} ${height}`, width: "100%", role: "img", "aria-label": "Error against cost" },
    ticks(maxY).map((t) => [
      el("svg:line", { class: "gridline", x1: pad.left, x2: width - pad.right, y1: y(t), y2: y(t) }),
      el("svg:text", { x: pad.left - 6, y: y(t) + 4, "text-anchor": "end" }, t.toFixed(t < 10 ? 1 : 0)),
    ]),
    ticks(maxX).map((t) => el("svg:text", { x: x(t), y: height - pad.bottom + 16, "text-anchor": "middle" }, `$${t.toFixed(3)}`)),
    el("svg:line", { class: "axis", x1: pad.left, x2: width - pad.right, y1: height - pad.bottom, y2: height - pad.bottom }),
    el("svg:text", { x: width - pad.right, y: height - 4, "text-anchor": "end" }, "cost per estimate"),
    points.map((s) => {
      const v = vendor(info(s.estimator));
      return el(
        "svg:g",
        { class: v },
        el("svg:circle", { class: "dot", cx: x(s.cost_usd), cy: y(s.mae), r: 5 }, el("svg:title", {}, `${s.estimator}: ${fmt(s.mae, state.target)}, $${s.cost_usd.toFixed(4)}`)),
        el("svg:text", { class: "dot-label", x: x(s.cost_usd) + 8, y: y(s.mae) + 4 }, s.estimator),
      );
    }),
  );
  $("chart-cost").replaceChildren(svg);
}

function drawTable(list) {
  const unit = UNITS[state.target];
  const tolerance = state.data.targets[state.target]?.tolerance;
  const spread = list.some((s) => s.spread !== null && s.spread !== undefined);
  if (!list.length) return empty($("board"), "No results yet.");
  const head = el(
    "thead",
    {},
    el(
      "tr",
      {},
      el("th", { class: "name" }, "Estimator"),
      el("th", {}, `MAE ${unit}`),
      el("th", {}, "95 %"),
      el("th", {}, "Median"),
      el("th", {}, "Bias"),
      el("th", {}, `±${tolerance}`),
      el("th", {}, "Mean %"),
      state.target === "carbs" ? el("th", {}, "In range") : null,
      spread ? el("th", {}, "Spread") : null,
      el("th", {}, "Meals"),
      el("th", {}, "$ / est."),
      el("th", {}, "s / est."),
    ),
  );
  const body = el(
    "tbody",
    {},
    list.map((s) => {
      const e = info(s.estimator);
      return el(
        "tr",
        {},
        el("td", { class: "name" }, s.estimator, el("span", { class: "model" }, e.provider === "baseline" ? "estimate at the time of the meal" : `${e.provider} · ${e.model}`)),
        el("td", {}, fmt(s.mae, state.target)),
        el("td", {}, s.mae_ci ? `${fmt(s.mae_ci[0], state.target)}–${fmt(s.mae_ci[1], state.target)}` : "–"),
        el("td", {}, fmt(s.median_ae, state.target)),
        el("td", {}, fmt(s.bias, state.target, true)),
        el("td", {}, pct(s.within_tolerance)),
        el("td", {}, s.mape === null ? "–" : `${Math.round(s.mape)} %`),
        state.target === "carbs" ? el("td", {}, pct(s.in_range)) : null,
        spread ? el("td", {}, s.spread === null ? "–" : s.spread.toFixed(1)) : null,
        el("td", {}, s.missing ? `${s.meals} of ${s.meals + s.missing}` : s.meals),
        el("td", {}, s.cost_usd === null ? "–" : s.cost_usd.toFixed(4)),
        el("td", {}, s.seconds === null ? "–" : Math.round(s.seconds)),
      );
    }),
  );
  $("board").replaceChildren(head, body);
}

function drawMeals(list) {
  const names = list.map((s) => s.estimator);
  if (!names.includes(state.estimator)) state.estimator = names[0] || "";
  $("meal-estimator").replaceChildren(...names.map((name) => el("option", { value: name }, name)));
  $("meal-estimator").value = state.estimator;
  const target = state.target;
  const meals = state.data.meal_results.filter((m) => m.truth[target] !== null);
  if (!meals.length) return empty($("meals"), "No meals with this nutrient yet.");
  const head = el("thead", {}, el("tr", {}, ["Meal", "Text", "Photos", "Truth", "Estimate", "Error"].map((h, i) => el("th", { class: i < 2 ? "name" : "" }, h))));
  const body = el(
    "tbody",
    {},
    meals.map((meal) => {
      const estimate = meal.estimates[state.estimator]?.[state.mode]?.[target] ?? null;
      return el(
        "tr",
        {},
        el("td", { class: "name" }, meal.id, el("span", { class: "model" }, meal.truth_method)),
        el("td", { class: "name", title: meal.text }, meal.text.length > 60 ? `${meal.text.slice(0, 57)}…` : meal.text),
        el("td", {}, meal.photos),
        el("td", {}, fmt(meal.truth[target], target)),
        el("td", {}, fmt(estimate, target)),
        el("td", {}, fmt(estimate === null ? null : estimate - meal.truth[target], target, true)),
      );
    }),
  );
  $("meals").replaceChildren(head, body);
}

function drawStats() {
  const d = state.data;
  const stat = (label, value) => el("span", { class: "stat" }, `${label} `, el("b", {}, value));
  $("stats").replaceChildren(stat("Meals", d.meals.count), stat("Models", new Set(d.estimators.filter((e) => e.provider !== "baseline").map((e) => e.model)).size), stat("Updated", d.created));
}

function segmented(id, options, key) {
  $(id).replaceChildren(
    ...Object.entries(options).map(([value, label]) => {
      const button = el("button", { type: "button", "aria-pressed": String(value === state[key]) }, label);
      button.onclick = () => { state[key] = value; draw(); };
      return button;
    }),
  );
}

function draw() {
  writeHash();
  segmented("target", TARGET_NAMES, "target");
  segmented("mode", MODE_NAMES, "mode");
  $("tools").checked = state.tools;
  drawStats();
  const list = rows();
  drawError(list);
  drawBias(list);
  drawCost(list);
  drawTable(list);
  drawMeals(list);
}

async function chooseVersion(version) {
  state.version = version;
  state.data = await load(`data/${version}.json`);
  const has = (mode) => state.data.scores.some((s) => s.mode === mode && s.target === state.target);
  if (!has(state.mode)) state.mode = Object.keys(MODE_NAMES).find(has) || state.mode;
  draw();
}

async function start() {
  readHash();
  try {
    const index = await load("data/index.json");
    const versions = [["latest", "latest"], ...[...(index.releases || [])].reverse().map((r) => [r.version, `${r.version} · ${r.created}`])];
    $("version").replaceChildren(...versions.map(([value, label]) => el("option", { value }, label)));
    $("version").value = state.version;
    $("version").onchange = (event) => chooseVersion(event.target.value);
    $("tools").onchange = (event) => { state.tools = event.target.checked; draw(); };
    $("meal-estimator").onchange = (event) => { state.estimator = event.target.value; draw(); };
    await chooseVersion(state.version);
  } catch (error) {
    empty($("chart-error"), `No data yet (${error.message}).`);
  }
}

start();
