-- 15,012 made-up chunks of two branches for the practice "a narrow filter". The small branch has 12 of them.
-- The vectors are pairs of whole numbers on a plane: easy to check, and the same on every computer.
SET client_min_messages = warning;
DROP TABLE IF EXISTS crowd;
CREATE TABLE crowd (id int PRIMARY KEY, branch text NOT NULL, embedding vector(2) NOT NULL);
INSERT INTO crowd SELECT n, 'big', format('[%s,%s]', n % 150, n / 150)::vector FROM generate_series(0, 14999) AS n;
INSERT INTO crowd SELECT 20000 + n, 'small', format('[%s,300]', 60 + n)::vector FROM generate_series(1, 12) AS n;
CREATE INDEX crowd_near ON crowd USING hnsw (embedding vector_l2_ops);
ANALYZE crowd;
GRANT SELECT ON crowd TO shop_app;
