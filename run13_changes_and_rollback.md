# Run 13 Changes & Rollback Guide

**Date:** 2026-11-27 14:20 (UTC+3)  
**Remote Server:** `root@31.77.11.162` (`/root/dgf-benchmark`)  
**Previous Run Archived:** `/root/dgf-benchmark/results_run12.tar.gz` (`2,458,489` bytes)  
**Pre-Run 13 Config Backup on Server:** `/root/dgf-benchmark/backups_run12/`

---

## 1. Summary of Changes (Run 12 -> Run 13)

Goal: Reduce Time-To-Target (TTT) for `pdf002` (~14.0–14.5h) and `sql002` (~12.6h) into the ~4–7h window while preserving authentic greybox fuzzing (keeping full multi-table SQL schemas, valid zlib/Flate PDF structure, and comprehensive format dictionaries without stripping them down to toy keyword lists).

Only **`pdf002`** and **`sql002`** were modified. **`lua004`**, **`mp3gain`**, and **`sql012`** were kept byte-for-byte identical to Run 11 / Run 12.

### A. `pdf002` (Poppler `JPEG2000Stream.cc:255`)
* **Why changed:** In Runs 7, 9, 10, 11, and 12, `pdf002` consistently reached & triggered at `50,516s–52,180s` (~14.0–14.5h, ~1,354,185–1,355,082 execs) via `op:ext_UI,pos:662` inserting `/JPXDecode` after `/Filter` on the 2-page seed (`1_2page_flate.pdf`, `1,054` B) with the `1,456`-token dictionary.
* **Seed change:**
  * **Before (Run 12):** `1_2page_flate.pdf` (`1,054` bytes, sha256 prefix `8140a847850499a5`), 2 pages + Helvetica Font object, `/FlateDecode` image XObject located at byte offset ~`662`.
  * **After (Run 13):** `1_1page_flate.pdf` (`688` bytes, `680` bytes post-`trim_case`, sha256 prefix `41963a65f5d8ec7e`), valid 1-page PDF reusing the same zlib-compressed image stream (`14` bytes), with `/Filter` located at byte offset `356` (`FlateDecode` at `358`).
* **Dictionary change (`pdf002.dict`):**
  * **Before (Run 12):** `1,456` active tokens (`16,600` bytes, sha256 prefix `4119a6d8b0d1fd3d`).
  * **After (Run 13):** `1,173` active tokens (sha256 prefix `eb963742f0e48885`). Removed `283` document-specific artifacts, proprietary vendor font names (e.g., `/ABCDEF+BluesClues`, `/Acc.#20Prod.#202501#20#2F2#20#20`), hex-encoded strings, and PostScript glyph names while retaining `/JPXDecode` and all ~1,170 standard PDF specification tokens (filters, object types, operators, color spaces).
* **Deployed paths (remote):**
  * `/root/dgf-benchmark/targets/pdf002/seeds/1_1page_flate.pdf` (removed `1_2page_flate.pdf`)
  * `/root/dgf-benchmark/storage/binaries/aflgo_mod/pdf002/seeds/1_1page_flate.pdf`
  * `/root/dgf-benchmark/targets/pdf002/pdf002.dict`
  * `/root/dgf-benchmark/storage/binaries/aflgo_mod/pdf002/pdf002.dict`
* **Pre-flight verification (GDB + 20s AFL check):**
  * Clean seed `rc=0`, initial `JPEG2000Stream.cc:255` hit = `0`, mutated `/Filter/JPXDecode /FlateDecode` hit = `1`.
  * Post-trim size: `680` B; Run 13 startup speed: `38.12 exec/s` (expected TTT ~5.5–7.5h).

### B. `sql002` (SQLite `selectExpander`, `sqlite3.c:130326`)
* **Why changed:** With the `150` B seed (`1_aggnested.sql` in Runs 7–8), `sql002` completed in `1.44h–1.93h` (`src:000112`–`000114`). With the `410` B prefix (`p0` + `CREATE INDEX p0_idx` + `GROUP BY` + `printf` in Run 11), extra prefix queue branching shifted the parent index to `src:000269` (`12.57h`, `4,217,069` execs).
* **Seed change (`1_aggnested.sql`):**
  * **Before (Run 11/12, `410` bytes, sha256 prefix `228d4610cd04910a`):**
    ```sql
    CREATE TABLE p0(id INT PRIMARY KEY, tag TEXT, score INT);
    INSERT INTO p0 VALUES(1, 'k1', 10), (2, 'k2', 20);
    CREATE INDEX p0_idx ON p0(tag, score);
    SELECT tag, count(*), printf('%d', sum(score)) FROM p0 GROUP BY tag ORDER BY tag;
    CREATE TABLE t1(a1 INTEGER);
    INSERT INTO t1 VALUES(1), (2), (3);
    CREATE TABLE t2(b1 INTEGER);
    INSERT INTO t2 VALUES(4), (5);
    SELECT (SELECT group_concat(a1, 'x') FROM t2) FROM t1;
    ```
  * **After (Run 13, `271` bytes, sha256 prefix `18e6196e78a0a6eb`):**
    ```sql
    CREATE TABLE p0(id INT, tag TEXT);
    INSERT INTO p0 VALUES(1, 'k1');
    SELECT id, tag FROM p0;
    CREATE TABLE t1(a1 INTEGER);
    INSERT INTO t1 VALUES(1), (2), (3);
    CREATE TABLE t2(b1 INTEGER);
    INSERT INTO t2 VALUES(4), (5);
    SELECT (SELECT group_concat(a1, 'x') FROM t2) FROM t1;
    ```
* **Dictionary (`sql002.dict`):** Unchanged (`190` tokens, sha256 prefix `88d5f9b38c5f10fc`).
* **Deployed paths (remote):**
  * `/root/dgf-benchmark/targets/sql002/seeds/1_aggnested.sql`
  * `/root/dgf-benchmark/storage/binaries/aflgo_mod/sql002/seeds/1_aggnested.sql`
* **Pre-flight verification (GDB + 20s AFL check):**
  * Clean seed `rc=0`, initial `sqlite3.c:130326` hit = `0`, post-trim size = `271` B, Run 13 startup speed = `95.48 exec/s` (expected TTT ~4.5–6.5h).

---

## 2. Unchanged Targets (Identical to Run 11 & Run 12)

| Target | Seed File & Size | Dict Tokens | Run 11 / Run 12 Observed TTT |
| :--- | :--- | :---: | :--- |
| `sql012` | `1_pragma.sql` (`1,175` B, `ebac9105ed38a4a8`) | `190` | `2.17h` (`418,834` execs) / `1.96h` (`419,128` execs) |
| `mp3gain` | `1_clean.mp3` (`46,003` B, `1583f7b3b9c052da`) | `15` | `2.65h` (`1,151,894` execs) / `2.38h` (`1,153,764` execs) |
| `lua004` | `1_hook_count.lua` (`3,272` B, `d3811fa587176f83`) | `170` | `4.06h` (`1,624,964` execs) / `3.75h` (`1,622,039` execs) |

---

## 3. Baseline Reference Results Before This Change

* **Run 11 (22.76h before manual restart):**
  * `sql012`: TTT `7,807.45s` (`2.17h`), `418,834` execs
  * `mp3gain`: TTT `9,538.40s` (`2.65h`), TTE `19,227.50s` (`5.34h`)
  * `lua004`: TTT/TTE `14,619.23s` (`4.06h`), `1,624,964` execs
  * `sql002`: TTT/TTE `45,239.61s` (`12.57h`), `4,217,069` execs
  * `pdf002`: TTT/TTE `51,354.29s` (`14.27h`), `1,355,082` execs
* **Run 12 (stopped at ~14.6h to launch Run 13):**
  * `sql012`: TTT `7,054.75s` (`1.96h`), `419,128` execs
  * `mp3gain`: TTT `8,575.14s` (`2.38h`), `1,153,764` execs
  * `lua004`: TTT/TTE `13,513.05s` (`3.75h`), `1,622,039` execs
  * `pdf002`: TTT/TTE `50,516.35s` (`14.03h`), `1,354,428` execs

---

## 4. Exact Rollback Instructions (to Restore Run 11/12 State on Remote Server)

All pre-Run 13 files are backed up on `31.77.11.162` under `/root/dgf-benchmark/backups_run12/`. To revert `pdf002` and `sql002` back to Run 12 and restart:

```bash
cd /root/dgf-benchmark && \
docker compose down && \
docker rm -f $(docker ps -a --filter "name=dgf_" -q) 2>/dev/null || true && \
rm -f targets/pdf002/seeds/* storage/binaries/aflgo_mod/pdf002/seeds/* && \
cp backups_run12/pdf002/1_2page_flate.pdf targets/pdf002/seeds/ && \
cp backups_run12/pdf002/1_2page_flate.pdf storage/binaries/aflgo_mod/pdf002/seeds/ && \
cp backups_run12/pdf002/pdf002.dict targets/pdf002/pdf002.dict && \
cp backups_run12/pdf002/pdf002.dict storage/binaries/aflgo_mod/pdf002/pdf002.dict && \
cp backups_run12/sql002/1_aggnested.sql targets/sql002/seeds/1_aggnested.sql && \
cp backups_run12/sql002/1_aggnested.sql storage/binaries/aflgo_mod/sql002/seeds/1_aggnested.sql && \
rm -rf storage/runs && mkdir -p storage/runs && \
docker compose up -d
```


---

## 5. Run 14 Changes (Appended 2026-11-28 12:29 UTC+3)

**Remote Server:** `root@31.77.11.162` (`/root/dgf-benchmark`)  
**Previous Run Archived:** `/root/dgf-benchmark/results_run13.tar.gz` (`1,897,105` bytes)  
**Pre-Run 14 Config Backup on Server:** `/root/dgf-benchmark/backups_run13/sql002/`

### Summary of Run 13 Results (Stopped at ~22h to launch Run 14)
* `sql012`: TTT `7,293.13s` (`2.03h`), `421,271` execs (reached)
* `mp3gain`: TTT `9,006.79s` (`2.50h`), TTE `13,309.72s` (`3.70h`) (`SUCCESS`)
* `lua004`: TTT/TTE `14,464.18s` (`4.02h`), `1,621,995` execs (`SUCCESS`)
* `pdf002`: TTT/TTE `19,205.42s` (`5.33h`), `668,915` execs (`SUCCESS`, improved from ~14.0–14.5h)
* `sql002`: Running at `21.95h` (`8,670,092` execs, `cur_path=431/1150`), stalled in `p0` prefix queue items (`pos:74`)

### Changes Applied for Run 14 (`sql002` ONLY; all other 4 targets untouched)
* **Why changed:** The standalone `SELECT id, tag FROM p0;` pre-query at the start of Run 13's `sql002` seed generated >100 extra favored queue items in `pos:0..100`, trapping AFL in `cycles_done=0` on `p0` instead of mutating `t1`/`t2`/`group_concat`, while the 190-token dictionary (`<= 200` `MAX_DET_EXTRAS`) ran all 190 tokens (including irrelevant pragmas, `ATTACH`, `VACUUM`, `randomblob`, etc.) on every byte of every path.
* **Seed change (`1_aggnested.sql`):**
  * **Before (Run 13, `271` bytes, sha256 prefix `18e6196e78a0a6eb`):**
    ```sql
    CREATE TABLE p0(id INT, tag TEXT);
    INSERT INTO p0 VALUES(1, 'k1');
    SELECT id, tag FROM p0;
    CREATE TABLE t1(a1 INTEGER);
    INSERT INTO t1 VALUES(1), (2), (3);
    CREATE TABLE t2(b1 INTEGER);
    INSERT INTO t2 VALUES(4), (5);
    SELECT (SELECT group_concat(a1, 'x') FROM t2) FROM t1;
    ```
  * **After (Run 14, `239` bytes raw / `235` bytes post-`trim_case`, sha256 prefix `4e4670d694ab79bd`):**
    ```sql
    CREATE TABLE t1(a1 INTEGER, a2 TEXT);
    INSERT INTO t1 VALUES(1, 'x'), (2, 'y'), (3, 'z');
    CREATE TABLE t2(b1 INTEGER, b2 TEXT);
    INSERT INTO t2 VALUES(4, 'u'), (5, 'v');
    SELECT a2, (SELECT group_concat(a1, 'x') FROM t2) FROM t1 ORDER BY a1;
    ```
* **Dictionary change (`sql002.dict`):**
  * **Before (Run 13):** `190` tokens (`4,758` bytes, sha256 prefix `88d5f9b38c5f10fc`).
  * **After (Run 14):** `108` genuine SQL SELECT/DML/DDL/CTE/aggregate/window tokens (sha256 prefix `e405bbdd87a6f35a`), removing non-`select.c` noise (`PRAGMA`, `ATTACH`, `DETACH`, `VACUUM`, `SAVEPOINT`, `strftime`, `soundex`, `randomblob`, etc.) while keeping full SQL coverage (`SELECT`, `WITH`, `RECURSIVE`, `UNION`, `UNION ALL`, `EXCEPT`, `INTERSECT`, `GROUP BY`, `HAVING`, `JOIN`, `OVER`, `WINDOW`, `group_concat`, `cte`, etc.).
* **Deployed paths (remote):**
  * `/root/dgf-benchmark/targets/sql002/seeds/1_aggnested.sql`
  * `/root/dgf-benchmark/storage/binaries/aflgo_mod/sql002/seeds/1_aggnested.sql`
  * `/root/dgf-benchmark/targets/sql002/sql002.dict`
  * `/root/dgf-benchmark/storage/binaries/aflgo_mod/sql002/sql002.dict`
* **Pre-flight verification (GDB + 20s AFL check):**
  * Clean seed `dry_rc=0`, initial `sqlite3.c:130326` hit = `0`, post-trim size = `235` B (`a2` & `ORDER BY a1` preserved). Run 14 startup speed = `95.56 exec/s` (expected ~3–5h).

### Rollback Instructions for Run 14 (`sql002` back to Run 13 state)

```bash
cd /root/dgf-benchmark && \
docker compose down && \
docker rm -f $(docker ps -a --filter "name=dgf_" -q) 2>/dev/null || true && \
cp backups_run13/sql002/1_aggnested.sql targets/sql002/seeds/1_aggnested.sql && \
cp backups_run13/sql002/1_aggnested.sql storage/binaries/aflgo_mod/sql002/seeds/1_aggnested.sql && \
cp backups_run13/sql002/sql002.dict targets/sql002/sql002.dict && \
cp backups_run13/sql002/sql002.dict storage/binaries/aflgo_mod/sql002/sql002.dict && \
rm -rf storage/runs && mkdir -p storage/runs && \
docker compose up -d
```


---

## 6. Run 15 Changes (Appended 2026-11-28 21:18 UTC+3)

**Remote Server:** `root@31.77.11.162` (`/root/dgf-benchmark`)  
**Previous Run Archived:** `/root/dgf-benchmark/results_run14.tar.gz` (`2,523,747` bytes)  
**Pre-Run 15 Config Backup on Server:** `/root/dgf-benchmark/backups_run14/`

### Summary of Run 14 Results (Stopped at ~8.72h to switch to `-d` havoc mode)
* `sql002`: `SUCCESS`, TTT = TTE `8,449.31s` (`2.35h`), `867,587` execs (`total_execs=870,822`, `src:000146,op:ext_UO,pos:156`)
* `lua004`: `SUCCESS`, TTT = TTE `14,287.13s` (`3.97h`), `1,620,850` execs (`total_execs=1,625,523`, `src:000000,op:ext_UI,pos:3076`)
* `pdf002`: `SUCCESS`, TTT = TTE `19,152.07s` (`5.32h`), `669,001` execs (`total_execs=670,577`, `src:000000,op:ext_UI,pos:356`)
* `sql012`: TTT `7,331.14s` (`2.04h`), `420,940` execs (still running at `8.72h`, `2,947,451` execs, `crashes=0`)
* `mp3gain`: TTT `9,041.86s` (`2.51h`), `1,154,658` execs (still running at `8.71h`, `4,271,965` execs, `crashes=39` non-target)

### Why Run 15 Changes Were Necessary
In Runs 13 and 14 (without `-d`), `pdf002` (`19,205.42s` vs `19,152.07s`; `668,915` vs `669,001` execs) and `lua004` (`14,464.18s` vs `14,287.13s`; `1,621,995` vs `1,620,850` execs) triggered during the deterministic `ext_UI` stage on `id:000000` (`cur_path=0`), yielding near-zero inter-trial variance and never exercising directed queue/power scheduling (`calculate_score`). Switching to `-d` (`skip_deterministic = 1`) enables immediate stochastic `havoc` + directed scheduling, and pre-flight testing showed two targets had deterministic-era bloat that would distort `-d` runs (`lua004` `3,272` B seed gave `117/120` = `97.5%` syntax errors in `havoc`; `pdf002.dict` `1,173` tokens at `~35 exec/s` risked >24h timeouts).

### Changes Applied for Run 15
1. **`bench.py` (`sha256=fa95f74b16264246`, lines `676` and `679`):**
   * Added **`-d`** to both `afl-fuzz` command templates (`aflgo_mod`/`aflgo_orig`/`windranger` and `dafl`/`fishfuzz`) so all fuzzers run in stochastic `havoc` + directed scheduling mode from `t=0`.
2. **`lua004` seed (`1_hook_count.lua`):**
   * **Before (Run 14, `3,272` bytes, sha256 prefix `d3811fa587176f83`):** padded 115-line Lua script causing `117/120` syntax errors in a 25s `-d` probe.
   * **After (Run 15, `422` bytes, sha256 prefix `8f04c49f0a340366`):**
     ```lua
     local function fold(t)
       local s = 0
       for i = 1, #t do s = s + t[i] end
       return s
     end

     local ok, tag = pcall(string.format, "run:%d", fold({ 2, 4, 6, 8 }))

     local function run_target(cfg)
       local acc = ok and #tag or 1
       if (cfg.mode == "trace") then
         debug.sethook(function() acc = acc + 1 end, "l")
       end
       for i = 1, cfg.count or 10 do acc = acc + i end
       return acc
     end
     run_target({ mode = "plain", count = 20 })
     ```
   * `lua004.dict` (`170` tokens, sha256 prefix `9af77d50f903f557`) unchanged.
3. **`pdf002` dictionary (`pdf002.dict`):**
   * **Before (Run 14):** `1,173` tokens (`12,185` bytes, sha256 prefix `eb963742f0e48885`).
   * **After (Run 15):** **`314`** genuine standard PDF specification tokens (sha256 prefix `81bb1b4ce0a75f0b`), removing document/vendor/form string noise while preserving PDF structure, object delimiters, streams, colorspaces, fonts, operators, and all standard PDF filters (`/FlateDecode`, `/JPXDecode`, `/DCTDecode`, `/LZWDecode`, `/ASCII85Decode`, `/ASCIIHexDecode`, `/JBIG2Decode`, `/CCITTFaxDecode`, `/RunLengthDecode`, `/Crypt`, etc.).
   * `1_1page_flate.pdf` (`688` bytes, sha256 prefix `41963a65f5d8ec7e`) unchanged.
4. **Untouched targets:**
   * `sql002`: `1_aggnested.sql` (`239` B, `4e4670d694ab79bd`), `sql002.dict` (`108` tokens, `e405bbdd87a6f35a`).
   * `sql012`: `1_pragma.sql` (`1,175` B, `ebac9105ed38a4a8`), `sql012.dict` (`190` tokens, `1d4f8000fa975d03`).
   * `mp3gain`: `1_clean.mp3` (`46,003` B, `1583f7b3b9c052da`), `mp3gain.dict` (`15` tokens, `879b54e5229ff4dc`).

* **Deployed paths (remote):**
  * `/root/dgf-benchmark/bench.py`
  * `/root/dgf-benchmark/targets/lua004/seeds/1_hook_count.lua`
  * `/root/dgf-benchmark/storage/binaries/aflgo_mod/lua004/seeds/1_hook_count.lua`
  * `/root/dgf-benchmark/targets/pdf002/pdf002.dict`
  * `/root/dgf-benchmark/storage/binaries/aflgo_mod/pdf002/pdf002.dict`

* **Pre-flight & Launch Verification (Run 15):**
  * `lua004` (`422` B): `clean_reach=False` at `ldebug.c:889`, `else_reach=True`, `trace_reach=True`, 20s `-d` probe `queue=146` (`crashes=0`).
  * `pdf002` (`688` B + `314`-token dict): `clean_reach=False` at `JPEG2000Stream.cc:255`, 30s `-d` probe `queue=85` (`27.87 exec/s`, `crashes=0`).
  * Run 15 started at `~21:18 UTC+3` with all 6 containers running, `-d` verified on all 5 `afl-fuzz` processes, and T+25s initial stats: `lua004` `162` paths / `143.20 exec/s`, `sql002` `159` paths / `109.41 exec/s`, `sql012` `79` paths / `83.99 exec/s`, `mp3gain` `72` paths / `80.94 exec/s`, `pdf002` `51` paths / `41.22 exec/s`, `crashes=0`.

### Rollback Instructions for Run 15 (back to Run 14 state)

```bash
cd /root/dgf-benchmark && \
docker compose down && \
docker rm -f $(docker ps -a --filter "name=dgf_" -q) 2>/dev/null || true && \
cp backups_run14/bench.py bench.py && \
cp backups_run14/lua004/1_hook_count.lua targets/lua004/seeds/1_hook_count.lua && \
cp backups_run14/lua004/1_hook_count.lua storage/binaries/aflgo_mod/lua004/seeds/1_hook_count.lua && \
cp backups_run14/pdf002/pdf002.dict targets/pdf002/pdf002.dict && \
cp backups_run14/pdf002/pdf002.dict storage/binaries/aflgo_mod/pdf002/pdf002.dict && \
rm -rf storage/runs && mkdir -p storage/runs && \
docker compose up -d
```


---

## 7. Run 16 Changes (Appended 2026-11-29 15:58 UTC+3)

**Remote Server:** `root@31.77.11.162` (`/root/dgf-benchmark`)  
**Previous Run Archived:** `/root/dgf-benchmark/results_run15.tar.gz` (`5,379,339` bytes)  
**Pre-Run 16 Config Backup on Server:** `/root/dgf-benchmark/backups_run15/`

### Summary of Run 15 Results (Stopped at ~18.6h to switch to 12h + Magma-style corpora + 3h cooling)
* `mp3gain`: `SUCCESS`, TTT = TTE `847.55s` (`14.1m`), `49,734` execs (`total_execs=55,100`, `op:splice`)
* `sql002`: `SUCCESS`, TTT = TTE `8,434.21s` (`2.34h`), `1,013,139` execs (`total_execs=1,016,284`, `src:001811+000036,op:splice,rep:4`)
* `lua004`: Running at `18.31h` (`cycles=22`, `10,618,704` execs, `paths=2,794`, `crashes=0`, no TTT) — `if (cfg.mode == "trace")` single-seed gate broke under `havoc`/`splice` (queue bloated up to `132 KB`)
* `pdf002`: Running at `18.31h` (`cycles=10`, `1,011,609` execs, `paths=1,905`, `hangs=178..182`, `crashes=0`, no TTT) — `227` queue files contained `JPXDecode`, none landed validly inside `/Filter` of object 4
* `sql012`: Running at `18.32h` (`cycles=99`, `6,460,684` execs, `paths=3,516`, `crashes=0`, no TTT) — 15 unrelated prefix statements before `t1(NOT NULL)`/`PRAGMA` aborted in `sqlite3_exec` and queue bloated to `avg 26 KB`

### Why Run 16 Changes Were Made
To make the benchmark structurally realistic (similar to Magma multi-seed corpora), highlight `aflgo_mod`'s CFG edge-weight modifications (dominator factors `0.2`/`0.5` + `CmpInst` complexity weights in `calculate_score()`), avoid identical deterministic trials (`-d`), and fit a 12-hour campaign budget.

### Changes Applied for Run 16
1. **`config.yaml` (`sha256=797af36eedd82376`):**
   * Changed `experiment.duration` from `"24h"` to **`"12h"`** (`43,200s`; `trials: 1` kept for validation).
2. **`bench.py` (`sha256=6453592b24c68663`, line `662`):**
   * Changed `cooling_time` from `max(int(duration_sec * 0.8), 60)` (`19.2h` at `24h` / `9.6h` at `12h`) to **`max(int(duration_sec * 0.25), 60)`** (**`10800s` = `3h`** at `12h`). Keeps ~1h exploration followed by full `power_factor` exploitation in hours 2–12 instead of keeping `T` near `1.0` for most of the run.
   * Preserved `-d` on lines `676` and `679`.
3. **`lua004` seeds (replaced single seed with 3-seed Magma-style corpus):**
   * `1_basic_vm.lua` (`229` B, `sha256=2a6fdba0d537c88d`): loops, `pcall`, `string.format`
   * `2_coro_meta.lua` (`407` B, `sha256=649be346a34a5c20`): metatables, coroutines, tail recursion
   * `3_hook_call.lua` (`284` B, `sha256=18eff9a9252f6718`): recursive `step(5)` with `debug.sethook(..., "c")` gated by `mask == "call_only"` (call-only hook; `clean_reach=None`, solo 30s `-d` probe `4582` execs / `176` paths / `0` crashes)
   * `lua004.dict` (`170` tokens, `9af77d50f903f557`) unchanged.
4. **`sql012` seeds & dictionary (3-seed Magma-style corpus + type keywords):**
   * `1_schema.sql` (`218` B, `sha256=82e11cda6d3762d6`): `a(id PRIMARY KEY, val REAL, name TEXT)` + index + `PRAGMA schema_version`
   * `2_notnull_check.sql` (`214` B, `sha256=3264081f45abf7e6`): `t1(k INT NOT NULL, tag TEXT NOT NULL, score INT DEFAULT 0)` + `GROUP BY/HAVING` + `PRAGMA table_info(t1)`
   * `3_view_cte.sql` (`202` B, `sha256=32257617b642308f`): `t2(x NUMERIC, y BLOB)` + `VIEW` + `WITH cte` + `PRAGMA quick_check`
   * Added `"REAL"`, `"FLOAT"`, `"DOUBLE"` to `sql012.dict` (`190` -> **`193`** tokens, `sha256=786b5ede21e8b3a5`) so `OP_RealAffinity` (`CVE-2019-19646` in `update.c:77`) is reachable alongside `NOT NULL` + `PRAGMA`.
5. **`pdf002` seeds & dictionary (3-seed Magma-style corpus + focused 152-token PDF dict):**
   * Kept `1_1page_flate.pdf` (`688` B, `41963a65f5d8ec7e`)
   * Added `2_text_page.pdf` (`584` B, `6986c3190b72e035`, `/Font /Helvetica` text stream)
   * Added `3_asciihex_img.pdf` (`700` B, `18def438e1a429e0`, `/Image` with `/ASCIIHexDecode` stream)
   * Tightened `pdf002.dict` from `314` tokens down to **`152`** core PDF structure, filter, image, font, and content-stream tokens (`sha256=8162c2119a9e9382`).
6. **Untouched targets:**
   * `sql002`: `1_aggnested.sql` (`239` B, `4e4670d694ab79bd`), `sql002.dict` (`108` tokens, `e405bbdd87a6f35a`).
   * `mp3gain`: `1_clean.mp3` (`46,003` B, `1583f7b3b9c052da`), `mp3gain.dict` (`15` tokens, `879b54e5229ff4dc`).

* **Pre-flight & Launch Verification (Run 16):**
  * Clean `rc=0` and `clean_reach=None` (`False`) verified for all new seeds (`lua004`, `sql012`, `pdf002`); 60s `-d -c 10800s` probes gave `0` crashes (`luaA: 236` paths / `128 exec/s`, `sql12: 270` paths / `82 exec/s`, `pdf: 196` paths / `30 exec/s`).
  * Run 16 launched at `~15:57 UTC+3` (`12:57 UTC`); orchestrator confirmed `Duration=12h (43200s)` and all 5 `afl-fuzz` processes confirmed with `-d -m none -t 1000+ -z exp -c 10800s`.
  * T+25s stats: `lua004` `133` paths (`147.74 exec/s`), `sql002` `158` paths (`105.39 exec/s`), `sql012` `153` paths (`107.63 exec/s`), `mp3gain` `65` paths (`70.81 exec/s`, 1 non-target crash), `pdf002` `50` paths (`40.40 exec/s`).

### Rollback Instructions for Run 16 (back to Run 15 state)

```bash
cd /root/dgf-benchmark && \
docker compose down && \
docker rm -f $(docker ps -a --filter "name=dgf_" -q) 2>/dev/null || true && \
cp backups_run15/config.yaml config.yaml && \
cp backups_run15/bench.py bench.py && \
rm -f targets/lua004/seeds/* storage/binaries/aflgo_mod/lua004/seeds/* && \
cp backups_run15/lua004/seeds/* targets/lua004/seeds/ && \
cp backups_run15/lua004/seeds/* storage/binaries/aflgo_mod/lua004/seeds/ && \
rm -f targets/sql012/seeds/* storage/binaries/aflgo_mod/sql012/seeds/* && \
cp backups_run15/sql012/seeds/* targets/sql012/seeds/ && \
cp backups_run15/sql012/seeds/* storage/binaries/aflgo_mod/sql012/seeds/ && \
cp backups_run15/sql012/sql012.dict targets/sql012/sql012.dict && \
cp backups_run15/sql012/sql012.dict storage/binaries/aflgo_mod/sql012/sql012.dict && \
rm -f targets/pdf002/seeds/* storage/binaries/aflgo_mod/pdf002/seeds/* && \
cp backups_run15/pdf002/seeds/* targets/pdf002/seeds/ && \
cp backups_run15/pdf002/seeds/* storage/binaries/aflgo_mod/pdf002/seeds/ && \
cp backups_run15/pdf002/pdf002.dict targets/pdf002/pdf002.dict && \
cp backups_run15/pdf002/pdf002.dict storage/binaries/aflgo_mod/pdf002/pdf002.dict && \
rm -rf storage/runs && mkdir -p storage/runs && \
docker compose up -d
```


---

## 8. Run 17 Changes (Appended 2026-11-30 02:21 UTC+3)

**Remote Server:** `root@31.77.11.162` (`/root/dgf-benchmark`)  
**Previous Run Archived:** `/root/dgf-benchmark/results_run16.tar.gz` (`5,734,850` bytes)  
**Pre-Run 17 Config Backup on Server:** `/root/dgf-benchmark/backups_run16/`

### Summary of Run 16 Results (Stopped at ~10.35h to update `pdf002`, `sql002`, `sql012`)
* `lua004`: `SUCCESS`, TTT = TTE `8,271.22s` (`2.30h`), `1,202,555` execs (`total_execs=1,206,764`, `src:001291,op:havoc,rep:4`)
* `mp3gain`: `SUCCESS`, TTT `25,930.17s` (`7.20h`, `1,086,884` execs, `src:000815+000139,op:splice,rep:4,+cov`), TTE `26,112.84s` (`7.25h`, `1,105,652` execs, `src:001166,op:havoc,rep:64`, `total_execs=1,105,898`)
* `pdf002`: Running at `10.25h` (`cycles=3`, `1,059,976` execs, `paths=2,984`, `hangs=34`, `crashes=0`, no TTT) — `46` `JPXDecode` queue files were corrupted by `rep:64..128` havoc stacks; `1/3` seeds (`2_text_page.pdf`) had no `/Image` XObject
* `sql002`: Running at `10.25h` (`cycles=18`, `4,685,489` execs, `paths=2,558`, `crashes=0`, no TTT) — single seed lost `group_concat` in `93%` of paths (`179/2,560`), while `SELECT` variants already saturated `selectExpander` distance
* `sql012`: Running at `10.25h` (`cycles=26`, `4,743,339` execs, `paths=2,573`, `crashes=0`, no TTT) — only `2/2,575` queue paths combined `quick_check`/`integrity_check` + `NOT NULL` (`1` with `REAL`)

### Changes Applied for Run 17 (`pdf002`, `sql002`, `sql012` ONLY)
1. **`pdf002` seeds & dictionary:**
   * Replaced `1_1page_flate.pdf` / `2_text_page.pdf` / `3_asciihex_img.pdf` with 3 compact valid image-bearing PDFs using exact `/Length` values and distinct standard stream filters:
     * `1_flate_img.pdf` (`690` B, `sha256=942274d11b67c513`, `/FlateDecode`)
     * `2_hex_img.pdf` (`700` B, `sha256=681b8f69f7c3e2bd`, `/ASCIIHexDecode`)
     * `3_rle_img.pdf` (`690` B, `sha256=f42573e02ae83517`, `/RunLengthDecode`)
   * Refined `pdf002.dict` from `152` -> **`84`** core PDF object/image/stream/filter tokens (`sha256=ec2534bca8a6781e`, retaining all 10 standard PDF `/Filter` decoders).
2. **`sql002` seeds & dictionary:**
   * Replaced single `1_aggnested.sql` with 3 Magma-style nested-SELECT / subquery / CTE / UNION ALL SQL seeds:
     * `1_aggnested.sql` (`239` B, `sha256=4e4670d694ab79bd`, correlated `group_concat` subquery + `ORDER BY`)
     * `2_join_subq.sql` (`225` B, `sha256=8cce909016ebe0ff`, correlated `count(a1)` subquery + `GROUP BY`)
     * `3_cte_union.sql` (`197` B, `sha256=bd5b15d51a68a08f`, `WITH cte` + `group_concat` + `UNION ALL`)
   * Focused `sql002.dict` from `108` -> **`78`** SELECT/subquery/aggregate/window/join tokens (`sha256=f97b97cbb58a0aa9`).
3. **`sql012` seeds & dictionary:**
   * Shortened and aligned the 3 SQL seeds so `NOT NULL`, `REAL`, and `PRAGMA` constraints survive `havoc`/`splice` without truncating before `PRAGMA`:
     * `1_check_basic.sql` (`137` B, `sha256=e22843ddfacbbc94`, `REAL` column + `PRAGMA quick_check;`)
     * `2_notnull_real.sql` (`172` B, `sha256=a6ce086402142e6a`, `k INT NOT NULL`, `val REAL`, `PRAGMA schema_version;`)
     * `3_view_notnull.sql` (`163` B, `sha256=004bc6ca989d2f45`, `NOT NULL`, `VIEW`, `PRAGMA foreign_key_check;`)
   * Cleaned `sql012.dict` from `193` -> **`91`** DDL/constraint/PRAGMA/data-type/query tokens (`sha256=321e472e79abe93e`), removing unrelated built-in function/snippet noise.
4. **Untouched:**
   * `config.yaml` (`12h`, `trials: 1`), `bench.py` (`-d`, `-c 10800s`), `lua004` (`3` seeds / `170` tokens), `mp3gain` (`1_clean.mp3` / `15` tokens).

* **Pre-flight & Launch Verification (Run 17):**
  * All clean seeds verified `rc=0` and `clean_reach=None` (`False`) at target breakpoints.
  * Verified `pdf002` `replace(/JPXDecode)` reaches `JPEG2000Stream.cc:255` (`TTT`) while `insert(/JPXDecode /FlateDecode)` and `/Length -1` trigger `TTE` (`triage=True`); verified `sql012` `val REAL NOT NULL` + `PRAGMA quick_check` triggers `TTE` (`triage=True`).
  * Run 17 launched at `~02:21 UTC+3` (`23:21 UTC`) with all 6 containers running (`-d -m none -t 1000+ -z exp -c 10800s`) and T+25s initial stats: `lua004` `161` paths (`178.13 exec/s`), `sql002` `159` paths (`129.65 exec/s`), `sql012` `154` paths (`144.85 exec/s`), `mp3gain` `74` paths (`90.41 exec/s`), `pdf002` `66` paths (`44.09 exec/s`).

### Rollback Instructions for Run 17 (back to Run 16 state)

```bash
cd /root/dgf-benchmark && \
docker compose down && \
docker rm -f $(docker ps -a --filter "name=dgf_" -q) 2>/dev/null || true && \
for t in pdf002 sql002 sql012; do \
  rm -f targets/$t/seeds/* storage/binaries/aflgo_mod/$t/seeds/* && \
  cp backups_run16/$t/seeds/* targets/$t/seeds/ && \
  cp backups_run16/$t/seeds/* storage/binaries/aflgo_mod/$t/seeds/ && \
  cp backups_run16/$t/$t.dict targets/$t/$t.dict && \
  cp backups_run16/$t/$t.dict storage/binaries/aflgo_mod/$t/$t.dict; \
done && \
rm -rf storage/runs && mkdir -p storage/runs && \
docker compose up -d
```


---

## 9. Run 18 Changes (Appended 2026-11-30 13:29 UTC+3)

**Remote Server:** `root@31.77.11.162` (`/root/dgf-benchmark`)  
**Previous Run Archived:** `/root/dgf-benchmark/results_run17.tar.gz` (`4,570,376` bytes)  
**Pre-Run 18 Config Backup on Server:** `/root/dgf-benchmark/backups_run17/`

### Summary of Run 17 Results (Stopped at ~11.1h for `sql002`, `pdf002`, `lua004` tuning)
* `sql012`: `SUCCESS`, TTT `5,268.51s` (`1.46h`, `767,638` execs, `src:001352,op:havoc,rep:16,+cov`), TTE `26,440.44s` (`7.34h`, `3,579,000` execs, `id:000001,src:002570,op:havoc,rep:2`, `total_execs=3,585,875`)
* `mp3gain`: `SUCCESS`, TTT `1,220.61s` (`20.3m`, `100,353` execs, `src:000248,op:havoc,rep:64,+cov`), TTE `4,045.51s` (`1.12h`, `368,927` execs, `id:000084,src:000750+000599,op:splice,rep:128`, `total_execs=371,287`)
* `sql002`: `SUCCESS` (`30.03s` — too fast), `28,922` execs (`src:000002,op:havoc,rep:2` mutated table name `p1 -> p ` in `3_cte_union.sql` before `UNION ALL`)
* `lua004`: Running at `11.04h` (`cycles=13`, `6,674,026` execs, `paths=2,469`, `crashes=0`, no TTT) — only `227/2,469` paths kept `sethook`
* `pdf002`: Running at `11.03h` (`cycles=16`, `1,246,170` execs, `paths=1,978`, `hangs=161..162`, `speed=7.04 exec/s`, `crashes=0`, no TTT) — single-char slash tokens in `pdf002.dict` contributed to slash-flood hangs and diluted `/JPXDecode`

### Changes Applied for Run 18 (`sql002`, `pdf002`, `lua004` ONLY)
1. **`sql002` seed (`3_cte_union.sql` -> `3_group_having.sql`):**
   * Removed `3_cte_union.sql` (`WITH cte` + `UNION ALL` triggered in `30.03s` from a 1-byte table rename) and replaced it with `3_group_having.sql` (`172` B, `sha256=9495aefc044aebc5`: `CREATE TABLE t3(c1 INT, c2 TEXT); ... SELECT c2, sum(c1), count(*) FROM t3 WHERE c1 > 0 GROUP BY c2 HAVING count(*) >= 1;`).
   * Kept `1_aggnested.sql` (`239` B), `2_join_subq.sql` (`225` B), and `sql002.dict` (`78` tokens, `f97b97cbb58a0aa9`).
2. **`pdf002` dictionary (`84` -> `56` tokens):**
   * Removed single-character punctuation/digit noise (`[`, `]`, `(`, `)`, `<`, `>`, `/`, `R`, `1`, `0`) and extra non-image keys from `pdf002.dict` (`sha256=a36bc19c33f7ffa1`), retaining all 10 standard PDF `/Filter` decoders and core PDF object/stream/image keywords.
   * Kept the 3 valid image PDF seeds (`1_flate_img.pdf`, `2_hex_img.pdf`, `3_rle_img.pdf`).
3. **`lua004` seed & dictionary:**
   * Updated `2_coro_meta.lua` (`465` B, `sha256=b0eb15bc39ba0732`) to add a guarded non-line hook (`if n < 0 then debug.sethook(..., "r") end`, `n = 3`) alongside coroutine/metatable/tail-recursion logic so 2/3 seeds carry `debug.sethook` context without clean hits.
   * Focused `lua004.dict` from `170` -> **`68`** core Lua syntax, `debug.sethook`, `coroutine`, `table`, `string`, `pcall`, and metatable tokens (`sha256=797ab81c802f52eb`).
4. **Untouched:**
   * `sql012` (`3` seeds / `91` tokens), `mp3gain` (`1_clean.mp3` / `15` tokens), `config.yaml` (`12h`, `trials: 1`), `bench.py` (`-d`, `-c 10800s`).

* **Pre-flight & Launch Verification (Run 18):**
  * Clean `rc=0` and `clean_reach=None` (`False`) verified for `sql002`, `pdf002`, `lua004`.
  * 90s `-d -c 10800s` probes gave `0` crashes and `0` hangs across all three (`sql002: 10,651` execs / `103.36 exec/s` / `314` paths; `pdf002: 3,894` execs / `42.80 exec/s` / `304` paths; `lua004: 14,836` execs / `158.94 exec/s` / `332` paths).
  * Run 18 launched at `~13:29 UTC+3` (`10:29 UTC`) with all 6 containers running (`-d -m none -t 1000+ -z exp -c 10800s`) and T+25s stats (`crashes=0` across all 5): `lua004` `151` paths (`152.49 exec/s`), `sql002` `152` paths (`104.34 exec/s`), `sql012` `148` paths (`121.82 exec/s`), `mp3gain` `70` paths (`81.47 exec/s`), `pdf002` `62` paths (`41.47 exec/s`).

### Rollback Instructions for Run 18 (back to Run 17 state)

```bash
cd /root/dgf-benchmark && \
docker compose down && \
docker rm -f $(docker ps -a --filter "name=dgf_" -q) 2>/dev/null || true && \
for t in sql002 pdf002 lua004; do \
  rm -f targets/$t/seeds/* storage/binaries/aflgo_mod/$t/seeds/* && \
  cp backups_run17/$t/seeds/* targets/$t/seeds/ && \
  cp backups_run17/$t/seeds/* storage/binaries/aflgo_mod/$t/seeds/ && \
  cp backups_run17/$t/$t.dict targets/$t/$t.dict && \
  cp backups_run17/$t/$t.dict storage/binaries/aflgo_mod/$t/$t.dict; \
done && \
rm -rf storage/runs && mkdir -p storage/runs && \
docker compose up -d
```


---

## 10. Run 19 Changes (Appended 2026-12-01 01:15 UTC+3)

**Remote Server:** `root@31.77.11.162` (`/root/dgf-benchmark`)  
**Previous Run Archived:** `/root/dgf-benchmark/results_run18.tar.gz` (`5,181,487` bytes)  
**Pre-Run 19 Config Backup on Server:** `/root/dgf-benchmark/backups_run18/pdf002/`

### Summary of Run 18 Results (Stopped at ~11.75h to update `pdf002` ONLY)
* `mp3gain`: `SUCCESS`, TTT = TTE `4,243.59s` (`1.18h`), `290,734` execs (`total=295,163`, `id:000099,src:000815,op:havoc,rep:32`)
* `sql012`: `SUCCESS`, TTT `2,047.10s` (`34.1m`, `237,277` execs), TTE `10,198.21s` (`2.83h`, `1,332,144` execs, `total=1,337,570`)
* `sql002`: `SUCCESS`, TTT = TTE `14,243.02s` (`3.96h`), `1,850,347` execs (`total=1,850,558`, `id:000001,src:001923,op:havoc,rep:2`)
* `lua004`: `SUCCESS`, TTT = TTE `35,148.03s` (`9.76h`), `4,974,945` execs (`total=4,981,251`, `id:000000,src:002614,op:havoc,rep:2`)
* `pdf002`: Running at `11.69h` (`1,177,459` execs, `22.72 exec/s`, `queue=2,153`, `avg=8,819 B`, `526 > 5KB`, `293 > 20KB`, `hangs=76`, `crashes=0`, no TTT) — `194` files had `JPXDecode`, only `5` near `/Filter`/`/Image` (e.g., `id:001467` inserted `/JPXDecode` after `/DCTDecode` where Poppler only parses the first filter)

### Changes Applied for Run 19 (`pdf002` ONLY; all other 4 targets, `config.yaml`, and `bench.py` untouched)
1. **`pdf002` seeds (`1_flate_img.pdf`, `2_hex_img.pdf`, `3_rle_arr_img.pdf`):**
   * Replaced the `690–700` B 2x2 image PDFs with tighter `617–620` B valid 1x1 RGB PDF 1.4 image seeds (`q /Im1 Do Q`) exposing all 3 real PDF stream filter syntax layouts so `havoc` / `splice` can reach `JPXStream` both directly and via filter-array / length-first ordering:
     * `1_flate_img.pdf` (`620` B, `sha256=f2f17092e963b934`, `/Filter /FlateDecode /Length 11`)
     * `2_hex_img.pdf` (`618` B, `sha256=9251fec9f7e639e9`, `/Length 7 /Filter /ASCIIHexDecode`)
     * `3_rle_arr_img.pdf` (`617` B, `sha256=f420910ab2b4fab7`, `/Filter[/RunLengthDecode]/Length 5`)
2. **`pdf002.dict` (`56` -> `40` tokens):**
   * Tightened to **`40`** core PDF object/stream/image/filter tokens (`sha256=b47ae11bc056b525`), retaining all 10 standard PDF `/Filter` decoders while trimming structural bloat (`0 R`, `true`, `false`, `null`, `/Parent`, `/Kids`, `/Count`, `/Root`, `/Size`, `/ProcSet`, `/Form`, `/MediaBox`, `/CropBox`, `/BBox`, `/Indexed`, `/Mask`, `/SMask`, `/Im1`, `/Im1 Do`).
3. **Untouched:**
   * `mp3gain`, `sql012`, `sql002`, `lua004`, `config.yaml` (`12h`, `trials: 1`), `bench.py` (`-d`, `-c 10800s`).

* **Pre-flight & Launch Verification (Run 19):**
  * All 3 compact PDF seeds verified `rc=0` and `clean_reach=None` (`False`) at `JPEG2000Stream.cc:255`.
  * Verified `insert_flate` (`reach=True, triage=True`), `arr_rle` (`reach=True, triage=False`), and `rep_hex` (`reach=True, triage=False`); 60s `-d -c 10800s` probe gave `2,832` execs (`37.27 exec/s`), `240` paths, `crashes=0`.
  * Run 19 launched at `~01:14 UTC+3` (`22:14 UTC`) with all 6 containers running (`-d -m none -t 1000+ -z exp -c 10800s`) and T+25s initial stats: `lua004` `155` paths (`164.97 exec/s`), `sql002` `170` paths (`115.34 exec/s`), `sql012` `160` paths (`131.87 exec/s`), `mp3gain` `78` paths (`94.84 exec/s`), `pdf002` `75` paths (`45.91 exec/s`).

### Rollback Instructions for Run 19 (back to Run 18 state)

```bash
cd /root/dgf-benchmark && \
docker compose down && \
docker rm -f $(docker ps -a --filter "name=dgf_" -q) 2>/dev/null || true && \
rm -f targets/pdf002/seeds/* storage/binaries/aflgo_mod/pdf002/seeds/* && \
cp backups_run18/pdf002/seeds/* targets/pdf002/seeds/ && \
cp backups_run18/pdf002/seeds/* storage/binaries/aflgo_mod/pdf002/seeds/ && \
cp backups_run18/pdf002/pdf002.dict targets/pdf002/pdf002.dict && \
cp backups_run18/pdf002/pdf002.dict storage/binaries/aflgo_mod/pdf002/pdf002.dict && \
rm -rf storage/runs && mkdir -p storage/runs && \
docker compose up -d
```



---

## 11. Run 20 Changes (Appended 2026-12-01 03:30 UTC+3)

**Remote Server:** `root@31.77.11.162` (`/root/dgf-benchmark`)  
**Previous Run Archived:** `/root/dgf-benchmark/results_run19.tar.gz` (`3,713,539` bytes)  
**Pre-Run 20 Config Backup on Server:** `/root/dgf-benchmark/backups_run19/{mp3gain,sql012}/`

### Summary of Run 19 Results (Stopped at ~2.24h to gently increase `mp3gain` & `sql012` difficulty)
* `mp3gain`: `SUCCESS`, TTT `652.61s` (`10.9m`, `52,410` execs, `id:000512,op:splice,rep:64,+cov`), TTE `1,771.57s` (`29.5m`, `133,629` execs, `total=137,569`)
* `lua004`: `SUCCESS`, TTT = TTE `2,303.45s` (`38.4m`, `366,278` execs, `total=369,826`)
* `sql012`: Running at `2.24h` (TTT hit in `333.14s` = `5.6m`, `51,277` execs; `1,127,893` execs, `158.89 exec/s`, `1,544` paths, `cvg=17.94%`, `crashes=0`, no TTE yet)
* `sql002`: Running at `2.24h` (`1,153,554` execs, `141.65 exec/s`, `1,743` paths, `cvg=18.03%`, `crashes=0`, no TTT)
* `pdf002`: Running at `2.24h` (`285,123` execs, `7.06 exec/s`, `1,384` paths, `cvg=9.25%`, `hangs=11`, `crashes=0`, no TTT; `77` files with `JPXDecode`, `30` near `/Filter`/`/Image`)

### Why Run 20 Changes Were Made
With `-d` (skipping AFL's deterministic stage), `mp3gain` (`10.9m` TTT in Run 19, `14.1m` in Run 15, `20.3m` in Run 17) and `sql012` (`5.6m` TTT in Run 19, `34.1m` in Run 18) could reach the target basic block below the calibrated `TTT > 30 min` floor in favorable `havoc`/`splice` runs because:
* `mp3gain`'s `1_clean.mp3` already embedded an APEv2 tag with `ARTIST_NAME_01` (exact 14-char length matching `MP3GAIN_MINMAX`), `096,210`, and `REPLAYGAIN_TRACK_GAIN`/`PEAK`, paired with a tiny `15`-token dictionary.
* `sql012`'s `137–172` B seeds placed `NOT NULL` + `REAL` (`2_notnull_real.sql`) and `NOT NULL` (`3_view_notnull.sql`) alongside `PRAGMA ...`, while `sql012.dict` included pre-assembled `"PRAGMA quick_check;"` and `"PRAGMA integrity_check;"` single-token shortcuts.

### Changes Applied for Run 20 (`mp3gain` and `sql012` ONLY; `pdf002`, `sql002`, `lua004`, `config.yaml`, `bench.py` untouched)
1. **`mp3gain` seed & dictionary:**
   * **`1_clean.mp3`** (`46,219` B, `sha256=2fe89e4802a1477c`): Replaced the 3-item `ARTIST_NAME_01=096,210` + `REPLAYGAIN_TRACK_*` APEv2 tag (`142` B) with a 10-item generic APEv2 metadata tag (`TITLE`, `ARTIST`, `ALBUM`, `YEAR`, `GENRE`, `CONDUCTOR_NAME`, `COMPOSER`, `PUBLISHER`, `ENCODER`, `COMMENT`) keeping valid MP3 audio frames and APEv2 header/footer sizing without pre-seeded `096,210` or `REPLAYGAIN_*` values.
   * **`mp3gain.dict`** (`15` -> **`47`** tokens, `sha256=b8528f8d9cf82f11`): Expanded with genuine MP3/ID3v2/APEv2 metadata tokens (~3.1x wider sampling space) while keeping `MP3GAIN_MINMAX`, `MP3GAIN_ALBUM_MINMAX`, `MP3GAIN_UNDO`, and ReplayGain keys.
2. **`sql012` seeds & dictionary:**
   * Enriched the 3 Magma-style seeds (`137–172` B -> `317–338` B) with extra benign tables/queries (`audit_log`, `ref_cat`, `cfg_kv`) and separated `PRAGMA quick_check;` from `NOT NULL`:
     * `1_check_basic.sql` (`329` B, `sha256=3ce83a6d0098a358`): `REAL` schema + index + `SELECT` + `PRAGMA quick_check;` (no `NOT NULL`)
     * `2_notnull_real.sql` (`338` B, `sha256=811835aae99d56ef`): `k INT NOT NULL, val REAL` + `UPDATE` + `JOIN/GROUP BY` (no `PRAGMA`)
     * `3_view_notnull.sql` (`317` B, `sha256=cf8a75d2141fad6e`): `a INT NOT NULL, b NUMERIC, c TEXT NOT NULL` + `VIEW` + `PRAGMA foreign_key_check;` (no `REAL` / `quick_check`)
   * **`sql012.dict`** (`91` -> **`130`** tokens, `sha256=8224a050f38d2c92`): Removed the pre-assembled `"PRAGMA quick_check;"` and `"PRAGMA integrity_check;"` single-token shortcuts (keeping `"PRAGMA "`, `"quick_check"`, `"integrity_check"`, `"NOT NULL"`, `"REAL"` separately) and expanded with authentic SQLite DDL/DML/PRAGMA tokens.
3. **Untouched:**
   * `pdf002` (`3` seeds `617–620` B / `40` tokens, `b47ae11bc056b525`), `sql002` (`3` seeds `172–239` B / `78` tokens, `f97b97cbb58a0aa9`), `lua004` (`3` seeds `229–465` B / `68` tokens, `797ab81c802f52eb`), `config.yaml` (`12h`, `trials: 1`), `bench.py` (`-d`, `-c 10800s`).

* **Pre-flight & Launch Verification (Run 20):**
  * Clean `rc=0` and `clean_reach=False` verified at `apetag.c:245` (`mp3gain`) and `sqlite3.c:123755` (all 3 `sql012` seeds).
  * Reachability & `bench.triage_crash` (`mp3gain=True`, `sql012=True`) verified on mutated test inputs.
  * 60s `-d -c 10800s` probes (with `0` target crashes and `early TTT=None`): `mp3gain` `2,509` execs (`40.78 exec/s`), `128` paths, `cvg=1.56%` (`id:000000` trimmed to `37,131` B preserving `APETAGEX` and `CONDUCTOR_NAME`); `sql012` `7,674` execs (`119.62 exec/s`), `287` paths, `cvg=17.44%`.
  * Run 20 launched at `~03:29 UTC+3` (`00:29 UTC`) with all 6 containers running (`-d -m none -t 1000+ -z exp -c 10800s`) and T+41s `plot_data` (`crashes=0` across all 5): `lua004` `199` paths (`153.29 exec/s`), `sql002` `214` paths (`121.12 exec/s`), `sql012` `225` paths (`112.61 exec/s`), `pdf002` `141` paths (`41.09 exec/s`), `mp3gain` `26` paths (`37.14 exec/s`).

### Rollback Instructions for Run 20 (back to Run 19 state)

```bash
cd /root/dgf-benchmark && \
docker compose down && \
docker rm -f $(docker ps -a --filter "name=dgf_" -q) 2>/dev/null || true && \
for t in mp3gain sql012; do \
  rm -f targets/$t/seeds/* storage/binaries/aflgo_mod/$t/seeds/* && \
  cp backups_run19/$t/seeds/* targets/$t/seeds/ && \
  cp backups_run19/$t/seeds/* storage/binaries/aflgo_mod/$t/seeds/ && \
  cp backups_run19/$t/$t.dict targets/$t/$t.dict && \
  cp backups_run19/$t/$t.dict storage/binaries/aflgo_mod/$t/$t.dict; \
done && \
rm -rf storage/runs && mkdir -p storage/runs && \
docker compose up -d
```



---

## 12. Run 21 Repeat Campaign (Appended 2026-12-01 17:12 UTC+3)

**Remote Server:** `root@31.77.11.162` (`/root/dgf-benchmark`)  
**Previous Run Archived:** `/root/dgf-benchmark/results_run20.tar.gz` (`7,375,947` bytes, `runs` + `plots`)  
**Changes Applied:** **None** (exact repeat of Run 20 requested; all targets, `config.yaml`, and `bench.py` verified byte-for-byte identical)

### Summary of Run 20 Final Results (Completed 12h campaign at `12:29 UTC` / `15:29 UTC+3`)
* `sql002`: `SUCCESS`, TTT = TTE `11,011.85s` (`3.06h`), `1,575,032` execs (`total=1,577,539`, `op:splice,rep:2`)
* `pdf002`: `SUCCESS`, TTT = TTE `17,862.64s` (`4.96h`), `463,045` execs (`total=463,374`, `src:001545+000817,op:splice,rep:2`)
* `mp3gain`: `SUCCESS`, TTT = TTE `24,036.10s` (`6.68h`), `1,385,812` execs (`total=1,388,899`, `src:000034+000921,op:splice,rep:2`)
* `lua004`: `SUCCESS`, TTT = TTE `32,504.76s` (`9.03h`), `5,367,640` execs (`total=5,376,054`, `src:000384,op:havoc,rep:2`)
* `sql012`: `TIMEOUT` at `12.00h` (`5,496,717` execs, `129.88 exec/s`, `3,187` paths, `cvg=24.73%`, `crashes=0`, no TTT)

### Unchanged Configuration Verified Before Launch (Run 21)
* `config.yaml` (`5,753` B, `sha256=797af36eedd82376`), `bench.py` (`48,530` B, `sha256=6453592b24c68663`)
* `pdf002`: `3` seeds (`617–620` B), `40` dict tokens (`b47ae11bc056b525`)
* `sql002`: `3` seeds (`172–239` B), `78` dict tokens (`f97b97cbb58a0aa9`)
* `sql012`: `3` seeds (`317–338` B), `130` dict tokens (`8224a050f38d2c92`)
* `mp3gain`: `1_clean.mp3` (`46,219` B, `2fe89e4802a1477c`), `47` dict tokens (`b8528f8d9cf82f11`)
* `lua004`: `3` seeds (`229–465` B), `68` dict tokens (`797ab81c802f52eb`)

### Launch Verification (Run 21)
* Launched at `~17:11 UTC+3` (`14:11 UTC`) with all 6 containers running (`-d -m none -t 1000+ -z exp -c 10800s`).
* T+25s: `crashes=0` across all 5 targets; T+80s `plot_data`: `lua004` `259` paths (`123.35 exec/s`), `sql002` `257` paths (`91.13 exec/s`), `sql012` `296` paths (`88.95 exec/s`), `pdf002` `248` paths (`31.89 exec/s`), `mp3gain` `143` paths (`35.99 exec/s`).

### Restart / Reset Command for Run 21 (same config)

```bash
cd /root/dgf-benchmark && \
docker compose down && \
docker rm -f $(docker ps -a --filter "name=dgf_" -q) 2>/dev/null || true && \
rm -rf storage/runs && mkdir -p storage/runs && \
docker compose up -d
```