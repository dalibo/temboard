INSERT INTO
  application.login_failures (kind, key)
VALUES
  (:kind, :key) ON CONFLICT (kind, key) DO
UPDATE SET
  count = login_failures.count + 1,
  failed_at = CURRENT_TIMESTAMP
RETURNING
  *;