-- Runs once when the Docker Postgres volume is first created.
-- A login role that can only read. The LLM-facing tools connect with this role,
-- so even a buggy or manipulated tool call cannot change data. The privilege
-- check is what actually blocks writes: a session-level read-only default can be
-- overridden by the client with SET TRANSACTION READ WRITE (see AI_USAGE.md #5).
CREATE ROLE copilot_ro LOGIN PASSWORD 'copilot_ro';
GRANT CONNECT ON DATABASE telemetry TO copilot_ro;
GRANT USAGE ON SCHEMA public TO copilot_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE copilot IN SCHEMA public GRANT SELECT ON TABLES TO copilot_ro;
ALTER ROLE copilot_ro SET default_transaction_read_only = on;
ALTER ROLE copilot_ro SET statement_timeout = '5s';
