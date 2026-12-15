-- NSE Participant-wise Open Interest (F&O positioning: Client, DII, FII, Pro).
-- Stored daily from fao_participant_oi_DDMMYYYY.csv so FII Index Futures Long %
-- and derivatives hedging can be read beside cash-market FII/DII flows.

CREATE TABLE IF NOT EXISTS fao_oi_daily (
  date               TEXT NOT NULL,
  participant        TEXT NOT NULL,      -- Client | DII | FII | Pro
  fut_idx_long       REAL NOT NULL DEFAULT 0,
  fut_idx_short      REAL NOT NULL DEFAULT 0,
  fut_stk_long       REAL NOT NULL DEFAULT 0,
  fut_stk_short      REAL NOT NULL DEFAULT 0,
  opt_idx_call_long  REAL NOT NULL DEFAULT 0,
  opt_idx_put_long   REAL NOT NULL DEFAULT 0,
  opt_idx_call_short REAL NOT NULL DEFAULT 0,
  opt_idx_put_short  REAL NOT NULL DEFAULT 0,
  updated_utc        TEXT NOT NULL,
  PRIMARY KEY (date, participant)
);
CREATE INDEX IF NOT EXISTS idx_fao_oi_date ON fao_oi_daily (date);

CREATE TABLE IF NOT EXISTS fao_oi_days (
  date        TEXT PRIMARY KEY,
  status      TEXT NOT NULL,             -- ok | absent
  rows        INTEGER NOT NULL DEFAULT 0,
  fetched_utc TEXT NOT NULL
);
