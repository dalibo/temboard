------------------------------------------------
--              ACL MANAGEMENT                --
------------------------------------------------
CREATE TABLE
  application.acl (
    "id" BIGSERIAL PRIMARY KEY,
    "role" TEXT NOT NULL,
    "action" TEXT NOT NULL,
    "resource" TEXT NOT NULL,
    "deny" BOOLEAN DEFAULT FALSE,
    "cdate" TIMESTAMP
    WITH
      TIME ZONE DEFAULT NOW (),
      "origin" TEXT,
      UNIQUE ("role", "action", "resource")
  );


INSERT INTO
  application.acl (role, "action", resource)
VALUES
  -- All users can access root
  ('trn:temboard:*:*:*', '*:/', '*'),
  -- All users can access login
  ('trn:temboard:*:*:*', '*:/login', '*'),
  ('trn:temboard:*:*:*', 'POST:/json/login', '*'),
  -- All users can access reset password
  ('trn:temboard:*:*:*', 'GET:/reset-password', '*'),
  (
    'trn:temboard:*:*:*',
    'POST:/json/reset-password',
    '*'
  ),
  (
    'trn:temboard:*:*:*',
    'GET:/reset-password/<token>',
    '*'
  ),
  (
    'trn:temboard:*:*:*',
    'POST:/json/reset-password/<token>',
    '*'
  );


-- Insert ACL for all existing dba groups
-- e.g. : mass/dba => "trn:temboard:core:group:mass/dba" "*" "trn:temboard:core:instance:mass"
-- All dba users have access to their respective instances
INSERT INTO
  application.acl (role, "action", resource)
SELECT
  'trn:temboard:core:group:' || g.name AS role,
  '*' AS "action",
  'trn:temboard:core:instance:' || e.name AS resource
FROM
  application.groups g
  JOIN application.environments e ON g.id = e.dba_group_id;