# Hosted AI usage limits

Status: implemented, not yet switched on. Hosted AI stays off until the server runs with `LLM_PROVIDER=openai`.

## Goal

When Session Smith pays for generation, no user or bug can run up an unbounded bill.

## What counts

A request is **hosted** when it uses the server's own OpenAI key. Only hosted requests are limited.

| Request | Limited? |
|---|---|
| Notes extraction, session prep, world build on the server key | Yes |
| The same with the user's own key (BYOK) | No: they pay |
| Demo provider | No: it is free |
| Saving notes without extraction, reviews, edits, exports | No: no AI call |

## Limits

| Limit | Setting | Default |
|---|---|---|
| Spend per user per calendar month (UTC) | `HOSTED_USER_MONTHLY_USD` | 1.00 |
| Spend across all users per calendar month | `HOSTED_GLOBAL_MONTHLY_USD` | 20.00 |
| AI requests per user per minute | `HOSTED_USER_REQUESTS_PER_MINUTE` | 5 |

The defaults are starting guesses, not prices. Setting a spend limit to `0` blocks all hosted generation.

## How a request is charged

1. **Reserve.** Before any AI call, an estimate is held against the user and the global total: extraction $0.02, session prep $0.05, world build $0.25. If it does not fit under a limit, the request is refused with HTTP 429 and nothing is saved.
2. **Settle.** When the job succeeds, the estimate is replaced by the cost recorded in `usage_events`.
3. **Failures** are charged the larger of the estimate and the recorded cost, because a provider may bill a call whose result we rejected.
4. A job interrupted by a restart keeps its reservation.

Checks and reservations run under a database lock, so simultaneous requests cannot both take the last of an allowance. Charges are kept in `ai_charges` and survive campaign deletion.

## What the user sees

| Code | Meaning |
|---|---|
| `ai_limit_rate` | Too many requests in a minute; wait and retry |
| `ai_limit_user` | Monthly allowance used up; resets on the 1st, or connect your own key |
| `ai_limit_global` | Hosted AI is paused for everyone this month |

`GET /v1/usage` returns the signed-in user's spend, limit and reset time. No screen shows it yet.

## Adjusting

Set the variables in the server's `.env` and recreate the `api` container. To see spend this month:

```sql
SELECT user_id, round(sum(coalesce(actual_usd, reserved_usd))::numeric, 4)
FROM ai_charges
WHERE created_at >= extract(epoch FROM date_trunc('month', now()))
GROUP BY user_id;
```

## Limits of this design

- Costs are estimates from the price table in `backend/llm_provider.py`. Keep it current, and also set a budget or alerts in the OpenAI account.
- A job costing more than its estimate can pass a limit by the difference.
- One allowance applies to everyone. Plans, payments and per-user overrides come later.
- Sign-ups are not restricted here: many new accounts can each use an allowance, up to the global cap. Verified email (Firebase) should be on before hosted AI is.
