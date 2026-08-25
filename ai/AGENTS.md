# AGENTS.md (backend repo root)

## Required Reading Before Any Task

Before writing or modifying code, read these files in full:

1. `ai/project-background.md` — product goal, system boundary, implemented status, gaps, and roadmap
2. `ai/invariants.md` — hard rules, never violate these
3. `ai/backend-architecture.md` — layering rules for this repo
4. `ai/async-jobs.md` — training job queue rules
5. `ai/api-contract.md` — response format and contract rules
6. `ai/backend-context.md` — backend repo responsibilities, stack, and operational context
7. For auth work, read `routeMap/AUTH_BACKEND_DEV_DOC.md`.

Auth doc read command:

```bash
sed -n '1,260p' routeMap/AUTH_BACKEND_DEV_DOC.md
```

These files contain rules that are not inferable from the code itself.
Do not skip them because the task seems simple.

## Scope Of This File

This file only indexes the rules above. Do not duplicate their content here
and do not let it drift out of sync. If a rule changes, edit the file in
`ai/`, not this index.

## Spec References

Feature specs live in `routeMap/`. This file does not duplicate them either.
Check `routeMap/` for the relevant spec before implementing a feature.
