-- Reference DDL for MySQL 8.0.
-- The service creates these tables automatically on startup (SQLAlchemy create_all);
-- this file is here for review and for DBAs who prefer to create them by hand.

CREATE DATABASE IF NOT EXISTS tcs_forecast CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE tcs_forecast;

CREATE TABLE IF NOT EXISTS forecast_requests (
    id              VARCHAR(36)  NOT NULL PRIMARY KEY,
    created_at      DATETIME     NOT NULL,
    completed_at    DATETIME     NULL,
    client_ip       VARCHAR(64)  NULL,
    endpoint        VARCHAR(128) NOT NULL,
    task            LONGTEXT     NOT NULL,
    request_payload JSON         NOT NULL,
    status          VARCHAR(16)  NOT NULL DEFAULT 'pending',   -- pending | success | failed
    response_json   JSON         NULL,                          -- full structured forecast
    error           LONGTEXT     NULL,
    llm_model       VARCHAR(128) NULL,
    latency_ms      INT          NULL,
    INDEX ix_forecast_requests_created_at (created_at),
    INDEX ix_forecast_requests_status (status)
);

CREATE TABLE IF NOT EXISTS tool_calls (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    request_id   VARCHAR(36) NOT NULL,
    seq          INT         NOT NULL,
    tool_name    VARCHAR(64) NOT NULL,
    tool_args    JSON        NOT NULL,
    output_chars INT         NOT NULL DEFAULT 0,
    duration_ms  INT         NULL,
    error        TEXT        NULL,
    INDEX ix_tool_calls_request_id (request_id),
    CONSTRAINT fk_tool_calls_request FOREIGN KEY (request_id)
        REFERENCES forecast_requests (id) ON DELETE CASCADE
);

-- Handy queries
-- SELECT id, created_at, status, latency_ms FROM forecast_requests ORDER BY created_at DESC LIMIT 10;
-- SELECT JSON_PRETTY(response_json) FROM forecast_requests WHERE id = '<request_id>';
-- SELECT seq, tool_name, tool_args, output_chars FROM tool_calls WHERE request_id = '<request_id>' ORDER BY seq;
