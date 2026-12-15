CREATE TABLE IF NOT EXISTS ai_runtime_version (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    schema_version smallint NOT NULL CHECK (schema_version > 0),
    content jsonb NOT NULL CHECK (jsonb_typeof(content) = 'object'),
    content_hash char(64) NOT NULL,
    published_by bigint REFERENCES app_user(id),
    published_at timestamptz NOT NULL DEFAULT now(),
    rollback_of bigint REFERENCES ai_runtime_version(id)
);

CREATE OR REPLACE FUNCTION ai_runtime_protect_version() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'published AI runtime versions are immutable';
END;
$$;

DROP TRIGGER IF EXISTS ai_runtime_version_immutable ON ai_runtime_version;
CREATE TRIGGER ai_runtime_version_immutable
BEFORE UPDATE OR DELETE ON ai_runtime_version
FOR EACH ROW EXECUTE FUNCTION ai_runtime_protect_version();

CREATE TABLE IF NOT EXISTS ai_runtime_configuration (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    active_version bigint REFERENCES ai_runtime_version(id),
    revision bigint NOT NULL DEFAULT 0,
    draft jsonb NOT NULL DEFAULT '{"providers":[],"models":[],"routes":[]}',
    verified jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(verified) = 'object')
);
INSERT INTO ai_runtime_configuration(singleton) VALUES (true) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS ai_runtime_credential (
    id uuid PRIMARY KEY,
    provider_id varchar(64) NOT NULL,
    provider_fingerprint char(64) NOT NULL,
    encryption_key_id varchar(64) NOT NULL,
    encrypted_secret bytea NOT NULL,
    previous_id uuid REFERENCES ai_runtime_credential(id),
    created_by bigint REFERENCES app_user(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz,
    invalidated_at timestamptz
);
CREATE INDEX IF NOT EXISTS ai_runtime_credential_provider_idx ON ai_runtime_credential(provider_id);

CREATE TABLE IF NOT EXISTS ai_runtime_instance (
    id uuid PRIMARY KEY,
    role varchar(32) NOT NULL CHECK (role IN ('api', 'ai-agent', 'chat-worker', 'eval-worker')),
    pid integer NOT NULL CHECK (pid > 0),
    applied_version bigint REFERENCES ai_runtime_version(id),
    last_error varchar(64),
    synced_at timestamptz,
    heartbeat_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ai_runtime_instance_heartbeat_idx ON ai_runtime_instance(heartbeat_at);

CREATE TABLE IF NOT EXISTS ai_runtime_breaker (
    target char(64) PRIMARY KEY,
    failures integer NOT NULL DEFAULT 0,
    openings integer NOT NULL DEFAULT 0,
    failures_window boolean[] NOT NULL DEFAULT '{}',
    recovery_streak integer NOT NULL DEFAULT 0,
    retry_at timestamptz,
    probe_id uuid,
    probe_until timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS ai_runtime_lease (
    target char(64) NOT NULL REFERENCES ai_runtime_breaker(target) ON DELETE CASCADE,
    id uuid NOT NULL,
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (target, id)
);

CREATE TABLE IF NOT EXISTS ai_runtime_health_event (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    model_id varchar(64) NOT NULL,
    runtime_config_version bigint REFERENCES ai_runtime_version(id),
    event varchar(24) NOT NULL CHECK (event IN ('circuit_open', 'circuit_recovered')),
    category varchar(64),
    occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ai_runtime_health_event_at_idx ON ai_runtime_health_event(occurred_at DESC);

ALTER TABLE ai_chat_turn ADD COLUMN IF NOT EXISTS runtime_config_version bigint REFERENCES ai_runtime_version(id);
ALTER TABLE ai_task ADD COLUMN IF NOT EXISTS runtime_config_version bigint REFERENCES ai_runtime_version(id);

ALTER TABLE ai_llm_usage_event
    ADD COLUMN IF NOT EXISTS runtime_config_version bigint REFERENCES ai_runtime_version(id),
    ADD COLUMN IF NOT EXISTS logical_call_id varchar(96),
    ADD COLUMN IF NOT EXISTS provider_id varchar(64),
    ADD COLUMN IF NOT EXISTS model_id varchar(64),
    ADD COLUMN IF NOT EXISTS credential_version_id uuid,
    ADD COLUMN IF NOT EXISTS attempt_index smallint,
    ADD COLUMN IF NOT EXISTS fallback_reason varchar(64),
    ADD COLUMN IF NOT EXISTS first_token_latency_ms integer;
CREATE INDEX IF NOT EXISTS ai_llm_usage_runtime_scene_idx
ON ai_llm_usage_event(created_at DESC, scene) WHERE runtime_config_version IS NOT NULL;

REVOKE ALL ON ai_runtime_version, ai_runtime_configuration, ai_runtime_credential,
    ai_runtime_instance, ai_runtime_breaker, ai_runtime_lease, ai_runtime_health_event FROM PUBLIC;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'application_role') THEN
        GRANT SELECT, INSERT ON ai_runtime_version TO application_role;
        GRANT USAGE ON SEQUENCE ai_runtime_version_id_seq TO application_role;
        GRANT SELECT, UPDATE ON ai_runtime_configuration TO application_role;
        GRANT SELECT, INSERT, UPDATE ON ai_runtime_credential, ai_runtime_instance, ai_runtime_breaker TO application_role;
        GRANT SELECT, INSERT, DELETE ON ai_runtime_lease TO application_role;
        GRANT SELECT, INSERT ON ai_runtime_health_event TO application_role;
        GRANT USAGE ON SEQUENCE ai_runtime_health_event_id_seq TO application_role;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ai_reader_role') THEN
        REVOKE ALL ON ai_runtime_version, ai_runtime_configuration, ai_runtime_credential,
            ai_runtime_instance, ai_runtime_breaker, ai_runtime_lease, ai_runtime_health_event FROM ai_reader_role;
    END IF;
END;
$$;


