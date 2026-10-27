SELECT
  id,
  kind,
  key,
  count,
  failed_at
FROM
  application.login_failures
WHERE
  kind = :kind
  AND key = :key;