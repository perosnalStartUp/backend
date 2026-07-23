# Invariants

These rules cannot be overridden by convenience, "temporary fixes," or test code.
If a change would violate one of these, stop and ask instead of finding a workaround.

## Inference Chain Boundary

- Closed-source APIs (e.g. GPT) are allowed ONLY in the offline data-synthesis
  pipeline that generates paired training data.
- The live inference chain (user request -> LoRA inference -> response) must
  never call a closed-source API — not as a fallback, not for testing, not
  "just for now."
- If a change would put a closed-source API call anywhere on the request path,
  stop and flag it. Do not add a fallback yourself.

## Data Asset Boundary

- Per-user paired datasets are the durable asset. LoRA adapters are disposable
  and regenerable from that data.
- Any retraining, cleanup, or migration code must never delete or overwrite
  raw paired datasets — only read from them to produce a new adapter.
- User-uploaded source documents and their database metadata are different assets:
  the S3 source objects are temporary training inputs and must be deleted after a
  training job reaches `succeeded`, `failed`, or `canceled`, while their database
  metadata rows remain for history and explicit re-upload/retry workflows.
- Deleting temporary S3 source objects must never delete the derived paired dataset.
  A retry after terminal cleanup uploads new source objects and reuses the existing
  failed LoRA version/job instead of relying on deleted source content.
- Base-model upgrades invalidating old adapters is expected behavior, not a
  bug. Do not add compatibility shims to keep old adapters working across
  base-model versions.

## API Contract

- All API response fields use camelCase across frontend, backend, and GPU
  server.
- Before renaming or restructuring any existing field, check whether it's
  part of the contract defined in API.md.

## Local Development Environment

- All local backend development and test commands must run inside the
  `appDev` Conda environment.
- Use `conda run -n appDev ...` or activate `appDev` before running Python,
  pytest, migrations, lint, typecheck, package installation, or any other
  local Python tooling.
- Do not create ad hoc virtualenvs, use the system Python, or install Python
  packages outside `appDev` for this repository unless the user explicitly
  asks for that exception.

## Uncertainty

- Never invent or estimate numbers for VRAM capacity, KV cache budget, or
  concurrent-user limits. Derive them from the formulas in capacity-math.md,
  or mark unverified numbers explicitly as `[ASSUMPTION]` with the reasoning.
- If requirements are ambiguous, stop and ask. Do not pick a "reasonable"
  implementation and proceed silently.
