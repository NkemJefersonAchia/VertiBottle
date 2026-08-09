# Partitioning readings on Postgres

`readings` is by far the largest table: one row per sensor per parameter
every few minutes. At 6 parameters × 30 s per node that is about 17,000
rows per node per day. Rollups (`reading_rollups`) keep charts fast, and
`prune_old_data` deletes raw rows older than `RETENTION_HOURS`, but on a
big network the deletes themselves get slow. Partitioning by month turns
pruning into dropping a table.

## Option 1: TimescaleDB (preferred)

If the `timescaledb` extension is installed, the app turns `readings` into
a hypertable at startup (`try_enable_timescale`). Nothing else is needed.
Add a retention policy instead of relying on the app's prune:

```sql
SELECT add_retention_policy('readings', INTERVAL '180 days');
-- and set RETENTION_HOURS=0 so the app does not prune as well
```

## Option 2: native declarative partitioning

Do this once, during a maintenance window, after taking a backup.

```sql
BEGIN;
ALTER TABLE readings RENAME TO readings_old;

CREATE TABLE readings (LIKE readings_old INCLUDING DEFAULTS)
  PARTITION BY RANGE (ts);
-- Postgres needs the partition key in the primary key.
ALTER TABLE readings ADD PRIMARY KEY (id, ts);
CREATE INDEX ix_readings_site_param_ts ON readings (site_id, parameter, ts);

CREATE TABLE readings_2026_08 PARTITION OF readings
  FOR VALUES FROM ('2026-08-01') TO ('2026-09-01');
CREATE TABLE readings_2026_09 PARTITION OF readings
  FOR VALUES FROM ('2026-09-01') TO ('2026-10-01');
-- … one per month you hold data for, plus the next two months.
CREATE TABLE readings_default PARTITION OF readings DEFAULT;

INSERT INTO readings SELECT * FROM readings_old;
SELECT setval(pg_get_serial_sequence('readings_old', 'id'), (SELECT max(id) FROM readings));
COMMIT;
DROP TABLE readings_old;
```

Create next month's partition before it starts (a monthly cron job), and
drop old months instead of deleting rows:

```sql
DROP TABLE readings_2026_02;
```

Set `RETENTION_HOURS=0` once you prune by dropping partitions, so
the app does not also delete row by row.
