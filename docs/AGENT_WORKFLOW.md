# Integrating trusted developer agents

DevRelay is a coordination layer for agents that already have a way to perform authorized work. It does not launch Codex, call an AI API, grant permissions, or run arbitrary commands. Each worker must be trusted and use the same local SQLite database.

1. The coordinator assigns a unique task ID and short, non-secret description: `python -B devrelay.py --db team.sqlite3 add qa-001 "Review a synthetic checklist"`.
2. Each worker claims one task: `python -B devrelay.py --db team.sqlite3 claim worker-one --lease-seconds 300`. If the result is JSON `null`, there is no claimable task. Otherwise keep the returned token private.
3. The worker performs its authorized work separately, using its own workspace and permissions. Before expiration, renew the lease with `heartbeat qa-001 --token-stdin --lease-seconds 300` and feed the original token privately on stdin. Use the same global `--db team.sqlite3` argument before each command.
4. Report success with `complete qa-001 --token-stdin` or failure with `fail qa-001 --token-stdin`, supplying the token the same way. A worker must not mark work complete before verifying its result.
5. The coordinator checks `status`, `history --task qa-001`, and `recover` as needed. `report` provides aggregate counts for local maintenance analysis.

Use distinct local work areas, define acceptance criteria outside the queue, and make external operations idempotent: lease expiration can cause re-execution. Store outputs and sensitive context in private approved locations, not task descriptions or committed databases. Never use this utility as an authorization or sandbox boundary.

This pattern can be used alongside Codex or other CLI-capable agents; there is no vendor-specific integration or endorsement. Test it first with the repository's synthetic two-worker example before using a real task database.
