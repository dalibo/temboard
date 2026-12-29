SELECT
  pg_is_in_recovery() AS is_standby,
	(
		SELECT setting
		FROM pg_settings
		WHERE name = 'primary_conninfo') AS primary_conninfo,
  (
    SELECT bool_or(pending_restart)
    FROM pg_settings
  ) AS pending_restart,
  (
    SELECT COALESCE(
      json_agg(
        json_build_object(
          'slot_name', slot_name,
          'slot_type', slot_type,
          'active', active,
          'restart_lsn', restart_lsn
        ) ORDER BY slot_name
      ),
      '[]'::json
    )
    FROM pg_replication_slots
  ) AS replication_slots
;
