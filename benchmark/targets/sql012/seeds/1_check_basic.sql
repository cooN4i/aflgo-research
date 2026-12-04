CREATE TABLE audit_log(id INTEGER PRIMARY KEY, item TEXT, weight REAL);
INSERT INTO audit_log VALUES(1, 'alpha', 1.25), (2, 'beta', 2.75);
CREATE TABLE t0(x INT, y REAL, z TEXT);
INSERT INTO t0 VALUES(10, 1.5, 'a'), (20, 2.5, 'b');
CREATE INDEX i0 ON t0(y, z);
SELECT item, weight FROM audit_log ORDER BY id;
PRAGMA quick_check;
