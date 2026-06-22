-- Migration: Add checkpoint tracking columns to session_checkpoints
-- Date: 2026-06-21
-- Adds: failed_attempts, abandoned_reasoning, next_step_command
-- These columns support the MCP tools:
--   record_failed_attempt, record_abandoned_hypothesis,
--   set_next_step_command, get_failed_attempts

-- Each new column is JSONB or TEXT, nullable, with safe defaults.

ALTER TABLE agent_identity.session_checkpoints
  ADD COLUMN IF NOT EXISTS failed_attempts jsonb DEFAULT '[]'::jsonb;

ALTER TABLE agent_identity.session_checkpoints
  ADD COLUMN IF NOT EXISTS abandoned_reasoning jsonb DEFAULT '[]'::jsonb;

ALTER TABLE agent_identity.session_checkpoints
  ADD COLUMN IF NOT EXISTS next_step_command text DEFAULT '';