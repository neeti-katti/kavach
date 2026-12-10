-- Local development only. Two roles, as in production:
--   kavach_owner  owns the tables and runs migrations (created by the container from POSTGRES_USER)
--   kavach_app    what the API connects as: no ownership, cannot bypass row-level security
CREATE ROLE kavach_app LOGIN PASSWORD 'kavach_app_dev' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE kavach_test OWNER kavach_owner;
GRANT CONNECT ON DATABASE kavach TO kavach_app;
GRANT CONNECT ON DATABASE kavach_test TO kavach_app;
