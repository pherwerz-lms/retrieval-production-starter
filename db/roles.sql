-- Runs once, when the database is made. The superuser "postgres" is used for nothing else.
CREATE EXTENSION vector;
CREATE ROLE shop_owner LOGIN PASSWORD 'practice';     -- makes the tables
CREATE ROLE shop_worker LOGIN PASSWORD 'practice';    -- writes documents
CREATE ROLE shop_app LOGIN PASSWORD 'practice';       -- answers questions
GRANT CREATE, USAGE ON SCHEMA public TO shop_owner;
GRANT CONNECT ON DATABASE shop TO shop_worker, shop_app;
