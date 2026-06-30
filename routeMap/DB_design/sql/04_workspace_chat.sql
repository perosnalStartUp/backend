-- Workspaces, chats, and message history.
-- Generated markdown lives in messages.content. There is no outputs table in the MVP schema.

CREATE TABLE IF NOT EXISTS workspaces (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
  workspace_name text NOT NULL,
  description text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT workspaces_name_not_blank CHECK (length(trim(workspace_name)) > 0),
  CONSTRAINT workspaces_user_name_unique UNIQUE (user_id, workspace_name)
);

DROP TRIGGER IF EXISTS trg_workspaces_updated_at ON workspaces;

CREATE TRIGGER trg_workspaces_updated_at
BEFORE UPDATE ON workspaces
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();

CREATE TABLE IF NOT EXISTS chats (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  title text NOT NULL,
  model_id uuid NOT NULL REFERENCES models(id) ON DELETE RESTRICT,
  lora_id uuid NOT NULL REFERENCES loras(id) ON DELETE RESTRICT,
  summary_text text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT chats_title_not_blank CHECK (length(trim(title)) > 0)
);

CREATE INDEX IF NOT EXISTS idx_chats_user_id ON chats(user_id);
CREATE INDEX IF NOT EXISTS idx_chats_workspace_id ON chats(workspace_id);
CREATE INDEX IF NOT EXISTS idx_chats_model_id ON chats(model_id);
CREATE INDEX IF NOT EXISTS idx_chats_lora_id ON chats(lora_id);

DROP TRIGGER IF EXISTS trg_chats_updated_at ON chats;

CREATE TRIGGER trg_chats_updated_at
BEFORE UPDATE ON chats
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();

CREATE TABLE IF NOT EXISTS messages (
  id bigserial PRIMARY KEY,
  chat_id uuid NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  sequence_number integer NOT NULL,
  role text NOT NULL,
  content text NOT NULL,
  token_count integer,
  created_at timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT messages_sequence_positive CHECK (sequence_number > 0),
  CONSTRAINT messages_role_valid CHECK (role IN ('system', 'user', 'assistant')),
  CONSTRAINT messages_token_count_nonnegative CHECK (token_count IS NULL OR token_count >= 0),
  CONSTRAINT messages_chat_sequence_unique UNIQUE (chat_id, sequence_number)
);

CREATE INDEX IF NOT EXISTS idx_messages_chat_id_created_at ON messages(chat_id, created_at);
