-- Migration: Hybrid Search (FTS + pgvector) on 3 agent identity tables
-- Adds: tsv column, GIN index, auto-update triggers
-- Phase 4 of Hermes Memory Curator
--
-- Applied 08/06/2026 via: docker exec -i openbrain-postgres psql -U postgres -d openbrain < sql_hybrid_search_migration.sql
-- Columns populoated: 34 faults, 95 checkpoints, 290 tech_kb

BEGIN;

SET search_path TO agent_identity;

-- ========== identity_faults ==========

ALTER TABLE identity_faults ADD COLUMN IF NOT EXISTS tsv tsvector;
CREATE INDEX IF NOT EXISTS idx_if_tsv ON identity_faults USING GIN (tsv);

CREATE OR REPLACE FUNCTION identity_faults_tsv() RETURNS trigger AS $$
BEGIN
  NEW.tsv := to_tsvector('portuguese',
    COALESCE(NEW.fault_type, '') || ' ' ||
    COALESCE(NEW.symptom, '') || ' ' ||
    COALESCE(NEW.countermeasure, ''));
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_if_tsv ON identity_faults;
CREATE TRIGGER trg_if_tsv
  BEFORE INSERT OR UPDATE OF fault_type, symptom, countermeasure
  ON identity_faults
  FOR EACH ROW EXECUTE FUNCTION identity_faults_tsv();

-- ========== session_checkpoints ==========

ALTER TABLE session_checkpoints ADD COLUMN IF NOT EXISTS tsv tsvector;
CREATE INDEX IF NOT EXISTS idx_sc_tsv ON session_checkpoints USING GIN (tsv);

CREATE OR REPLACE FUNCTION session_checkpoints_tsv() RETURNS trigger AS $$
BEGIN
  NEW.tsv := to_tsvector('portuguese',
    COALESCE(NEW.territory, '') || ' ' ||
    COALESCE(NEW.discovery, '') || ' ' ||
    COALESCE(NEW.consolidated_insights, '') || ' ' ||
    COALESCE(NEW.next_step, ''));
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_sc_tsv ON session_checkpoints;
CREATE TRIGGER trg_sc_tsv
  BEFORE INSERT OR UPDATE OF territory, discovery, consolidated_insights, next_step
  ON session_checkpoints
  FOR EACH ROW EXECUTE FUNCTION session_checkpoints_tsv();

-- ========== tech_knowledge_base ==========

ALTER TABLE tech_knowledge_base ADD COLUMN IF NOT EXISTS tsv tsvector;
CREATE INDEX IF NOT EXISTS idx_techkb_tsv ON tech_knowledge_base USING GIN (tsv);

CREATE OR REPLACE FUNCTION tech_knowledge_base_tsv() RETURNS trigger AS $$
BEGIN
  NEW.tsv := to_tsvector('portuguese',
    COALESCE(NEW.name, '') || ' ' ||
    COALESCE(NEW.notes, ''));
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_techkb_tsv ON tech_knowledge_base;
CREATE TRIGGER trg_techkb_tsv
  BEFORE INSERT OR UPDATE OF name, notes
  ON tech_knowledge_base
  FOR EACH ROW EXECUTE FUNCTION tech_knowledge_base_tsv();

-- ========== Backfill ==========

UPDATE identity_faults SET fault_type = fault_type WHERE tsv IS NULL;
UPDATE session_checkpoints SET territory = territory WHERE tsv IS NULL;
UPDATE tech_knowledge_base SET name = name WHERE tsv IS NULL;

COMMIT;