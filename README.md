# foodbench

How well do language models estimate the nutrients of a meal from a photo or a short description, and
do lookup tools help? foodbench compares them on weighed home-cooked and packaged meals. It is a small,
private benchmark that grows meal by meal; it is public so the method and the numbers can be checked.

Everything runs locally: the repository holds the benchmark code, the meals and the results. The
dashboard (ranking per nutrient, details per input, every meal, method) is a static page in `site/`.

## What is compared

- **Estimators** (`estimators.toml`): a model at a provider (OpenAI, Anthropic, or anything on
  OpenRouter, such as Gemini), alone or with a lookup tool (`usda`: USDA FoodData Central, nutrients per
  100 g and typical portions with gram weights) or the provider's web search. New tools go into
  `src/foodbench/tools.py`; food recognition APIs can be added the same way.
- **Inputs**: `photo`, `photo_text` and `text`: a photo, a photo with a short description, or the
  description alone.
- **Nutrients**: carbohydrates, fat, protein and energy (4 × carbs + 9 × fat + 4 × protein). The dashboard
  ranks by any of them.

Every estimator gets the same instructions and answers the same JSON, so two rows differ only by what
their config names.

## Metrics

Each meal is estimated once per estimator and input, as most model benchmarks do (`--repeats` asks more
often; the mean is then the meal's estimate and the spread between repeats is shown). The ranking pools
all inputs: the mean absolute error (MAE) over every meal and every input it has. The details add, per
nutrient, a 95 % bootstrap interval, the MAE per input, median absolute error, bias (positive = too
high), the share within a tolerance (±10 g carbs, ±5 g fat or protein, ±100 kcal), mean percentage
error, and cost and time per estimate.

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
uv run foodbench run --dry-run              # how many calls are missing
uv run foodbench run --estimators claude-opus-5-5 --modes text photo_text
uv run foodbench report                     # site/data/latest.json and results/REPORT.md
uv run foodbench release v1
```

Keys come from a `.env` file in the repository folder (`cp .env.example .env` and fill it in; git ignores
it) or from the environment, which wins: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`,
`FDC_API_KEY` (USDA, falls back to the rate-limited `DEMO_KEY`).
A run only asks for estimates it does not have yet (same meal inputs, mode and repeat), so new meals or
estimators cost only the new calls; failed calls are retried on the next run.

To look at the results, serve the dashboard locally and open http://localhost:8000:

```sh
python3 -m http.server -d site
```

## Development

`uv run ruff check .`, `uv run ruff format .`, `uv run ty check` and
`uv run python -m unittest discover -s tests -t .` check the code. The dashboard is plain HTML, CSS and
JavaScript in `site/`; preview it with `python3 -m http.server -d site`.

Code under the MIT license; meal data and photos under CC BY 4.0.
