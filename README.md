# foodbench

How well do language models estimate the carbohydrates, fat and protein of a meal from a photo or a
short text, and do lookup tools help? foodbench is a private benchmark: weighed meals of one person, with
the same inputs their diary app gives its meal agent. It is public so the method and the numbers can be
checked; it is not a general food benchmark.

**Dashboard:** https://philippkuhnhardt.github.io/foodbench/ (ranking per nutrient, details per input,
every meal, method).

## What is compared

- **Estimators** (`estimators.toml`): a model at a provider (OpenAI, Anthropic, or anything on
  OpenRouter, such as Gemini), alone or with a lookup tool (`usda`: USDA FoodData Central, nutrients per
  100 g and typical portions with gram weights) or the provider's web search. New tools go into
  `src/foodbench/tools.py`; food recognition APIs can be added the same way.
- **Inputs**: `photo`, `photo_text` and `text`, the short text as typed into the app.
- **Nutrients**: carbohydrates, fat, protein and energy (4 × carbs + 9 × fat + 4 × protein). The dashboard
  ranks by any of them.
- **Baselines**: estimates made elsewhere, such as what the app's agent said when the meal was eaten.

Every estimator gets the same instructions and answers the same JSON, so two rows differ only by what
their config names.

## Metrics

Each meal is estimated once per estimator and input, as most model benchmarks do (`--repeats` asks more
often; the mean is then the meal's estimate and the spread between repeats is shown). The ranking pools
all inputs: the mean absolute error (MAE) over every meal and every input it has. The details add, per
nutrient, a 95 % bootstrap interval, the MAE per input, median absolute error, bias (positive = too
high), the share within a tolerance (±10 g carbs, ±5 g fat or protein, ±100 kcal), mean percentage
error, for carbs how often the truth lies in the model's own range, and cost and time per estimate. A
nutrient is scored on the meals whose truth knows it.

## Versions

The benchmark grows with every meal. `site/data/latest.json` is the current state and is rewritten by
every run; `foodbench release v<n>` freezes meals and results as `site/data/v<n>.json`, which is never
rewritten, so a number can be cited with its version. `results/raw/` keeps every single answer.

## Use

```sh
uv sync
uv run foodbench new spaghetti-bolognese    # data/meals/<date>-spaghetti-bolognese/ from a template
# put the photos into that folder, fill in meal.json (docs/data-format.md)
uv run foodbench photos                     # upright JPEG, max 2048 px, all metadata (GPS!) removed
uv run foodbench check                      # validates every meal, refuses photos with metadata
uv run foodbench import-diary --url https://<app> --days 30   # weighed entries from the app's read API
uv run foodbench run --dry-run              # how many calls are missing
uv run foodbench run --estimators claude-opus-5-5 --modes text photo_text
uv run foodbench report                     # site/data/latest.json and results/REPORT.md
uv run foodbench release v1
```

Keys come from the environment: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`,
`FDC_API_KEY` (USDA, falls back to the rate-limited `DEMO_KEY`) and `FOODBENCH_READ_KEY` for the import.
A run only asks for estimates it does not have yet (same meal inputs, mode and repeat), so new meals or
estimators cost only the new calls; failed calls are retried on the next run.

On GitHub, the `benchmark` workflow (run by hand) does the same with the repository secrets of those
names, commits the results and can cut a release; the `pages` workflow publishes `site/`.

## Development

`uv run ruff check .`, `uv run ruff format .`, `uv run ty check` and
`uv run python -m unittest discover -s tests -t .` run in CI. The dashboard is plain HTML, CSS and
JavaScript in `site/`; preview it with `python3 -m http.server -d site`.

Code under the MIT license; meal data and photos under CC BY 4.0.
