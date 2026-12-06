# Meals: how to collect them and what meal.json holds

## Collecting a weighed meal

1. Start the folder: `uv run foodbench new <short-name>`.
2. Weigh every component, as it is eaten (pasta cooked, bread as sliced, sauce, oil and cheese too, since
   fat and protein count). Tare the plate, add one component at a time and note each weight.
3. Photograph the full plate before eating, as anyone would for a quick estimate. Put the files into the folder in
   the order they should be shown (HEIC, PNG or JPEG; `foodbench photos` converts them).
4. Write `text` as a short description without amounts or weights, the way you would describe the meal in
   passing ("Spaghetti Bolognese, großer Teller"). The weights are for the truth; the benchmark asks how
   well a model estimates them from the photo and a few words. Explain an unusual recipe in one clause.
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
  "tags": ["home", "pasta"]
}
```

- `id` equals the folder name.
- `truth.method`: `weighed` (components weighed, values per 100 g looked up) or `label` (packaged food
  counted from the label).
- Each item gives `weight_g` with `per_100g` (`carbs`, `fat`, `protein`), or fixed grams `carbs_g`,
  `fat_g`, `protein_g`. Energy follows from them.
- `inputs.photos` is written by `foodbench photos`.

Changing a text or photo invalidates that meal's stored estimates; changing only the truth re-scores
them without new calls.
