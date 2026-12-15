"""
What the user ate, see utils/food.py. How much it was is answered here; logging it takes understanding, so the agent,
which is told how along with the requests about food, does that.
"""
import re
from datetime import date, datetime, timedelta

from api import app
from utils import food

# A request is about food if a word in it begins with one of these, or is one of WHOLE.
ABOUT = ("съел", "съем", "поел", "доел", "выпил", "скушал", "покушал", "кушал", "перекус", "завтрак", "позавтрак", "обед",
         "пообед", "ужин", "поужин", "калори", "килокалор", "ккал", "белк", "углевод", "витамин", "грамм", "порци",
         "стакан", "тарел", "кусок", "куск", "кусоч", "ложк",
         "drank", "breakfast", "lunch", "dinner", "snack", "slice", "portion", "calori", "kcal", "protein", "carb",
         "vitamin", "gram", "nutri")
WHOLE = {"ел", "ем", "пил", "жиров", "жиры", "had", "ate", "eat", "eaten", "eating", "fat"}
HOW = """What the user says they ate or drank, log at once, all of it in one command:
stewart --food add [--at 'YYYY-MM-DD HH:MM'] 'NAME / DANISH NAME|GRAMS|KCAL|PROTEIN|FAT|CARBS|BRAND OR SHOP' ...
One argument per food: 'boiled rice / kogte ris|350|130|2.7|0.3|28|Lidl' 'fried pork / stegt svinekød|200|240|27|14|0'. Always the plain names in English and Danish. KCAL to CARBS: your estimates per 100 g of it as eaten (rice and pasta boiled, meat cooked, unless they say it was weighed raw); better values are looked up with them. Estimate the grams they do not say. The last field only for a product of a brand or shop. --at only if it was not now.
Then say the calories of it and of the day.
To correct one: stewart --food remove ID, and add it again. Other days, vitamins and minerals: stewart --food show YYYY-MM-DD [YYYY-MM-DD]"""


@app.action
def calories(command, **_):
    day = command.parameters["day"]
    foods = food.eaten(date.today() - timedelta(days=day == "yesterday"))
    if not foods:
        app.show(detail="none logged")
        app.say(app.locales.translate("food", f"none.{day}"))
        return
    kcal, protein, fat, carbs = (round(value) for value in food.total(foods, food.MAIN).values())
    app.show(detail=f"{kcal} kcal")
    app.say(app.locales.translate("food", f"some.{day}", kcal=kcal, protein=protein, fat=fat, carbs=carbs))


@app.agent_notes
def notes(request: str) -> str:
    if not any(word.startswith(ABOUT) or word in WHOLE for word in re.findall(r"\w+", request.lower())):
        return ""
    today = food.eaten(date.today())
    logged = "; ".join(f"{one['at'][11:]} {one['name']} {one['grams']:g} g, {one['kcal']:.0f} kcal (id {one['id']})" for one in today)
    total = ", ".join(f"{name} {value:g}" for name, value in food.total(today, food.MAIN).items())
    return f"Now: {datetime.now():%A %Y-%m-%d %H:%M}\n{HOW}\nLogged today: {f'{logged}. Total: {total}' if today else 'nothing'}"
