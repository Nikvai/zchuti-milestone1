# זכותי: מסמך תיעוד לאבן דרך 2 (גרף LangGraph)

מגישים: [שם ראשון], [שם שני]

## 1. הגרף

הלולאה מאבן דרך 1 הומרה ל-`StateGraph` ב-`src/graph.py`. הלוגיקה זהה: אותם שלושה כלים, אותם חוקי זכאות, אותן הגבלות. מה שהשתנה הוא הדרך שבה הזרימה מתוארת: צמתים וקשתות במקום `for` ו-`if`.

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	intake(intake)
	guard(guard)
	decide(decide)
	apply_profile(apply_profile)
	tools(tools)
	ask_user(ask_user)
	reject_action(reject_action)
	finalize(finalize)
	refuse(refuse)
	stop_failure(stop_failure)
	stop_budget(stop_budget)
	stop_clarify(stop_clarify)
	__end__([<p>__end__</p>]):::last
	__start__ --> intake;
	apply_profile -.-> decide;
	apply_profile -.-> stop_budget;
	ask_user -.-> decide;
	ask_user -.-> stop_budget;
	decide -.-> apply_profile;
	decide -.-> ask_user;
	decide -.-> finalize;
	decide -.-> reject_action;
	decide -.-> stop_clarify;
	decide -.-> tools;
	guard -.-> decide;
	guard -.-> refuse;
	intake --> guard;
	reject_action -.-> decide;
	reject_action -.-> stop_budget;
	tools -.-> decide;
	tools -.-> stop_budget;
	tools -.-> stop_failure;
	finalize --> __end__;
	refuse --> __end__;
	stop_budget --> __end__;
	stop_clarify --> __end__;
	stop_failure --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

קווים מקווקווים הם קשתות מותנות. קווים רציפים הם קשתות קבועות.

### State (`AgentState`, מסוג `TypedDict`) ו-Reducers

| שדה | Reducer | למה |
|---|---|---|
| `messages` | `operator.add` | ההיסטוריה רק גדלה: כל צומת מוסיף הודעות |
| `asked_fields` | `operator.add` | רשימת השאלות שכבר נשאלו, כדי לא לשאול פעמיים |
| `tool_log` | `operator.add` | שורה אחת לכל קריאה לכלי (כלי, הצלחה, ניסיונות) |
| `profile` | `merge_dict` | שדות חדשים דורסים ישנים, והשאר נשמר |
| `verified` | `merge_or_reset` | תוצאה לכל הטבה נוספת; `None` מנקה הכול כשהפרופיל השתנה |
| שאר השדות (`rules`, `report`, `steps`, `status`...) | ללא (הכתיבה האחרונה קובעת) | ערכים בודדים |

### צמתים לפי תפקיד

| צומת | תפקיד | מי מחליט |
|---|---|---|
| `intake` | רושם את הודעת המשתמש ומאפס שדות של הריצה | קוד |
| `guard` | חוסם בקשות לפעולה ("תגיש", "שלח") לפני כל קריאה למודל | קוד |
| `decide` | מציע פעולה אחת: עדכון פרופיל, כלי, שאלה או תשובה | מודל (מדומה כברירת מחדל) |
| `apply_profile` | מאמת מול הסכמה וממזג את השדות שהמודל חילץ | קוד |
| `tools` | מאמת, מאשר ומריץ כלי (ניסיונות חוזרים, timeout), ומעדכן את המצב | קוד |
| `ask_user` | שואל שאלת הבהרה אחת ב-`interrupt()` וממשיך אחרי הקלט | משתמש |
| `reject_action` | מטפל בפעולה לא תקינה שהמודל הציע | קוד |
| `finalize`, `refuse`, `stop_failure`, `stop_budget`, `stop_clarify` | חמש דרכים לסיים ריצה | קוד |

### קשתות מותנות, לולאה ותקציב

- `route_guard`: חסימה (`refuse`) או המשך (`decide`).
- `route_action`: לפי סוג הפעולה שהמודל הציע: `finalize`, `apply_profile`, `tools`, `ask_user`, `stop_clarify` (מגבלת 3 שאלות) או `reject_action`.
- `route_after_tools`: כשל בכלי מוביל ל-`stop_failure`, אחרת ל-`gate`.
- **לולאת מודל–כלים:** `decide` → `tools` → `gate` → `decide`.
- **תקציב צעדים (`gate`):** לפני כל החלטה חדשה, אם `steps >= max_steps` (10) הריצה מסתיימת ב-`stop_budget`. המונה סופר החלטות בין שתי קלטים אנושיים: הוא מתאפס בתחילת ריצה חדשה וגם אחרי תשובה לשאלת הבהרה.
- **תנאי סיום:** `finalize` (תשובה), `refuse` (מחוץ להרשאות), `stop_failure` (כשל בכלי), `stop_budget`, `stop_clarify`.
- כל הכלים מאבן דרך 1 משולבים בצומת `tools`: `check_policy_rules`, `verify_user_eligibility`, `generate_rights_report`. האכיפה בקוד נשמרה: הפרופיל והדוח נלקחים מה-state ולא מהארגומנטים שהמודל הציע.

## 2. ארבעת המסלולים ובדיקות אוטומטיות

הבדיקות ב-`tests/test_graph.py`, ורצות בפקודה אחת (`python -m pytest -q`) עם מודל מדומה.

| מסלול | מה קורה | בדיקה |
|---|---|---|
| 1. נתונים קיימים | 7 צעדים, `finalize`, שלוש הטבות | `test_path1_success_runs_the_model_tools_loop_in_seven_steps` |
| 2. מידע חסר | עצירה ב-`interrupt` עם שאלה על הכנסה, חידוש עם `Command(resume="4000")`, שאלה נוספת על תעסוקה, חידוש ושיוך סופי | `test_path2_missing_information_pauses_with_interrupt_and_continues_after_input` ושלוש בדיקות נוספות |
| 3. כשל זמני | שני כשלים ואז הצלחה (3 ניסיונות), או עצירה מבוקרת אחרי 3 ניסיונות. כשל קבוע לא נוסה שוב | `test_path3_*` (שלוש בדיקות) |
| 4. מיצוי תקציב | `max_steps=3` נעצר ב-`stop_budget`; לולאה אינסופית נעצרת אחרי 10 צעדים | `test_path4_*` (שתי בדיקות) |

בנוסף: `test_graph_gives_the_same_eligibility_as_the_milestone_1_loop` מוכיחה שהגרף נותן בדיוק אותה זכאות כמו לולאת אבן דרך 1 על שישה פרופילים, ו-8 מקרי הבדיקה מההצעה עוברים גם על הגרף (`python -m src.evaluate_graph`).

## 3. עקבות, checkpointer ו-thread_id

- **עקבות:** `GraphSession` מקליט כל ריצה מתוך `graph.stream(..., stream_mode="updates")`: רצף הצמתים והשינוי שכל צומת עשה ב-state. הקבצים ב-`docs/traces_m2/` נוצרו מהרצות אמיתיות של `python -m src.make_graph_traces`: `01_success`, `02_missing_info_interrupt_resume`, `03a_transient_failure_recovered`, `03b_transient_failure_controlled_stop`, `04_step_budget_exhausted`.
- **עצירה וחידוש:** הגרף מקומפל עם `InMemorySaver`. אחרי `interrupt()` המצב נשמר תחת ה-`thread_id`. בקובץ `02_...` הגרף נבנה מחדש כאובייקט חדש עם אותו checkpointer, והריצה חודשה מהנקודה שבה נעצרה. הבדיקה: `test_path2_pause_and_resume_survive_rebuilding_the_graph_with_the_same_checkpointer`.
- **שתי שיחות נפרדות:** `docs/traces_m2/05_two_threads.json` מראה שני `thread_id` על אותו גרף עם פרופילים וסטטוסים שונים. הבדיקה: `test_two_threads_do_not_mix`.

## 4. השוואה למימוש משיעור 4 (לולאת אבן דרך 1, ב-`src/agent.py`)

**מה שונה.** הלולאה `for round in range(max_rounds)` והשרשרת `if kind == ...` ב-`Agent.handle_message` הפכו לצמתים (`decide`, `tools`, `apply_profile`...) ולקשתות מותנות. אובייקט `ConversationState` ו-`SessionStore` הוחלפו ב-`AgentState` וב-checkpointer לפי `thread_id`. שאלת הבהרה כבר לא מחזירה סטטוס `clarify` לקורא: הריצה נעצרת בתוך הגרף ב-`interrupt()` ומתחדשת עם `Command(resume=...)`. תקציב הצעדים הפך משדה `range` לשדה `steps` ב-state ולקשת `gate`.

**מה התפשט.** הלוגיקה שישבה בפונקציה אחת מתפרסת על 12 צמתים וארבע פונקציות ניתוב, ומי שרוצה להבין ריצה אחת חייב לעקוב אחרי הקשתות. גם עדכון המצב התפצל: הכללים של מיזוג הפרופיל ושל איפוס `verified` נמצאים עכשיו ב-reducers וב-`profile_delta`, רחוק מהצומת שמפעיל אותם. מצד שני, כל תפקיד מופרד ובר-בדיקה בנפרד, והתרשים נוצר מהקוד עצמו.

**מה התעקב.**
1. תקציב הצעדים נצבר גם אחרי חידוש, ולכן מסלול עם שתי שאלות הבהרה נעצר ב-`budget_exhausted`. נמצא בריצה הראשונה ותוקן: המונה מתאפס אחרי כל קלט אנושי. הבדיקה `test_the_budget_counts_decisions_between_human_inputs_only` שומרת על התיקון.
2. אחרי חידוש הצומת `ask_user` רץ שוב מההתחלה, ולכן כל מה שלפני `interrupt()` חייב להיות בלי תופעות לוואי.
3. `None` כאיפוס ב-reducer של `verified` הוא מוסכמה שצריך להכיר, והתוצאה של `invoke` מכילה את המפתח `__interrupt__`, ולכן נוסף העטיפה `GraphSession`.
4. ברירת המחדל של `recursion_limit` נמוכה מכדי לשרת לולאה ארוכה, והוגדר `100` כרשת ביטחון נוספת מעל התקציב האמיתי.

## 5. הרצה

```
pip install -r requirements.txt
python -m pytest -q                       # כל הבדיקות
python -m src.evaluate_graph              # 8 מקרי ההצעה על הגרף
python -m src.make_graph_traces           # עקבות ותרשים
```

מחברת Colab: `Milestone2_Graph_Colab.ipynb`. כברירת מחדל רכיב החלטה מדומה. רכיב עם מודל אמיתי נטען רק אם מוגדר `ANTHROPIC_API_KEY` (Secrets). **החיבור של המודל האמיתי לגרף (`decider_to_fn`) לא נבדק.**

## 6. מגבלות ידועות

- רכיב ההחלטה המדומה מבין רק ניסוחים פשוטים בעברית (ביטויים רגולריים).
- `InMemorySaver` שומר בזיכרון התהליך בלבד: המצב אובד בסגירת התהליך. שמירה קבועה (למשל SQLite) לא מומשה.
- ה-timeout של הכלים נאכף בשרשור שממשיך לרוץ ברקע אחרי חריגה.
- הנתונים סינתטיים והפלט אינו ייעוץ.
