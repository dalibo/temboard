SET search_path TO application, public;

CREATE TABLE roles (
	role_name TEXT PRIMARY KEY,
	role_password TEXT NOT NULL,
	role_email TEXT,
	role_phone TEXT,
	is_active BOOLEAN NOT NULL DEFAULT true,
	is_admin BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE groups (
	id SERIAL PRIMARY KEY,
	name TEXT NOT NULL UNIQUE,
	description TEXT,
	cdate TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE environments (
	id SERIAL PRIMARY KEY,
	name TEXT UNIQUE NOT NULL,
	description TEXT,
	color TEXT,
	cdate TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
	dba_group_id INTEGER REFERENCES groups(id) ON DELETE CASCADE NOT NULL
);

CREATE TABLE memberships (
	id SERIAL PRIMARY KEY,
	role_name TEXT NOT NULL REFERENCES roles(role_name) ON DELETE CASCADE,
	group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
	cdate TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
	UNIQUE (role_name, group_id)
);

CREATE TABLE instances (
	agent_address TEXT NOT NULL,
	agent_port INTEGER NOT NULL,
	hostname TEXT NOT NULL,
	pg_port INTEGER,
	notify BOOLEAN DEFAULT true,
	comment TEXT DEFAULT '',
	cdate TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
	discover JSONB,
	discover_date TIMESTAMP WITH TIME ZONE,
	discover_etag TEXT,
	environment_id INTEGER REFERENCES environments(id) NOT NULL,
	PRIMARY KEY (agent_address, agent_port)
);

CREATE TABLE plugins (
	agent_address TEXT NOT NULL,
	agent_port INTEGER NOT NULL,
	plugin_name TEXT NOT NULL,
	PRIMARY KEY (agent_address, agent_port, plugin_name),
	FOREIGN KEY (agent_address, agent_port) REFERENCES instances (agent_address, agent_port) ON DELETE CASCADE ON UPDATE CASCADE
);

GRANT ALL ON ALL TABLES IN SCHEMA application TO temboard;
GRANT ALL ON ALL SEQUENCES IN SCHEMA application TO temboard;
GRANT ALL ON SCHEMA application TO temboard;

CREATE TABLE apikeys (
	id SERIAL PRIMARY KEY,
	secret TEXT NOT NULL UNIQUE,
	comment TEXT,
	cdate TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
	edate TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW() + '6 months'::interval
);

-- Default group
INSERT INTO groups (name, description) VALUES ('default/dba', 'DBA');

-- Default environment
INSERT INTO environments (name, description, dba_group_id)
VALUES ('default', 'Default instance group', (SELECT id FROM application.groups WHERE name = 'default/dba'));

-- Default administrator: admin/admin
INSERT INTO roles VALUES ('admin', 'xiet7KLumux50Q2dmV/FBue2zqtexElavkVAKnEYN/rw2YLIn51TQsXb3u8FPm4wiuHUTtEjjvBIrtBPAgRMsA==', 'admin@change.me', NULL, true, true);
INSERT INTO memberships (role_name, group_id)
VALUES ('admin', (SELECT id FROM application.groups WHERE name = 'default/dba'));
