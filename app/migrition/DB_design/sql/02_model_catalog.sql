-- Base model catalog used by generation and LoRA training.

CREATE TABLE IF NOT EXISTS models (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  model_name text NOT NULL UNIQUE,
  provider_model_id text,
  max_content integer,
  max_output integer,
  model_status text NOT NULL DEFAULT 'active',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT models_name_not_blank CHECK (length(trim(model_name)) > 0),
  CONSTRAINT models_status_valid CHECK (model_status IN ('active', 'inactive')),
  CONSTRAINT models_max_content_positive CHECK (max_content IS NULL OR max_content > 0),
  CONSTRAINT models_max_output_positive CHECK (max_output IS NULL OR max_output > 0)
);

DROP TRIGGER IF EXISTS trg_models_updated_at ON models;

CREATE TRIGGER trg_models_updated_at
BEFORE UPDATE ON models
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();
