DELETE FROM application.login_failures
WHERE
  key = :ip
  OR Key = :username;