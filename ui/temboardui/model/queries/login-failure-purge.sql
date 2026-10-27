DELETE FROM application.login_failures
WHERE
  failed_at < :older_than;