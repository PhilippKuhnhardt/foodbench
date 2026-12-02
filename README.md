# foodbench

A small benchmark for one question: how well do language models estimate the carbohydrates of a
meal, and which models, inputs and tools make them better? It is built around one person with type 1
diabetes and the meal agent of their diabetes diary app: the meals are theirs, and so are the input
modes (photo, short text as typed in the app, a more careful text). It is public so the method and
the numbers can be checked, not as a general food benchmark.

## What it compares

- **Estimators** (`estimators.toml`): a model at a provider (Anthropic, OpenAI, or anything on
  OpenRouter), optionally with grounding tools or the provider's web search. Today's tool is
  `usda`: a USDA FoodData Central search returning carbs per 100 g and typical portions with gram
  weights. New tools go into `src/foodbench/tools.py`; food recognition APIs can be added the same way.
- **Input modes**: `photo`, `photo_text`, `text` (the short text as typed in the app) and
  `text_detailed` (a more careful description). A meal runs in every mode it has inputs for.
- **Baselines**: for meals imported from the diary, what the app's meal agent said back then
  (`baseline:app`).

All estimators get the same instructions and answer the same JSON (items, carbs, range), so a row
differs from another only by what its config names.

## Metrics

Per estimator and mode, each meal's repeats (default 3) are averaged first; then MAE, median absolute
error, bias (negative = too low; too high means too much
insulin), MAPE and share within ±20 % (meals from 10 g), share within ±10 g, how often the truth lies in
the model's own range, spread between repeats, cost and time per estimate. `results/REPORT.md` holds
the latest table; `results/raw/` every single answer.

## Use

```sh
uv sync
uv run foodbench new spaghetti-bolognese    # data/meals/<date>-spaghetti-bolognese/ from a template
# put the photos into that folder, fill in meal.json (see docs/data-format.md)
uv run foodbench photos                     # upright JPEG, max 2048 px, all metadata (GPS!) removed
uv run foodbench check                      # validates every meal, refuses photos with metadata
uv run foodbench import-diary --url https://<app> --days 30   # weighed entries from the app's read API
uv run foodbench run --dry-run              # how many calls are missing
uv run foodbench run --estimators claude-opus-5-5 --modes text photo_text
uv run foodbench report
```

Keys come from the environment: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`,
`FDC_API_KEY` (USDA, falls back to the rate-limited `DEMO_KEY`), `FOODBENCH_READ_KEY` for the import.
A run only asks for estimates it does not have yet (same meal inputs, mode and repeat), so adding
meals or estimators costs only the new calls; failed calls are retried on the next run.

## How to collect a meal

See [docs/data-format.md](docs/data-format.md): weigh every component, photograph the plate before
eating, write the text you would type into the app, and note where each carbs-per-100 g value comes
from.

## Development

`uv run ruff check .`, `uv run ruff format .`, `uv run ty check` and
`uv run python -m unittest discover -s tests -t .` run in CI.

Code under the MIT license; meal data and photos under CC BY 4.0.
