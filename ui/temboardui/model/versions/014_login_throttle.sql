CREATE TYPE application.login_failure_kind AS ENUM ('account', 'ip');


CREATE TABLE
  application.login_failures (
    id SERIAL PRIMARY KEY,
    kind application.login_failure_kind NOT NULL,
    key TEXT NOT NULL, -- username or IP address
    count INTEGER NOT NULL DEFAULT 1,
    failed_at TIMESTAMPTZ NOT NULL DEFAULT now (),
    CONSTRAINT login_failures_kind_key_unique UNIQUE (kind, key)
  );


CREATE INDEX login_failures_kind_keY_idx ON application.login_failures (kind, key);