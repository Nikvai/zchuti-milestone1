# זכותי: סוכן לבדיקת זכויות והטבות (אבן דרך 1: כלים ומצב)

פרויקט בקורס סוכני בינה מלאכותית. **כל הנתונים סינתטיים** (`data/rules.json`): ההטבות, הספים והסכומים בדויים.
הפלט הוא הערכה ראשונית לצורכי הדגמה בלבד.

מגישים: [רזניק ניקיטה]  |  commit מוגש: `[3a2e0cc61ff5ef086aa4a1f0ab28dd4c69de7344]`
 
 ## הרצה ב-Google Colab (חובה)

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Nikvai/zchuti-milestone1/blob/main/Milestone1_Agent_Colab.ipynb)

1. פתח את המחברת `Milestone1_Agent_Colab.ipynb` ב-Google Colab דרך הקישור שלעיל.
2. בסביבה נקייה, בחר **Runtime → Disconnect and delete runtime** (אם נדרש) ולאחר מכן **Runtime → Run all**.
3. המחברת משכפלת את המאגר, מתקינה את `requirements.txt`, מריצה `pytest -q` (מודל מדומה ללא מפתח API), ומריצה את הדגמת הסוכן, הכשל הזמני, ההערכה והשוואת ההקשר.


## הרצה מקומית

```
pip install -r requirements.txt
python -m pytest -q                 # כל הבדיקות, פקודה אחת, בלי מפתח ובלי שירות חיצוני
python -m src.evaluate              # 8 מקרי הבדיקה של ההצעה והמדד העיקרי
python -m src.compare_context       # השוואת הקשר מלא מול מצומצם
python -m src.make_traces           # יצירת קבצי העקבות ב-docs/traces/
```

## מבנה

```
src/tools.py            הכלים והחוזים שלהם (סכמות, אימות, הרשאות, ניסיונות חוזרים, timeout)
src/state.py            סכמת המצב, הפרדה בין שיחות, בניית הקשר (מלא / מצומצם)
src/agent.py            לולאת הסוכן, העקבות, רכיב ההחלטה המדומה ומתאם המודל האופציונלי
src/mocks.py            כלי מדומה שנכשל זמנית (מסומן במפורש כמדומה)
src/evaluate.py         מקרי הבדיקה של ההצעה והמדד
src/compare_context.py  ההשוואה ברכיב 4
tests/                  בדיקות (pytest)
data/rules.json         נתונים סינתטיים
docs/milestone1.md      מסמך התיעוד
docs/ai_usage.md        נספח שימוש ב-AI
docs/traces/            קבצי עקבות של הרצות אמיתיות
```

## הכלים (מתוך טבלת הכלים בהצעה)

| כלי | סוג | אישור |
|---|---|---|
| `check_policy_rules` | קריאה | לא |
| `verify_user_eligibility` | חישוב (כללים בקוד) | לא |
| `generate_rights_report` | חישוב (טקסט בלבד, לא שולח ולא שומר) | לא |

לכל כלי חוזה מפורש (שם, תיאור, סכמת קלט וסכמת פלט) בתוך `src/tools.py`.
