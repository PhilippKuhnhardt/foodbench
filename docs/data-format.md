# Meals: how to collect them and what meal.json holds

## Collecting a weighed meal

1. Start the folder: `uv run foodbench new <short-name>`.
2. Weigh every component, as it is eaten (pasta cooked, bread as sliced, sauce, oil and cheese too, since
   fat and protein count). Tare the plate, add one component at a time and note each weight.
3. Photograph the full plate before eating, as you would for the app. Put the files into the folder in
   the order they should be shown (HEIC, PNG or JPEG; `foodbench photos` converts them).
4. Write `text` exactly as you would type it into the app without thinking long ("Spaghetti Bolognese,
   großer Teller").
5. Look up carbohydrates (without fiber), fat and protein per 100 g for each component: the package
   label first, otherwise BLS 4.0 or USDA, and name the source.
6. Leave out what was not eaten: weigh leftovers and subtract them.
7. `uv run foodbench photos` and `uv run foodbench check`.

## meal.json

```json
{
  "id": "2026-12-10-spaghetti-bolognese",
  "date": "2026-12-10",
  "truth": {
    "method": "weighed",
    "items": [
      {"name": "Spaghetti, cooked", "weight_g": 230,
       "per_100g": {"carbs": 30.6, "fat": 0.9, "protein": 5.4}, "source": "BLS 4.0"},
      {"name": "Bolognese sauce", "weight_g": 150,
       "per_100g": {"carbs": 5.2, "fat": 6.1, "protein": 7.8}, "source": "recipe"},
      {"name": "Apple juice", "carbs_g": 22, "fat_g": 0, "protein_g": 0, "source": "package label, 200 ml"}
    ]
  },
  "inputs": {
    "photos": ["photo-1.jpg", "photo-2.jpg"],
    "text": "Spaghetti Bolognese, großer Teller, ein Glas Apfelsaft"
  },
  "tags": ["home", "pasta"],
  "baselines": {"app": {"carbs_g": 85, "fat_g": 14, "protein_g": 25}}
}
```

- `id` equals the folder name.
- `truth.method`: `weighed` (components weighed, values per 100 g looked up), `label` (packaged food
  counted from the label) or `diary` (imported from the app's diary, where the entry was marked as
  weighed; those know only their carbohydrates).
- Each item gives `weight_g` with `per_100g` (`carbs` required, `fat` and `protein` where known), or
  fixed grams `carbs_g` (with `fat_g`, `protein_g` where known). A nutrient counts as known for the meal
  only when every item has it; energy and FPE need all three.
- `inputs.photos` is written by `foodbench photos`. `text_source` (import only) says whether the text is
  the user's own words (`user`) or the description the app's agent saved after estimating
  (`app_description`), which can contain more than the user said.
- `baselines`: estimates made elsewhere, scored like an estimator (`baseline:<name>`).

Changing a text or photo invalidates that meal's stored estimates; changing only the truth re-scores
them without new calls.
