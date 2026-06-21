-- Fase 6: Teoria da Mente — agent_beliefs_about_user
-- O que o agente acredita que o usuário sabe sobre cada tópico.

BEGIN;

SET search_path TO agent_identity;

CREATE TABLE IF NOT EXISTS agent_beliefs_about_user (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     TEXT NOT NULL DEFAULT 'default',
    topic       TEXT NOT NULL,
    belief      TEXT NOT NULL,
    confidence  REAL NOT NULL DEFAULT 0.5,
    evidence    JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    embedding   vector(768)
);

-- Unique per user+topic (one belief per topic per user)
CREATE UNIQUE INDEX IF NOT EXISTS idx_beliefs_user_topic
    ON agent_beliefs_about_user (user_id, topic);

-- Support both semantic and FTS search
ALTER TABLE agent_beliefs_about_user
    ADD COLUMN IF NOT EXISTS tsv tsvector;

CREATE INDEX IF NOT EXISTS idx_beliefs_tsv
    ON agent_beliefs_about_user USING GIN (tsv);

CREATE INDEX IF NOT EXISTS idx_beliefs_embedding
    ON agent_beliefs_about_user USING hnsw (embedding vector_cosine_ops);

-- Trigger for tsv auto-update
CREATE OR REPLACE FUNCTION agent_beliefs_tsv() RETURNS trigger AS $$
BEGIN
    NEW.tsv := to_tsvector('portuguese',
        COALESCE(NEW.topic, '') || ' ' ||
        COALESCE(NEW.belief, '')
    );
    NEW.updated_at := now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_beliefs_tsv ON agent_beliefs_about_user;
CREATE TRIGGER trg_beliefs_tsv
    BEFORE INSERT OR UPDATE OF topic, belief
    ON agent_beliefs_about_user
    FOR EACH ROW EXECUTE FUNCTION agent_beliefs_tsv();

COMMIT;