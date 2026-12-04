CREATE TABLE ref_cat(cid INT, title TEXT);
INSERT INTO ref_cat VALUES(1, 'main'), (2, 'aux');
CREATE TABLE t1(k INT NOT NULL, val REAL, tag TEXT);
INSERT INTO t1 VALUES(1, 3.5, 'ok'), (2, 4.5, 'ok');
UPDATE t1 SET val = val + 0.5 WHERE k > 0;
SELECT t1.tag, sum(t1.val), count(*) FROM t1 JOIN ref_cat ON t1.k=ref_cat.cid GROUP BY t1.tag;
