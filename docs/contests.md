# Contests

Admins schedule contests in the Contests tab. Only submissions made through the contest link during the event count.

## Modes

- **Practice** (the default): never changes ratings. The AI coach, discussions and the other practice features stay available.
- **Rated**: must be scheduled before it starts. Its problems are hidden from players until the contest ends: from the catalog, recommendations, the daily challenge, every problem endpoint, the AI coach and comments. Contestants reach them only through the contest while it is live. The scheduler rejects a problem that a player has already submitted to, or that another unfinished rated contest has reserved. Create rated-contest problems as drafts.

Scheduling pins each contest problem to its current revision. Contest runs, submissions and the contest statement use that revision, so editing a problem later never changes how a contest is graded.

## Scoring and live standings

- Each solved task earns 100 points, once.
- Each failed attempt before solving a task adds 20 penalty minutes.
- Players with equal scores share a rank.

Standings update live. The contest page holds a server-sent event stream (`/contests/{id}/standings/stream`), and the server sends new standings when a contest verdict, finalisation or correction is committed. It also rechecks every 15 seconds in case a notice is missed. Streams authenticate with the session token, hold no database connection while idle, and reconnect after 10 minutes or a dropped connection.

## Finalisation and ratings

Results move through Upcoming → Live → Awaiting results → Final. The dispatcher finalises a contest once it has ended and every contest submission has a verdict. Finalising writes a results snapshot and, for rated contests, one rating change per player.

Ratings start at 1200 and use averaged pairwise Elo changes with K = 32 (`elo-pairwise-v1`). Each contest is finalised once, and rated contests are finalised in chronological order. `/ratings` reads the rating ledger.

Submissions that failed for infrastructure reasons block finalisation. Either retry them (`POST /admin/submissions/{id}/retry`) or force finalisation from the contest page, which is recorded in the audit log.

## Corrections

To correct a finalised contest after fixing a bad test:

1. On the contest page, open **Results administration** and choose **Rejudge all**. This doesn't change any score.
2. Wait for the rejudges to finish.
3. Choose **Apply rejudged verdicts** and give a reason.

The correction recomputes that contest and replays the ratings of every later rated contest, in one transaction. Official submission verdicts never change, and each correction keeps its before and after results in the audit log.

## Similarity review

After a contest ends, **Results administration › Find similar submissions** compares each player's latest submission with others for the same problem revision and language. It never compares across contests, problems or languages.

The method (`winnow-jaccard-v1`) ignores comments, formatting and variable names, removes the language starter template, and skips programs under 40 tokens. Pairs scoring 60% or more become reports.

A report is a lead for a person to review, not proof: standard algorithms and short tasks can match legitimately. Reports never change verdicts, scores or ratings, and only admins can see them. They reference submissions rather than copying the source, and every view, dismissal and follow-up is logged. Any enforcement is a separate, manual decision.
