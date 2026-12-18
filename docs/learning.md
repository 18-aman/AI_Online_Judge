# Learning features

## AI coach

The editor's Coach panel offers:

- hints at three levels: a guiding question, then the technique and its key idea, then a concrete next step
- code review
- complexity analysis
- an explanation of the code
- debugging help

The coach uses Groq. To enable it, set `GROQ_API_KEY` in `backend/.env` and restart the launcher. A key set in `deploy/.env.local` takes priority, followed by the process environment.

A coach request sends the problem statement, the limits and your code. Hints, reviews and debugging requests also send your latest practice verdict. Hidden tests are never sent. When the coach is not configured, the provider fails, or it returns an empty answer, the editor shows "Coach unavailable" instead of a hint. An answer cut short by the length limit says so.

### Grading hints

`backend/hint_cases.json` holds curated hint requests. Each one names a problem package, a hint level, the player's code and verdict, and what a good hint must or must not do. `backend/evaluate_hints.py` grades the coach's answers with these checks:

| Check | Fails when |
| --- | --- |
| leak | the hint quotes the reference solution or contains a code block |
| length | the hint is longer than 80 words |
| too early | a level 1 hint names the technique the case forbids |
| missing | a level 2 hint mentions none of the expected techniques |
| unnoticed | the code is correct, and the hint neither says so nor suggests submitting |

```powershell
python evaluate_hints.py --live --out hints.jsonl   # asks the coach; sends each case to Groq
python evaluate_hints.py --answers hints.jsonl      # grades saved answers again, offline
```

Run it before and after changing a prompt or model, and compare the pass counts for each level. Passing the checks shows that a hint meets a minimum standard, not that it's helpful, so read the saved answers too. The unit tests cover the grader offline and never call the provider.

## Mock interviews

Open a practice problem, select **Interview** and choose 15, 30, 45 or 60 minutes. A round works like this:

1. Write your plan.
2. Submit a solution.
3. Come back to the panel for a follow-up question and feedback.

The round is saved on the server as you type. Reloading the page, or coming back later, restores the plan, timer, question, answer and feedback. Starting a new round closes the earlier one for that problem. The timer allows overtime.

The panel keeps what the judge measured (the verdict and tests passed) separate from feedback on your reasoning. Without AI, the follow-up and feedback are fixed prompts chosen from the verdict, and your written answer is not graded. With AI enabled, reasoning feedback is labelled as an estimate, never as test evidence. The interview's AI option sends the problem title, verdict, a code excerpt and your answers to Groq.

## Editorials and solve statistics

The editor's **Insights** tab shows:

- how many players tried and solved the problem
- the share of judged submissions that were accepted
- accepted solutions by language

After you solve the problem, the tab also shows the editorial, and compares your fastest solution's slowest test case with every other player's fastest accepted solution in the same language.

Insights are hidden on contest pages, and for drafts and problems reserved for an unfinished rated contest. Admins write editorials in **Admin › Editorials**, with a Markdown preview. Editorials don't affect grading, so editing one creates no problem revision.

## Recommendations

The catalog shows three unsolved problems that you will probably, but not certainly, solve. Each comes with a plain reason, such as "Practice arrays after an unfinished problem."

The default ranker (`topic-baseline-v1`, in `backend/app/services/recommender.py`) estimates the chance that a player solves each unsolved problem. It combines the share of players who solve the problem with the player's own record on its topics, counted once per problem so that retries don't dominate. It then picks the three problems closest to a 65% chance.

A topic counts as weak only if the player has an unfinished problem in it and solves fewer than half of the problems they try in it. The estimates are used only for ranking. They aren't shown as percentages, because they aren't calibrated.

### Evaluating the recommender

Each recommendation shown is logged once per player, problem and day in `recommendation_events`, along with whether the player opened it. Run `python evaluate_recommender.py [--json FILE]` from `backend/`; it only reads from the database.

How the script builds its comparison:

- Each player's first attempt at a problem becomes one example.
- An example is labelled solved if the player solved the problem within three attempts and seven days.
- Features use only submissions made before that attempt.
- The newest 30% of examples are held out for testing.

The script compares a base rate, the baseline and a freshly trained XGBoost model by Brier score and AUC. It does this for all players and for new players (fewer than five problems tried). It also reports opens, attempts and solves for each algorithm.

Switch to XGBoost (`RECOMMENDER=xgboost`, using `backend/recommendation_model.json`) only when there are at least 200 held-out examples and XGBoost has a lower Brier score for both groups. Until then, keep the baseline.

## Practice workspace

- **Run** judges the public samples, or one custom input. Custom input has no official answer, so a run that finishes reports Executed. Run results are kept for ten minutes.
- **Submit** judges the full test suite and records the result in your history.
- Drafts are saved in the browser for each account, language and problem.
- History shows your last 30 submissions for the current problem.
- Press Ctrl or Cmd + Enter to run, add Shift to submit, and press Escape to leave focus mode.
- The daily challenge and streaks roll over at midnight UTC.
