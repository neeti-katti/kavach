-- Local development only (synthetic data; these passwords exist only in this container). Three roles:
--   postgres      the container's superuser; used only to create the others
--   kavach_owner  owns the tables and runs migrations; NOT a superuser, so row-level security binds it too
--   kavach_app    what the API connects as: no ownership, cannot bypass row-level security
CREATE ROLE kavach_owner LOGIN PASSWORD 'kavach_owner_dev' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE kavach_app LOGIN PASSWORD 'kavach_app_dev' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE kavach OWNER kavach_owner;
CREATE DATABASE kavach_test OWNER kavach_owner;
REVOKE ALL ON DATABASE kavach, kavach_test FROM PUBLIC;
GRANT CONNECT ON DATABASE kavach, kavach_test TO kavach_owner, kavach_app;
\connect kavach
ALTER SCHEMA public OWNER TO kavach_owner;
\connect kavach_test
ALTER SCHEMA public OWNER TO kavach_owner;
