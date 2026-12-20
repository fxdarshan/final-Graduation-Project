-- Architecture section 6.1. Times are UTC in ISO 8601. Changes to this schema only ever add.

-- Reviews -----------------------------------------------------------------------------------
CREATE TABLE reviews (
  review_key   TEXT PRIMARY KEY,                -- salted hash of the store's id
  match_key    TEXT NOT NULL,                   -- salted hash of date, rating and redacted text
  route        TEXT NOT NULL CHECK (route IN ('play', 'csv', 'pulse_export')),
  rating       INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
  text         TEXT NOT NULL,                   -- redacted
  review_date  TEXT NOT NULL,
  app_version  TEXT,
  language     TEXT,
  was_redacted INTEGER NOT NULL DEFAULT 0 CHECK (was_redacted IN (0, 1)),
  ingested_at  TEXT NOT NULL
) STRICT;
CREATE INDEX reviews_by_date ON reviews (review_date);
CREATE INDEX reviews_by_match ON reviews (match_key);

CREATE TABLE themes (
  theme_id        TEXT NOT NULL,
  taxonomy_ver    INTEGER NOT NULL,
  name            TEXT NOT NULL,
  description     TEXT NOT NULL,
  inclusion_rules TEXT NOT NULL DEFAULT '[]',
  active          INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
  PRIMARY KEY (theme_id, taxonomy_ver)
) STRICT;

CREATE TABLE assignments (
  review_key   TEXT NOT NULL REFERENCES reviews (review_key),
  taxonomy_ver INTEGER NOT NULL,
  theme_id     TEXT,
  sentiment    TEXT CHECK (sentiment IN ('negative', 'neutral', 'positive')),
  confidence   REAL,
  model        TEXT NOT NULL,
  prompt_ver   TEXT NOT NULL,
  PRIMARY KEY (review_key, taxonomy_ver)
) STRICT;
CREATE INDEX assignments_by_theme ON assignments (taxonomy_ver, theme_id);

CREATE TABLE review_fee_tags (
  review_key   TEXT NOT NULL REFERENCES reviews (review_key),
  fee_topic    TEXT NOT NULL,
  is_confusion INTEGER NOT NULL CHECK (is_confusion IN (0, 1)),
  method       TEXT NOT NULL,
  PRIMARY KEY (review_key, fee_topic)
) STRICT;

-- Weekly output -----------------------------------------------------------------------------
CREATE TABLE runs (
  run_id          TEXT PRIMARY KEY,
  iso_week        TEXT NOT NULL,
  mode            TEXT NOT NULL CHECK (mode IN ('dry_run', 'live')),
  window_from     TEXT NOT NULL,
  window_to       TEXT NOT NULL,
  stage           TEXT NOT NULL,
  -- complete: everything it made is waiting for approval
  status          TEXT NOT NULL CHECK (status IN ('running', 'waiting', 'failed', 'complete')),
  attempts        INTEGER NOT NULL DEFAULT 1,
  next_attempt_at TEXT,
  manifest        TEXT NOT NULL DEFAULT '{}',
  created_at      TEXT NOT NULL,
  finished_at     TEXT
) STRICT;
CREATE UNIQUE INDEX one_open_run ON runs (iso_week, mode) WHERE status IN ('running', 'waiting');

CREATE TABLE pulses (
  pulse_id   TEXT PRIMARY KEY,
  run_id     TEXT NOT NULL REFERENCES runs (run_id),
  iso_week   TEXT NOT NULL,
  version    INTEGER NOT NULL,
  body       TEXT NOT NULL,
  word_count INTEGER NOT NULL,
  status     TEXT NOT NULL CHECK (status IN ('waiting', 'published', 'replaced', 'void')),
  created_at TEXT NOT NULL
) STRICT;

CREATE TABLE evidence (
  owner_type TEXT NOT NULL CHECK (owner_type IN ('pulse', 'explainer')),
  owner_id   TEXT NOT NULL,
  section    TEXT NOT NULL,
  ref_type   TEXT NOT NULL CHECK (ref_type IN ('review', 'question', 'fact')),
  ref_id     TEXT NOT NULL,
  PRIMARY KEY (owner_type, owner_id, section, ref_type, ref_id)
) STRICT;
CREATE INDEX evidence_by_ref ON evidence (ref_type, ref_id);

CREATE TABLE explainers (
  explainer_id TEXT PRIMARY KEY,
  run_id       TEXT REFERENCES runs (run_id),
  topic        TEXT NOT NULL,
  version      INTEGER NOT NULL,
  title        TEXT NOT NULL,
  bullets      TEXT NOT NULL,
  short_answer TEXT NOT NULL,
  status       TEXT NOT NULL CHECK (status IN ('waiting', 'active', 'paused', 'replaced', 'void')),
  created_at   TEXT NOT NULL,
  UNIQUE (topic, version)
) STRICT;
CREATE UNIQUE INDEX one_active_explainer ON explainers (topic) WHERE status = 'active';

CREATE TABLE explainer_facts (
  explainer_id TEXT NOT NULL REFERENCES explainers (explainer_id),
  bullet_no    INTEGER NOT NULL,                -- 0 is the short answer
  fact_id      TEXT NOT NULL,
  fact_hash    TEXT NOT NULL,
  source_url   TEXT NOT NULL,
  PRIMARY KEY (explainer_id, bullet_no, fact_id)
) STRICT;

CREATE TABLE explainer_keys (
  explainer_id TEXT NOT NULL REFERENCES explainers (explainer_id),
  question_key TEXT NOT NULL,
  PRIMARY KEY (explainer_id, question_key)
) STRICT;

-- Response loop -----------------------------------------------------------------------------
CREATE TABLE questions (
  question_id   TEXT PRIMARY KEY,
  text          TEXT NOT NULL,                  -- redacted
  pii_kinds     TEXT NOT NULL DEFAULT '[]',
  question_key  TEXT,
  key_method    TEXT,
  key_is_strong INTEGER CHECK (key_is_strong IN (0, 1)),
  received_at   TEXT NOT NULL,
  iso_week      TEXT NOT NULL,                  -- the week in India, Monday to Sunday
  status        TEXT NOT NULL CHECK (status IN
                  ('received', 'processing', 'pending_review', 'ready', 'rejected', 'closed', 'failed')),
  attempts      INTEGER NOT NULL DEFAULT 0,
  outcome       TEXT CHECK (outcome IN ('draft', 'not_covered', 'refused', 'needs_clarification')),
  urgent_reason TEXT CHECK (urgent_reason IN ('account_security', 'shared_secret', 'distress')),
  origin        TEXT NOT NULL CHECK (origin IN ('sample', 'form', 'csv')),
  submission_id TEXT UNIQUE,                    -- a double click has the same one
  follow_up_to  TEXT REFERENCES questions (question_id)
) STRICT;
CREATE INDEX questions_by_key ON questions (iso_week, question_key);
CREATE INDEX questions_by_status ON questions (status, received_at);

CREATE TABLE imports (
  file_hash   TEXT PRIMARY KEY,
  kind        TEXT NOT NULL CHECK (kind IN ('questions', 'reviews')),
  imported_at TEXT NOT NULL,
  counts      TEXT NOT NULL
) STRICT;

CREATE TABLE agent_runs (
  question_id TEXT NOT NULL REFERENCES questions (question_id),
  attempt     INTEGER NOT NULL,
  agent       TEXT NOT NULL,
  started_at  TEXT NOT NULL,
  ended_at    TEXT,
  status      TEXT NOT NULL,
  result      TEXT NOT NULL DEFAULT '{}',       -- ids and scores, never text
  error_kind  TEXT,
  PRIMARY KEY (question_id, attempt, agent)
) STRICT;

CREATE TABLE drafts (
  draft_id        TEXT PRIMARY KEY,
  question_id     TEXT NOT NULL UNIQUE REFERENCES questions (question_id),
  status          TEXT NOT NULL CHECK (status IN ('pending', 'ready', 'rejected', 'void')),
  current_version INTEGER NOT NULL
) STRICT;

CREATE TABLE draft_versions (
  draft_id      TEXT NOT NULL REFERENCES drafts (draft_id),
  version       INTEGER NOT NULL,
  text          TEXT NOT NULL,
  fact_id       TEXT,
  fact_hash     TEXT,
  source_url    TEXT,
  last_checked  TEXT,
  origin        TEXT NOT NULL CHECK (origin IN ('fact', 'canonical', 'human')),
  explainer_ref TEXT,
  flags         TEXT NOT NULL DEFAULT '[]',
  created_at    TEXT NOT NULL,
  PRIMARY KEY (draft_id, version)
) STRICT;

CREATE TABLE routing_notes (
  question_id     TEXT PRIMARY KEY REFERENCES questions (question_id),
  team            TEXT NOT NULL,
  reason          TEXT NOT NULL,
  theme_id        TEXT,
  asked_this_week INTEGER NOT NULL DEFAULT 0,
  flags           TEXT NOT NULL DEFAULT '[]'
) STRICT;

-- Gate --------------------------------------------------------------------------------------
CREATE TABLE actions (
  action_id       TEXT PRIMARY KEY,
  type            TEXT NOT NULL CHECK (type IN
                    ('pulse_to_doc', 'explainer_to_doc', 'email_draft', 'activate_explainer', 'mark_ready')),
  subject_id      TEXT NOT NULL,
  subject_version INTEGER NOT NULL,
  mode            TEXT NOT NULL CHECK (mode IN ('dry_run', 'live')),
  destination_key TEXT NOT NULL,                -- a name such as weekly_recipient, never an address
  payload         TEXT NOT NULL,
  payload_hash    TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN
                    ('pending', 'rejected', 'void', 'approved', 'calling', 'done', 'failed', 'unknown')),
  created_at      TEXT NOT NULL
) STRICT;
CREATE UNIQUE INDEX one_pending_action ON actions (type, subject_id) WHERE status = 'pending';

CREATE TABLE action_facts (
  action_id TEXT NOT NULL REFERENCES actions (action_id),
  fact_id   TEXT NOT NULL,
  fact_hash TEXT NOT NULL,
  PRIMARY KEY (action_id, fact_id)
) STRICT;

CREATE TABLE approvals (
  approval_id  INTEGER PRIMARY KEY,
  action_id    TEXT NOT NULL UNIQUE REFERENCES actions (action_id),
  decision     TEXT NOT NULL CHECK (decision IN ('approved', 'rejected')),
  payload_hash TEXT NOT NULL,
  approver     TEXT NOT NULL,
  decided_at   TEXT NOT NULL
) STRICT;

CREATE TABLE executions (
  execution_id INTEGER PRIMARY KEY,
  action_id    TEXT NOT NULL UNIQUE REFERENCES actions (action_id),  -- one approval, one action, once
  state        TEXT NOT NULL CHECK (state IN ('approved', 'calling', 'done', 'failed', 'unknown', 'void')),
  started_at   TEXT,
  finished_at  TEXT,
  result_code  TEXT,
  external_ref TEXT
) STRICT;

-- Housekeeping ------------------------------------------------------------------------------
CREATE TABLE token_ledger (
  entry_id INTEGER PRIMARY KEY,
  day      TEXT NOT NULL,                       -- UTC
  loop     TEXT NOT NULL CHECK (loop IN ('weekly', 'response')),
  stage    TEXT NOT NULL,
  tokens   INTEGER NOT NULL CHECK (tokens >= 0),
  state    TEXT NOT NULL CHECK (state IN ('reserved', 'used'))
) STRICT;
CREATE INDEX token_ledger_by_day ON token_ledger (day, loop);

CREATE TABLE erasures (
  erasure_id   INTEGER PRIMARY KEY,
  subject_type TEXT NOT NULL CHECK (subject_type IN ('question', 'review', 'draft')),
  subject_id   TEXT NOT NULL,
  kind         TEXT NOT NULL,                   -- what was erased, such as "phone". Never the text
  approver     TEXT NOT NULL,
  erased_at    TEXT NOT NULL
) STRICT;
CREATE INDEX erasures_by_subject ON erasures (subject_type, subject_id);

CREATE TABLE sessions (
  token_hash TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
) STRICT;

CREATE TABLE meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
) STRICT;

-- History cannot be rewritten ---------------------------------------------------------------
CREATE TRIGGER draft_versions_are_kept BEFORE UPDATE ON draft_versions
WHEN NEW.text NOT LIKE '%[erased]%' AND NEW.text NOT LIKE '%[redacted]%'
BEGIN SELECT RAISE(ABORT, 'a draft version cannot be changed'); END;

CREATE TRIGGER approvals_are_final BEFORE UPDATE ON approvals
BEGIN SELECT RAISE(ABORT, 'an approval cannot be changed'); END;
CREATE TRIGGER approvals_are_kept BEFORE DELETE ON approvals
BEGIN SELECT RAISE(ABORT, 'an approval cannot be deleted'); END;

CREATE TRIGGER executions_are_final BEFORE UPDATE ON executions
WHEN OLD.state IN ('done', 'failed', 'void')
BEGIN SELECT RAISE(ABORT, 'a finished execution cannot be changed'); END;
CREATE TRIGGER executions_are_kept BEFORE DELETE ON executions
BEGIN SELECT RAISE(ABORT, 'an execution cannot be deleted'); END;
CREATE TRIGGER erasures_are_kept BEFORE DELETE ON erasures
BEGIN SELECT RAISE(ABORT, 'an erasure record cannot be deleted'); END;
