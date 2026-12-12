# זכותי: סוכן לבדיקת זכויות והטבות (אבן דרך 1: כלים ומצב. אבן דרך 2: גרף LangGraph)

פרויקט בקורס סוכני בינה מלאכותית. **כל הנתונים סינתטיים** (`data/rules.json`): ההטבות, הספים והסכומים בדויים.
הפלט הוא הערכה ראשונית לצורכי הדגמה בלבד.

מגישים: רזניק ניקיטה

commit מוגש באבן דרך 1: `3a2e0cc61ff5ef086aa4a1f0ab28dd4c69de7344`  
commit מוגש באבן דרך 2: `[להדביק כאן את מזהה ה-commit אחרי ה-push האחרון]`

## הרצה ב-Google Colab (חובה)

אבן דרך 2 (גרף LangGraph): [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Nikvai/zchuti-milestone1/blob/main/Milestone2_Graph_Colab.ipynb)

אבן דרך 1: [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Nikvai/zchuti-milestone1/blob/main/Milestone1_Agent_Colab.ipynb)

1. פתח את המחברת `Milestone2_Graph_Colab.ipynb` ב-Google Colab דרך הקישור שלעיל (מחברת אבן דרך 1 היא `Milestone1_Agent_Colab.ipynb`).
2. בסביבה נקייה, בחר **Runtime → Disconnect and delete runtime** (אם נדרש) ולאחר מכן **Runtime → Run all**.
3. המחברת משכפלת את המאגר, מתקינה את `requirements.txt`, מריצה `pytest -q` (מודל מדומה ללא מפתח API), ומריצה את הגרף: ארבעת המסלולים, עצירה וחידוש עם `thread_id`, והערכה. מודל אמיתי נטען רק אם מוגדר `ANTHROPIC_API_KEY` ב-Colab Secrets.


## הרצה מקומית

```
pip install -r requirements.txt
python -m pytest -q                 # כל הבדיקות, פקודה אחת, בלי מפתח ובלי שירות חיצוני
python -m src.evaluate              # 8 מקרי הבדיקה של ההצעה והמדד העיקרי
python -m src.compare_context       # השוואת הקשר מלא מול מצומצם
python -m src.make_traces           # יצירת קבצי העקבות של אבן דרך 1 ב-docs/traces/
python -m src.evaluate_graph        # אותם 8 מקרים על גרף LangGraph (אבן דרך 2)
python -m src.make_graph_traces     # עקבות ארבעת המסלולים ב-docs/traces_m2/ ותרשים הגרף docs/graph.mmd
```

## מבנה

```
src/tools.py            הכלים והחוזים שלהם (סכמות, אימות, הרשאות, ניסיונות חוזרים, timeout)
src/state.py            סכמת המצב, הפרדה בין שיחות, בניית הקשר (מלא / מצומצם)
src/agent.py            לולאת הסוכן, העקבות, רכיב ההחלטה המדומה ומתאם המודל האופציונלי
src/graph.py            אבן דרך 2: הסוכן כגרף LangGraph (State, Reducers, צמתים, קשתות מותנות, interrupt)
src/evaluate_graph.py   אבן דרך 2: 8 מקרי ההצעה על הגרף
src/make_graph_traces.py אבן דרך 2: עקבות ותרשים
src/mocks.py            כלי מדומה שנכשל זמנית (מסומן במפורש כמדומה)
src/evaluate.py         מקרי הבדיקה של ההצעה והמדד
src/compare_context.py  ההשוואה ברכיב 4
tests/                  בדיקות (pytest)
data/rules.json         נתונים סינתטיים
docs/milestone1.md      מסמך התיעוד של אבן דרך 1
docs/milestone2.md      מסמך התיעוד של אבן דרך 2: תרשים הגרף, מסלולים, עקבות והשוואה
docs/progress_report.md דוח התקדמות (אבן דרך 2)
docs/graph.mmd          תרשים הגרף (Mermaid)
docs/traces_m2/         עקבות ארבעת המסלולים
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

לולאת אבן דרך 1 (`src/agent.py`, `src/state.py`) נשארת במאגר להשוואה לגרף. הגרף משתמש באותם כלים (`src/tools.py`).
