# Meals: how to collect them and what meal.json holds

## Collecting a weighed meal

1. Start the folder: `uv run foodbench new <short-name>`.
2. Weigh every component that has carbohydrates, cooked as it is eaten (pasta cooked, rice cooked,
   bread as sliced). Tare the plate, add one component at a time and note each weight. Components
   without carbs (meat, oil, cheese) can be left out of the truth but stay on the plate.
3. Photograph the full plate before eating, like you would for the app: one photo from above and one at
   about 45°, the whole plate in frame, nothing special for the camera. More photos are fine. Put the
   files into the folder in the order they should be shown (HEIC, PNG or JPEG; `foodbench photos`
   converts them).
4. Write `text` exactly as you would type it into the app without thinking long ("Spaghetti
   Bolognese, großer Teller"). Write `text_detailed` as a careful description without weights you
   would not know when eating out ("Spaghetti mit Hackfleischsoße, etwa zwei Kellen Nudeln, eine Kelle
   Soße, Parmesan, flacher Teller 27 cm").
5. Look up carbs per 100 g for each component: the package label first, otherwise BLS 4.0 or USDA, and
   name the source.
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
      {"name": "Spaghetti, cooked", "weight_g": 230, "carbs_per_100g": 30.6, "source": "BLS 4.0"},
      {"name": "Bolognese sauce", "weight_g": 150, "carbs_per_100g": 5.2, "source": "recipe"},
      {"name": "Apple juice", "carbs_g": 22, "source": "package label, 200 ml"}
    ]
  },
  "inputs": {
    "photos": ["photo-1.jpg", "photo-2.jpg"],
    "text": "Spaghetti Bolognese, großer Teller, ein Glas Apfelsaft",
    "text_detailed": "Spaghetti mit Hackfleischsoße, etwa zwei Kellen Nudeln, eine Kelle Soße, 0,2 l Apfelsaft"
  },
  "tags": ["home", "pasta"],
  "baselines": {"app": 85}
}
```

- `id` equals the folder name.
- `truth.method`: `weighed` (components weighed, values per 100 g looked up), `label` (packaged food
  counted from the label, e.g. two bars of a known weight) or `diary` (imported from the app's diary,
  where the entry was marked as weighed).
- Each item gives `carbs_g`, or `weight_g` with `carbs_per_100g` (available carbohydrates, without
  fiber, as on European labels). The truth is their sum.
- `inputs.photos` is written by `foodbench photos`. `text_source` (import only) says whether the text
  is the user's own words (`user`) or the description the app's agent saved after estimating
  (`app_description`), which can contain more than the user said.
- `baselines`: estimates made elsewhere, scored like an estimator (`baseline:<name>`).

Changing a text or photo invalidates that meal's stored estimates; changing only the truth re-scores
them without new calls.
