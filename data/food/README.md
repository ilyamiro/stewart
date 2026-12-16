# foods.db

The foods that `stewart --food` (`plugins/food/food.py`) knows, per 100 g, built by `scripts/build_foods.py` from:

| `source` | Database | Licence |
| :--- | :--- | :--- |
| `frida` | [The Danish Food Composition Database](https://fcdb.fooddata.dk), version 6.1, May 2026, National Food Institute, Technical University of Denmark, [doi:10.11583/DTU.32312844](https://doi.org/10.11583/DTU.32312844) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `usda` | [USDA FoodData Central](https://fdc.nal.usda.gov), Food and Nutrient Database for Dietary Studies, October 2024: cooked food and dishes, which the Danish one has few of | public domain (CC0) |
| `off` | [Open Food Facts](https://openfoodfacts.org), December 2026: products sold in Denmark, and Lidl's in other countries | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |

Changed from the originals: only some nutrients and foods are kept, carbohydrates are always without fibre, salt is
calculated from sodium where it is not given, and products whose label contradicts itself are left out. `foods.db` is
available under the ODbL 1.0.
