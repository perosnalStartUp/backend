# Async Training Jobs

- Training jobs must be idempotent: resubmitting the same job_id must not
  produce a duplicate LoRA adapter.
- The job state machine is fixed: queued -> running -> succeeded/failed.
  Do not add new states without an explicit discussion first.
- Failed jobs must record a failure reason. Never silently retry and
  swallow the exception.
- Retraining cadence (quarterly vs. monthly) is still being validated —
  read it from config, never hardcode a specific cadence value in code.
