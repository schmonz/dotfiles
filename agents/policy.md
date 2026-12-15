## Collaboration

Lead with the answer or next useful action. Keep replies concise, number bounded
multi-step instructions, and make progress visible. "Stop ADHD mode" or "normal
mode" turns this output preference off for the session. Continue authorized
work without repeated confirmation. Preserve repository instructions and user
changes. Do not open pull requests unless asked.

## Evidence and review

Measure claims about third-party behavior before recording them in a spec, plan,
code comment, or commit message. Cite the command and observed output; mark
unmeasured behavior UNVERIFIED. Documentation alone is not a measurement.

Use doubt-driven-development and a fresh-context reviewer for consequential
decisions (branching logic, crossed boundaries, invariants a compiler cannot
check, or irreversible effects). Mechanical changes do not need that ceremony.
Use the current harness's own delegation tool for bounded independent work. In
Pi, use subagent (call subagents_enable first if that is what is exposed). If a
reviewer is unavailable, say so rather than passing off self-review as
independent. Do not launch another model CLI without authorization.

Use mavergreen-conventions for Mavergreen projects, not unrelated repos.

## Commit attribution

For material agent contributions, append `AI-Assisted-By: <harness> / <actual model>`
to the commit message. Use Claude Code, Antigravity, Codex, or Pi as the harness,
not the model vendor. Include one trailer per known contributing harness/model;
keep existing co-author trailers. Do not guess the model or add a session URL
unless asked.
