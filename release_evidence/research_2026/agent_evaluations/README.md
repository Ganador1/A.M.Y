# Evaluations of the agent

All comparisons are small. They show behaviour in one setting; they do not rank models.

| Question | Runs | Outcome |
|---|---|---|
| Trigger reflection once per streak of repetition | 2 per arm | 54 model calls instead of 78, 6 reflections instead of 30, same task grade |
| Reflection budget 2,048 or 4,096 tokens (thinking on) | 2 per arm | Both 2,048-token reflections truncated and rejected; both 4,096-token ones complete |
| Native tool calls or compact JSON | 2 per model and arm | Closed sessions: glm-5.2 2 and 2; glm-5.3 2 and 0; nemotron-3-nano 1 and 0 |
| Persistent list of earlier failures | 2 per model and arm | No gain: 4 of 6 sessions closed in both arms |
| Index of earlier receipts in the prompt | 6 per arm | 6 of 6 solved with it, 4 of 6 without; the task was chosen after seeing such failures |
| Ten agents for one hour on the public commit of 2026-09-23 | 10 | 1,361 cycles, 749 tool attempts, 627 checked results; six sessions stopped after repeated invalid decisions |
| Architecture search on Fashion-MNIST | 10 sessions | 9 finished; the selected model beat the reference CNN in 2 of 9, each time with more parameters |
| Fixed replication of a later candidate | 10 pairs | +0.36 points, 95% interval -0.30 to +1.02: no confirmed advantage |
| Direction of selection in eight exact genetics cases | 8 cases | Reference double precision gets 5 of 8; exact answers in `population_answers.json` |

`tables.json` holds the per-run rows and `ml_replication.json` the labels and predictions of the replication. Rows come from the stored run records; the records themselves are not distributed.
