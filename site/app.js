// foodbench dashboard: reads data/index.json and one version's data/<version>.json and draws the charts
// and tables for the chosen nutrient. The ranking pools all inputs; the details split them. No build step,
// no libraries.

const state = { data: null, version: "latest", target: "carbs", tools: false, estimator: "", mealMode: "photo_text" };
const UNITS = { carbs: "g", fat: "g", protein: "g", kcal: "kcal" };
const TARGET_NAMES = { carbs: "Carbs", fat: "Fat", protein: "Protein", kcal: "Energy" };
const MODE_NAMES = { photo: "Photo", photo_text: "Photo + text", text: "Text" };
const VENDORS = { openai: "OpenAI", anthropic: "Anthropic", google: "Google", other: "Other", baseline: "Baseline" };
const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "style") Object.assign(node.style, value);
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child !== null && child !== undefined && child !== false) node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

const digits = (target) => (target === "kcal" ? 0 : 1);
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
  for (const key of ["version", "target", "estimator"]) if (params.get(key)) state[key] = params.get(key);
  state.tools = params.get("tools") === "1";
}

function writeHash() {
  const params = new URLSearchParams({ version: state.version, target: state.target });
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

// The scores shown: the chosen nutrient over all inputs, model-only unless the tools box is ticked, best first.
function rows(mode = "all") {
  return state.data.scores
    .filter((s) => s.target === state.target && s.mode === mode)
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
  const name = TARGET_NAMES[state.target].toLowerCase();
  $("headline").textContent = `${TARGET_NAMES[state.target]}: average error (${unit})`;
  $("headline-sub").textContent =
    `How far the estimate lands from the weighed ${name}, on average over ` +
    `${state.data.meals.with_target[state.target] ?? 0} meals and all inputs (photo, photo + text, text). Lower is better.`;
  if (!list.length) return empty($("chart-error"), "No results for this choice yet.");
  const scale = Math.max(...list.map((s) => s.mae)) * 1.15 || 1;
  const bars = el(
    "div",
    { class: "bars" },
    list.flatMap((s) => {
      const v = vendor(info(s.estimator));
      const width = (s.mae / scale) * 100;
      return [
        el("div", { class: "label", title: s.estimator }, s.estimator),
        el(
          "div",
          { class: `track ${v}` },
          el("span", { class: "fill", style: { left: "0", width: `${width}%` } }),
          el("span", { class: "value", style: { left: `calc(${width}% + 6px)` } }, fmt(s.mae, state.target)),
        ),
      ];
    }),
  );
  $("chart-error").replaceChildren(bars, legend(list));
}

function drawBias(list) {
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

function drawTable(list) {
  const unit = UNITS[state.target];
  const tolerance = state.data.targets[state.target]?.tolerance;
  const spread = list.some((s) => s.spread !== null && s.spread !== undefined);
  const byMode = Object.fromEntries(Object.keys(MODE_NAMES).map((mode) => [mode, new Map(rows(mode).map((s) => [s.estimator, s]))]));
  const modes = Object.keys(MODE_NAMES).filter((mode) => byMode[mode].size);
  if (!list.length) return empty($("board"), "No results yet.");
  const head = el(
    "thead",
    {},
    el(
      "tr",
      {},
      el("th", { class: "name" }, "Estimator"),
      el("th", {}, `Error ${unit}`),
      el("th", {}, "95 % interval"),
      modes.map((mode) => el("th", {}, MODE_NAMES[mode])),
      el("th", {}, "Bias"),
      el("th", {}, "Median"),
      el("th", {}, `Within ±${tolerance}`),
      el("th", {}, "Error %"),
      state.target === "carbs" ? el("th", {}, "In own range") : null,
      spread ? el("th", {}, "Spread") : null,
      el("th", {}, "Meals"),
      el("th", {}, "$ / estimate"),
      el("th", {}, "Seconds"),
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
        el("td", {}, el("b", {}, fmt(s.mae, state.target))),
        el("td", {}, s.mae_ci ? `${fmt(s.mae_ci[0], state.target)}–${fmt(s.mae_ci[1], state.target)}` : "–"),
        modes.map((mode) => el("td", {}, fmt(byMode[mode].get(s.estimator)?.mae ?? null, state.target))),
        el("td", {}, fmt(s.bias, state.target, true)),
        el("td", {}, fmt(s.median_ae, state.target)),
        el("td", {}, pct(s.within_tolerance)),
        el("td", {}, s.mape === null ? "–" : `${Math.round(s.mape)} %`),
        state.target === "carbs" ? el("td", {}, pct(s.in_range)) : null,
        spread ? el("td", {}, s.spread === null ? "–" : s.spread.toFixed(1)) : null,
        el("td", { title: s.missing ? `${s.missing} estimates missing` : "" }, s.missing ? `${s.meals}*` : s.meals),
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
  $("meal-mode").replaceChildren(...Object.entries(MODE_NAMES).map(([value, label]) => el("option", { value }, label)));
  $("meal-mode").value = state.mealMode;
  const target = state.target;
  const meals = state.data.meal_results.filter((m) => m.truth[target] !== null);
  if (!meals.length) return empty($("meals"), "No meals with this nutrient yet.");
  const head = el("thead", {}, el("tr", {}, ["Meal", "Text", "Photos", "Truth", "Estimate", "Error"].map((h, i) => el("th", { class: i < 2 ? "name" : "" }, h))));
  const body = el(
    "tbody",
    {},
    meals.map((meal) => {
      const estimate = meal.estimates[state.estimator]?.[state.mealMode]?.[target] ?? null;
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
  $("tools").checked = state.tools;
  drawStats();
  const list = rows();
  drawError(list);
  drawBias(list);
  drawTable(list);
  drawMeals(list);
}

async function chooseVersion(version) {
  state.version = version;
  state.data = await load(`data/${version}.json`);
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
    $("meal-mode").onchange = (event) => { state.mealMode = event.target.value; draw(); };
    $("meal-estimator").onchange = (event) => { state.estimator = event.target.value; draw(); };
    await chooseVersion(state.version);
  } catch (error) {
    empty($("chart-error"), `No data yet (${error.message}).`);
  }
}

start();
