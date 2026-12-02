// foodbench dashboard: reads data/index.json and one version's data/<version>.json, draws the leaderboard
// and the meal table for the chosen nutrient, input and ranking. No build step, no libraries.

const state = { data: null, version: "latest", target: "carbs", mode: "photo_text", metric: "mae", tools: "all", estimator: "" };
const UNITS = { carbs: "g", fat: "g", protein: "g", kcal: "kcal", fpe: "FPE" };
const TARGET_NAMES = { carbs: "Carbohydrates", fat: "Fat", protein: "Protein", kcal: "Energy", fpe: "Fat-protein units" };
const MODE_NAMES = { photo: "Photo", photo_text: "Photo + text", text: "Text" };
const $ = (id) => document.getElementById(id);
let drawModes = () => {};

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key === "style") Object.assign(node.style, value);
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
  for (const key of ["version", "target", "mode", "metric", "tools", "estimator"]) {
    if (params.get(key)) state[key] = params.get(key);
  }
}

function writeHash() {
  const params = new URLSearchParams();
  for (const key of ["version", "target", "mode", "metric", "tools", "estimator"]) if (state[key]) params.set(key, state[key]);
  history.replaceState(null, "", `#${params}`);
}

function estimatorInfo(name) {
  return state.data.estimators.find((e) => e.name === name) || { name, tools: [], web_search: false, provider: "", model: "" };
}

function usesTools(info) {
  return info.tools.length > 0 || info.web_search;
}

function rows() {
  const rankKey = (s) => (state.metric === "abs_bias" ? Math.abs(s.bias) : s[state.metric]);
  const higherIsBetter = state.metric === "within_tolerance";
  return state.data.scores
    .filter((s) => s.target === state.target && s.mode === state.mode)
    .filter((s) => {
      const info = estimatorInfo(s.estimator);
      if (state.tools === "none") return !usesTools(info);
      if (state.tools === "with") return usesTools(info);
      return true;
    })
    .sort((a, b) => {
      const x = rankKey(a);
      const y = rankKey(b);
      if (x === null || x === undefined) return 1;
      if (y === null || y === undefined) return -1;
      return higherIsBetter ? y - x : x - y;
    });
}

function badges(info) {
  if (info.provider === "baseline") return [el("span", { class: "badge base" }, "baseline")];
  return [
    ...info.tools.map((tool) => el("span", { class: "badge" }, tool)),
    info.web_search ? el("span", { class: "badge" }, "web") : null,
  ];
}

function drawStats() {
  const d = state.data;
  const stat = (label, value) => el("span", { class: "stat" }, `${label} `, el("b", {}, value));
  $("stats").replaceChildren(
    stat("Meals", d.meals.count),
    stat("with photos", d.meals.with_photos),
    stat("with fat and protein", d.meals.with_target.fat),
    stat("Estimators", d.estimators.length),
    stat(d.version === "latest" ? "Updated" : `${d.version} from`, d.created),
  );
}

function drawBoard() {
  const list = rows();
  const unit = UNITS[state.target];
  const tolerance = state.data.targets[state.target]?.tolerance;
  $("board-title").textContent = `${TARGET_NAMES[state.target]}, ${MODE_NAMES[state.mode].toLowerCase()}`;
  const truthMeals = state.data.meals.with_target[state.target] ?? 0;
  $("board-note").textContent =
    `Errors in ${unit}, on the meals whose ${TARGET_NAMES[state.target].toLowerCase()} is known (${truthMeals}). ` +
    `The bar shows the MAE, the whisker its 95 % interval.`;
  const table = $("board");
  if (!list.length) {
    table.replaceChildren(el("tbody", {}, el("tr", {}, el("td", { class: "empty" }, "No results for this choice yet."))));
    return;
  }
  const scale = Math.max(...list.map((s) => (s.mae_ci ? s.mae_ci[1] : s.mae))) || 1;
  const head = el(
    "thead",
    {},
    el(
      "tr",
      {},
      el("th", { class: "rank" }, "#"),
      el("th", { class: "name" }, "Estimator"),
      el("th", { class: "name" }, `MAE (${unit})`),
      el("th", {}, "Bias"),
      el("th", {}, `±${tolerance}`),
      el("th", {}, "Median"),
      el("th", {}, "Meals"),
      el("th", {}, "Mean %"),
      state.target === "carbs" ? el("th", {}, "In range") : null,
      el("th", {}, "Spread"),
      el("th", {}, "$ / est."),
      el("th", {}, "s / est."),
    ),
  );
  const body = el(
    "tbody",
    {},
    list.map((s, index) => {
      const info = estimatorInfo(s.estimator);
      const ci = s.mae_ci;
      const bar = el(
        "div",
        { class: "bar", title: ci ? `95 %: ${fmt(ci[0], state.target)}–${fmt(ci[1], state.target)}` : "" },
        el("span", { class: "fill", style: { width: `${(s.mae / scale) * 100}%` } }),
        ci ? el("span", { class: "ci", style: { left: `${(ci[0] / scale) * 100}%`, width: `${((ci[1] - ci[0]) / scale) * 100}%` } }) : null,
      );
      return el(
        "tr",
        {},
        el("td", { class: "rank" }, index + 1),
        el("td", { class: "name" }, s.estimator, badges(info), el("span", { class: "model" }, info.provider === "baseline" ? "estimate at the time of the meal" : `${info.provider} · ${info.model}`)),
        el("td", { class: "name barcell" }, el("div", {}, fmt(s.mae, state.target)), bar),
        el("td", { class: s.bias > 0 && state.target === "carbs" ? "pos" : "" }, fmt(s.bias, state.target, true)),
        el("td", {}, pct(s.within_tolerance)),
        el("td", {}, fmt(s.median_ae, state.target)),
        el("td", {}, s.missing ? `${s.meals} (${s.missing} missing)` : s.meals),
        el("td", {}, s.mape === null ? "–" : `${Math.round(s.mape)} %`),
        state.target === "carbs" ? el("td", {}, pct(s.in_range)) : null,
        el("td", {}, s.spread === null ? "–" : s.spread.toFixed(1)),
        el("td", {}, s.cost_usd === null ? "–" : s.cost_usd.toFixed(4)),
        el("td", {}, s.seconds === null ? "–" : Math.round(s.seconds)),
      );
    }),
  );
  table.replaceChildren(head, body);
}

function drawMeals() {
  const names = state.data.estimators.map((e) => e.name);
  if (!names.includes(state.estimator)) state.estimator = rows()[0]?.estimator || names[0] || "";
  $("meal-estimator").replaceChildren(...names.map((name) => el("option", { value: name }, name)));
  $("meal-estimator").value = state.estimator;
  const target = state.target;
  const meals = state.data.meal_results.filter((m) => m.truth[target] !== null);
  const table = $("meals");
  if (!meals.length) {
    table.replaceChildren(el("tbody", {}, el("tr", {}, el("td", { class: "empty" }, "No meals with this nutrient yet."))));
    return;
  }
  const head = el(
    "thead",
    {},
    el("tr", {}, el("th", { class: "name" }, "Meal"), el("th", { class: "name" }, "Text"), el("th", {}, "Photos"), el("th", {}, "Truth"), el("th", {}, "Estimate"), el("th", {}, "Error")),
  );
  const body = el(
    "tbody",
    {},
    meals.map((meal) => {
      const estimate = meal.estimates[state.estimator]?.[state.mode]?.[target] ?? null;
      const error = estimate === null ? null : estimate - meal.truth[target];
      return el(
        "tr",
        {},
        el("td", { class: "name" }, meal.id, el("span", { class: "model" }, `${meal.truth_method}${meal.tags.length ? ` · ${meal.tags.join(", ")}` : ""}`)),
        el("td", { class: "name", title: meal.text }, meal.text.length > 60 ? `${meal.text.slice(0, 57)}…` : meal.text),
        el("td", {}, meal.photos),
        el("td", {}, fmt(meal.truth[target], target)),
        el("td", {}, fmt(estimate, target)),
        el("td", { class: error > 0 && target === "carbs" ? "pos" : "" }, fmt(error, target, true)),
      );
    }),
  );
  table.replaceChildren(head, body);
}

function draw() {
  writeHash();
  drawStats();
  drawBoard();
  drawMeals();
}

async function chooseVersion(version) {
  state.version = version;
  state.data = await load(`data/${version}.json`);
  const has = (mode) => state.data.scores.some((s) => s.mode === mode && s.target === state.target);
  if (!has(state.mode)) state.mode = Object.keys(MODE_NAMES).find(has) || state.mode;
  drawModes();
  draw();
}

function setupControls(index) {
  const versions = [{ value: "latest", label: `latest (${index.latest?.meals ?? 0} meals)` }];
  for (const release of [...(index.releases || [])].reverse()) {
    versions.push({ value: release.version, label: `${release.version} · ${release.created} (${release.meals} meals)` });
  }
  $("version").replaceChildren(...versions.map((v) => el("option", { value: v.value }, v.label)));
  $("version").value = state.version;
  $("version").onchange = (event) => chooseVersion(event.target.value);

  $("target").replaceChildren(...Object.entries(TARGET_NAMES).map(([key, label]) => el("option", { value: key }, label)));
  $("target").value = state.target;
  $("target").onchange = (event) => { state.target = event.target.value; draw(); };

  drawModes = () =>
    $("mode").replaceChildren(
      ...Object.entries(MODE_NAMES).map(([key, label]) => {
        const button = el("button", { type: "button", "aria-pressed": String(key === state.mode) }, label);
        button.onclick = () => { state.mode = key; drawModes(); draw(); };
        return button;
      }),
    );
  drawModes();

  for (const key of ["metric", "tools"]) {
    $(key).value = state[key];
    $(key).onchange = (event) => { state[key] = event.target.value; draw(); };
  }
  $("meal-estimator").onchange = (event) => { state.estimator = event.target.value; draw(); };
}

async function start() {
  readHash();
  try {
    const index = await load("data/index.json");
    setupControls(index);
    await chooseVersion(state.version);
  } catch (error) {
    $("board").replaceChildren(el("tbody", {}, el("tr", {}, el("td", { class: "empty" }, `No data yet (${error.message}).`))));
  }
}

start();
