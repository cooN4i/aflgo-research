CREATE TABLE t3(c1 INT, c2 TEXT);
INSERT INTO t3 VALUES(10, 'p'), (20, 'q'), (30, 'p');
SELECT c2, sum(c1), count(*) FROM t3 WHERE c1 > 0 GROUP BY c2 HAVING count(*) >= 1;
