-- User voice/style sets, LoRA versions, temporary training file lists, and GPU training jobs.

CREATE TABLE IF NOT EXISTS voice_lora_sets (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
  active_lora_id uuid,
  set_name text NOT NULL,
  set_status text NOT NULL DEFAULT 'active',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT voice_lora_sets_name_not_blank CHECK (length(trim(set_name)) > 0),
  CONSTRAINT voice_lora_sets_status_valid CHECK (set_status IN ('active', 'inactive', 'deleted')),
  CONSTRAINT voice_lora_sets_user_name_unique UNIQUE (user_id, set_name)
);

DROP TRIGGER IF EXISTS trg_voice_lora_sets_updated_at ON voice_lora_sets;

CREATE TRIGGER trg_voice_lora_sets_updated_at
BEFORE UPDATE ON voice_lora_sets
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();

CREATE TABLE IF NOT EXISTS loras (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  set_id uuid NOT NULL REFERENCES voice_lora_sets(id) ON DELETE CASCADE,
  base_model_id uuid NOT NULL REFERENCES models(id) ON DELETE RESTRICT,
  base_model_name text,
  version integer NOT NULL,
  lora_name text NOT NULL,
  display_version text NOT NULL,
  lora_status text NOT NULL DEFAULT 'created',
  description text,
  save_path text,
  artifact_version text,
  artifact_sha256 text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT loras_version_positive CHECK (version > 0),
  CONSTRAINT loras_name_not_blank CHECK (length(trim(lora_name)) > 0),
  CONSTRAINT loras_display_version_not_blank CHECK (length(trim(display_version)) > 0),
  CONSTRAINT loras_status_valid
    CHECK (
      lora_status IN ('created', 'queued', 'running', 'succeeded', 'failed', 'canceled', 'deleted')
    ),
  CONSTRAINT loras_artifact_identity_paired
    CHECK ((artifact_version IS NULL) = (artifact_sha256 IS NULL)),
  CONSTRAINT loras_artifact_sha256_valid
    CHECK (artifact_sha256 IS NULL OR artifact_sha256 ~ '^[0-9a-f]{64}$'),
  CONSTRAINT loras_set_version_unique UNIQUE (set_id, version)
);

ALTER TABLE voice_lora_sets
  DROP CONSTRAINT IF EXISTS voice_lora_sets_active_lora_id_fkey;

ALTER TABLE voice_lora_sets
  ADD CONSTRAINT voice_lora_sets_active_lora_id_fkey
  FOREIGN KEY (active_lora_id) REFERENCES loras(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_loras_set_id ON loras(set_id);
CREATE INDEX IF NOT EXISTS idx_loras_base_model_id ON loras(base_model_id);
CREATE INDEX IF NOT EXISTS idx_loras_status ON loras(lora_status);

DROP TRIGGER IF EXISTS trg_loras_updated_at ON loras;

CREATE TRIGGER trg_loras_updated_at
BEFORE UPDATE ON loras
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();

-- A LoRA has at most one file batch. Query by source_file_lists.lora_id for the LoRA info page.
CREATE TABLE IF NOT EXISTS source_file_lists (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  lora_id uuid NOT NULL UNIQUE REFERENCES loras(id) ON DELETE CASCADE,
  upload_time timestamptz NOT NULL DEFAULT now(),
  file_count integer NOT NULL DEFAULT 0,

  CONSTRAINT source_file_lists_file_count_nonnegative CHECK (file_count >= 0)
);

CREATE TABLE IF NOT EXISTS source_files (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  file_list_id uuid NOT NULL REFERENCES source_file_lists(id) ON DELETE CASCADE,
  file_name text NOT NULL,
  file_path_local text,
  file_path_server text,
  file_size bigint,
  file_status text NOT NULL DEFAULT 'uploaded',
  upload_time timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz,

  CONSTRAINT source_files_name_not_blank CHECK (length(trim(file_name)) > 0),
  CONSTRAINT source_files_size_nonnegative CHECK (file_size IS NULL OR file_size >= 0),
  CONSTRAINT source_files_status_valid CHECK (file_status IN ('uploaded', 'deleted', 'error'))
);

CREATE INDEX IF NOT EXISTS idx_source_files_file_list_id ON source_files(file_list_id);

CREATE TABLE IF NOT EXISTS source_upload_batches (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
  status text NOT NULL DEFAULT 'presigned',
  dataset_s3_uri text,
  created_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz,

  CONSTRAINT source_upload_batches_status_valid
    CHECK (status IN ('presigned', 'completed', 'error'))
);

CREATE INDEX IF NOT EXISTS idx_source_upload_batches_user_id
  ON source_upload_batches(user_id);

CREATE TABLE IF NOT EXISTS source_upload_files (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  batch_id uuid NOT NULL REFERENCES source_upload_batches(id) ON DELETE CASCADE,
  file_name text NOT NULL,
  file_size bigint,
  content_type text,
  sha256 text,
  object_key text NOT NULL UNIQUE,
  file_status text NOT NULL DEFAULT 'presigned',
  created_at timestamptz NOT NULL DEFAULT now(),
  uploaded_at timestamptz,

  CONSTRAINT source_upload_files_name_not_blank CHECK (length(trim(file_name)) > 0),
  CONSTRAINT source_upload_files_size_nonnegative CHECK (file_size IS NULL OR file_size >= 0),
  CONSTRAINT source_upload_files_status_valid
    CHECK (file_status IN ('presigned', 'uploaded', 'deleted', 'error'))
);

CREATE INDEX IF NOT EXISTS idx_source_upload_files_batch_id
  ON source_upload_files(batch_id);

CREATE TABLE IF NOT EXISTS training_jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  lora_id uuid NOT NULL UNIQUE REFERENCES loras(id) ON DELETE CASCADE,
  model_id uuid NOT NULL REFERENCES models(id) ON DELETE RESTRICT,
  gpu_job_id text,
  training_log_path text,
  training_cost numeric(12, 4),
  status text NOT NULL DEFAULT 'queued',
  error_message text,
  created_at timestamptz NOT NULL DEFAULT now(),
  queued_at timestamptz,
  started_at timestamptz,
  last_heartbeat_at timestamptz,
  ended_at timestamptz,
  instance_id text,
  dataset_s3_uri text,
  adapter_s3_uri text,
  artifact_version text,
  artifact_sha256 text,
  checkpoint_prefix text,
  metrics_path text,
  cancel_requested_at timestamptz,

  CONSTRAINT training_jobs_status_valid
    CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'canceled')),
  CONSTRAINT training_jobs_cost_nonnegative CHECK (training_cost IS NULL OR training_cost >= 0),
  CONSTRAINT training_jobs_artifact_identity_paired
    CHECK ((artifact_version IS NULL) = (artifact_sha256 IS NULL)),
  CONSTRAINT training_jobs_artifact_sha256_valid
    CHECK (artifact_sha256 IS NULL OR artifact_sha256 ~ '^[0-9a-f]{64}$')
);

CREATE INDEX IF NOT EXISTS idx_training_jobs_model_id ON training_jobs(model_id);
CREATE INDEX IF NOT EXISTS idx_training_jobs_status ON training_jobs(status);
CREATE INDEX IF NOT EXISTS idx_training_jobs_last_heartbeat_at
  ON training_jobs(last_heartbeat_at);

CREATE TABLE IF NOT EXISTS artifact_cleanup_outbox (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  lora_id uuid NOT NULL UNIQUE REFERENCES loras(id) ON DELETE CASCADE,
  bucket_name text NOT NULL,
  object_prefix text NOT NULL UNIQUE,
  completed_at timestamptz,
  attempt_count integer NOT NULL DEFAULT 0,
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT artifact_cleanup_outbox_bucket_not_blank
    CHECK (length(trim(bucket_name)) > 0),
  CONSTRAINT artifact_cleanup_outbox_prefix_scoped
    CHECK (object_prefix LIKE 'adapters/%/')
);

CREATE INDEX IF NOT EXISTS idx_artifact_cleanup_outbox_completed_at
  ON artifact_cleanup_outbox(completed_at);
