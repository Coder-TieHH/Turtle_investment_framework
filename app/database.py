"""Small SQLite repository; all persisted product state is local and auditable."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from uuid import UUID, uuid4


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def initialize(self) -> None:
        with self.connection() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS analysis_runs (
                  id TEXT PRIMARY KEY, stock_code TEXT NOT NULL, market TEXT NOT NULL,
                  holding_channel TEXT, prompt TEXT, status TEXT NOT NULL,
                  gate_status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sources (
                  id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
                  kind TEXT NOT NULL, title TEXT, url TEXT, captured_at TEXT, sha256 TEXT NOT NULL,
                  storage_path TEXT NOT NULL, is_primary INTEGER NOT NULL DEFAULT 0,
                  authority_tier TEXT NOT NULL DEFAULT 'primary', calculation_eligible INTEGER NOT NULL DEFAULT 1,
                  caution_note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS evidence (
                  id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
                  source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                  page INTEGER, char_start INTEGER NOT NULL, char_end INTEGER NOT NULL,
                  text TEXT NOT NULL, extraction_quality TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS facts (
                  id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
                  source_id TEXT NOT NULL REFERENCES sources(id), evidence_id TEXT NOT NULL REFERENCES evidence(id),
                  name TEXT NOT NULL, value TEXT NOT NULL, value_type TEXT NOT NULL, quote TEXT NOT NULL,
                  confidence TEXT NOT NULL, verified INTEGER NOT NULL DEFAULT 0,
                  validation_status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS calculations (
                  id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
                  name TEXT NOT NULL, formula TEXT NOT NULL, inputs_json TEXT NOT NULL, result TEXT NOT NULL,
                  unit TEXT NOT NULL, verified INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS claims (
                  id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
                  text TEXT NOT NULL, claim_type TEXT NOT NULL, confidence TEXT NOT NULL,
                  fact_ids_json TEXT NOT NULL, evidence_ids_json TEXT NOT NULL, calculation_ids_json TEXT NOT NULL,
                  verification_status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reviews (
                  id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
                  target_type TEXT NOT NULL, target_id TEXT NOT NULL, decision TEXT NOT NULL,
                  reason TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
                  level TEXT NOT NULL, phase TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (
                  key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS screening_runs (
                  id TEXT PRIMARY KEY, status TEXT NOT NULL, config_json TEXT NOT NULL,
                  result_json TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS turtle_snapshots (
                  id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
                  version INTEGER NOT NULL, schema_version TEXT NOT NULL, data_json TEXT NOT NULL,
                  fact_ids_json TEXT NOT NULL, sha256 TEXT NOT NULL, created_at TEXT NOT NULL,
                  UNIQUE(run_id, version)
                );
                CREATE TABLE IF NOT EXISTS research_outputs (
                  id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
                  kind TEXT NOT NULL, version INTEGER NOT NULL, schema_version TEXT NOT NULL,
                  data_json TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
                  UNIQUE(run_id, kind, version)
                );
                """
            )
            fact_columns = {row["name"] for row in conn.execute("PRAGMA table_info(facts)").fetchall()}
            if "validation_status" not in fact_columns:
                conn.execute("ALTER TABLE facts ADD COLUMN validation_status TEXT NOT NULL DEFAULT 'pending'")
                conn.execute("UPDATE facts SET validation_status=CASE WHEN verified=1 THEN 'verified' ELSE 'rejected' END")
            source_columns = {row["name"] for row in conn.execute("PRAGMA table_info(sources)").fetchall()}
            if "authority_tier" not in source_columns:
                conn.execute("ALTER TABLE sources ADD COLUMN authority_tier TEXT NOT NULL DEFAULT 'primary'")
            if "calculation_eligible" not in source_columns:
                conn.execute("ALTER TABLE sources ADD COLUMN calculation_eligible INTEGER NOT NULL DEFAULT 1")
            if "caution_note" not in source_columns:
                conn.execute("ALTER TABLE sources ADD COLUMN caution_note TEXT NOT NULL DEFAULT ''")

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row else None

    def create_run(self, *, stock_code: str, market: str, holding_channel: str | None, prompt: str | None) -> dict[str, Any]:
        run_id, now = str(uuid4()), utcnow()
        row = {"id": run_id, "stock_code": stock_code, "market": market, "holding_channel": holding_channel,
               "prompt": prompt, "status": "awaiting_evidence", "gate_status": "blocked", "created_at": now, "updated_at": now}
        with self.connection() as conn:
            conn.execute("""INSERT INTO analysis_runs VALUES (:id,:stock_code,:market,:holding_channel,:prompt,:status,:gate_status,:created_at,:updated_at)""", row)
        self.add_event(run_id, "info", "input", "分析任务已创建，等待一手披露文件或已验证事实。")
        return row

    def get_run(self, run_id: UUID | str) -> dict[str, Any] | None:
        with self.connection() as conn:
            return self._row(conn.execute("SELECT * FROM analysis_runs WHERE id=?", (str(run_id),)).fetchone())

    def list_runs(self) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM analysis_runs ORDER BY created_at DESC").fetchall()]

    def update_run(self, run_id: UUID | str, **changes: Any) -> None:
        if not changes:
            return
        changes["updated_at"] = utcnow()
        columns = ", ".join(f"{key}=?" for key in changes)
        with self.connection() as conn:
            conn.execute(f"UPDATE analysis_runs SET {columns} WHERE id=?", (*changes.values(), str(run_id)))

    def add_event(self, run_id: UUID | str, level: str, phase: str, message: str) -> None:
        with self.connection() as conn:
            conn.execute("INSERT INTO events(run_id,level,phase,message,created_at) VALUES(?,?,?,?,?)", (str(run_id), level, phase, message, utcnow()))

    def events_after(self, run_id: UUID | str, after: int) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM events WHERE run_id=? AND id>? ORDER BY id", (str(run_id), after)).fetchall()]

    def add_source(self, run_id: UUID | str, *, kind: str, title: str | None, url: str | None, captured_at: str | None, sha256: str,
                   storage_path: str, is_primary: bool, authority_tier: str = "primary", calculation_eligible: bool = True,
                   caution_note: str = "") -> dict[str, Any]:
        row = {"id": str(uuid4()), "run_id": str(run_id), "kind": kind, "title": title, "url": url, "captured_at": captured_at,
               "sha256": sha256, "storage_path": storage_path, "is_primary": int(is_primary), "authority_tier": authority_tier,
               "calculation_eligible": int(calculation_eligible), "caution_note": caution_note, "created_at": utcnow()}
        with self.connection() as conn:
            conn.execute("""INSERT INTO sources(id,run_id,kind,title,url,captured_at,sha256,storage_path,is_primary,authority_tier,calculation_eligible,caution_note,created_at)
                            VALUES (:id,:run_id,:kind,:title,:url,:captured_at,:sha256,:storage_path,:is_primary,:authority_tier,:calculation_eligible,:caution_note,:created_at)""", row)
        return row

    def update_source_policy(self, source_id: UUID | str, *, url: str | None, is_primary: bool,
                             authority_tier: str, calculation_eligible: bool, caution_note: str) -> None:
        with self.connection() as conn:
            conn.execute("""UPDATE sources SET url=?, is_primary=?, authority_tier=?, calculation_eligible=?, caution_note=?
                            WHERE id=?""", (url, int(is_primary), authority_tier, int(calculation_eligible), caution_note, str(source_id)))

    def list_sources(self, run_id: UUID | str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM sources WHERE run_id=? ORDER BY created_at", (str(run_id),)).fetchall()]

    def add_evidence(self, run_id: UUID | str, source_id: UUID | str, *, page: int | None, char_start: int, char_end: int, text: str, extraction_quality: str) -> dict[str, Any]:
        row = {"id": str(uuid4()), "run_id": str(run_id), "source_id": str(source_id), "page": page, "char_start": char_start,
               "char_end": char_end, "text": text, "extraction_quality": extraction_quality, "created_at": utcnow()}
        with self.connection() as conn:
            conn.execute("""INSERT INTO evidence VALUES (:id,:run_id,:source_id,:page,:char_start,:char_end,:text,:extraction_quality,:created_at)""", row)
        return row

    def list_evidence(self, run_id: UUID | str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM evidence WHERE run_id=? ORDER BY page, char_start", (str(run_id),)).fetchall()]

    def get_evidence(self, evidence_id: UUID | str) -> dict[str, Any] | None:
        with self.connection() as conn:
            return self._row(conn.execute("SELECT * FROM evidence WHERE id=?", (str(evidence_id),)).fetchone())

    def add_fact(self, run_id: UUID | str, data: dict[str, Any], verified: bool) -> dict[str, Any]:
        row = {"id": str(uuid4()), "run_id": str(run_id), "source_id": str(data["source_id"]), "evidence_id": str(data["evidence_id"]),
               "name": data["name"], "value": data["value"], "value_type": data["value_type"], "quote": data["quote"],
               "confidence": data["confidence"], "verified": int(verified),
               "validation_status": "verified" if verified else "rejected", "created_at": utcnow()}
        with self.connection() as conn:
            conn.execute("""INSERT INTO facts
                         (id,run_id,source_id,evidence_id,name,value,value_type,quote,confidence,verified,validation_status,created_at)
                         VALUES (:id,:run_id,:source_id,:evidence_id,:name,:value,:value_type,:quote,:confidence,:verified,:validation_status,:created_at)""", row)
        return row

    def list_facts(self, run_id: UUID | str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM facts WHERE run_id=? ORDER BY created_at", (str(run_id),)).fetchall()]

    def add_calculation(self, run_id: UUID | str, data: dict[str, Any]) -> dict[str, Any]:
        row = {"id": str(uuid4()), "run_id": str(run_id), "name": data["name"], "formula": data["formula"],
               "inputs_json": json.dumps(data["inputs"], ensure_ascii=False), "result": data["result"], "unit": data["unit"], "verified": 1, "created_at": utcnow()}
        with self.connection() as conn:
            conn.execute("""INSERT INTO calculations VALUES (:id,:run_id,:name,:formula,:inputs_json,:result,:unit,:verified,:created_at)""", row)
        return row

    def list_calculations(self, run_id: UUID | str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM calculations WHERE run_id=? ORDER BY created_at", (str(run_id),)).fetchall()]

    def add_turtle_snapshot(self, run_id: UUID | str, data: dict[str, Any], fact_ids: list[str], sha256: str) -> dict[str, Any]:
        with self.connection() as conn:
            current = conn.execute("SELECT COALESCE(MAX(version), 0) AS version FROM turtle_snapshots WHERE run_id=?", (str(run_id),)).fetchone()
            row = {"id": str(uuid4()), "run_id": str(run_id), "version": int(current["version"]) + 1,
                   "schema_version": data["schema_version"], "data_json": json.dumps(data, ensure_ascii=False, sort_keys=True),
                   "fact_ids_json": json.dumps(fact_ids), "sha256": sha256, "created_at": utcnow()}
            conn.execute("""INSERT INTO turtle_snapshots
                         (id,run_id,version,schema_version,data_json,fact_ids_json,sha256,created_at)
                         VALUES (:id,:run_id,:version,:schema_version,:data_json,:fact_ids_json,:sha256,:created_at)""", row)
        return row

    def latest_turtle_snapshot(self, run_id: UUID | str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM turtle_snapshots WHERE run_id=? ORDER BY version DESC LIMIT 1", (str(run_id),)).fetchone()
        return dict(row) if row else None

    def add_research_output(self, run_id: UUID | str, *, kind: str, schema_version: str, data: dict[str, Any], status: str) -> dict[str, Any]:
        with self.connection() as conn:
            current = conn.execute("SELECT COALESCE(MAX(version), 0) AS version FROM research_outputs WHERE run_id=? AND kind=?", (str(run_id), kind)).fetchone()
            row = {"id": str(uuid4()), "run_id": str(run_id), "kind": kind, "version": int(current["version"]) + 1,
                   "schema_version": schema_version, "data_json": json.dumps(data, ensure_ascii=False, sort_keys=True),
                   "status": status, "created_at": utcnow()}
            conn.execute("""INSERT INTO research_outputs
                         (id,run_id,kind,version,schema_version,data_json,status,created_at)
                         VALUES (:id,:run_id,:kind,:version,:schema_version,:data_json,:status,:created_at)""", row)
        return row

    def latest_research_output(self, run_id: UUID | str, kind: str = "qualitative") -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM research_outputs WHERE run_id=? AND kind=? ORDER BY version DESC LIMIT 1", (str(run_id), kind)).fetchone()
        return dict(row) if row else None

    def latest_usable_research_output(self, run_id: UUID | str, kind: str = "qualitative") -> dict[str, Any] | None:
        """Return the most recent non-fallback research artifact for retry safety."""
        with self.connection() as conn:
            row = conn.execute("""SELECT * FROM research_outputs
                                  WHERE run_id=? AND kind=? AND status != 'missing'
                                  ORDER BY version DESC LIMIT 1""", (str(run_id), kind)).fetchone()
        return dict(row) if row else None

    def latest_substantive_research_output(self, run_id: UUID | str, kind: str, *, minimum_json_length: int = 1500) -> dict[str, Any] | None:
        """Find a previous non-empty narrative artifact for safe retry recovery."""
        with self.connection() as conn:
            row = conn.execute("""SELECT * FROM research_outputs
                                  WHERE run_id=? AND kind=? AND length(data_json) >= ?
                                  ORDER BY version DESC LIMIT 1""",
                               (str(run_id), kind, minimum_json_length)).fetchone()
        return dict(row) if row else None

    def add_claim(self, run_id: UUID | str, data: dict[str, Any], verification_status: str) -> dict[str, Any]:
        row = {"id": str(uuid4()), "run_id": str(run_id), "text": data["text"], "claim_type": data["claim_type"], "confidence": data["confidence"],
               "fact_ids_json": json.dumps([str(x) for x in data["fact_ids"]]), "evidence_ids_json": json.dumps([str(x) for x in data["evidence_ids"]]),
               "calculation_ids_json": json.dumps([str(x) for x in data["calculation_ids"]]), "verification_status": verification_status, "created_at": utcnow()}
        with self.connection() as conn:
            conn.execute("""INSERT INTO claims VALUES (:id,:run_id,:text,:claim_type,:confidence,:fact_ids_json,:evidence_ids_json,:calculation_ids_json,:verification_status,:created_at)""", row)
        return row

    def list_claims(self, run_id: UUID | str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM claims WHERE run_id=? ORDER BY created_at", (str(run_id),)).fetchall()]

    def set_claim_status(self, claim_id: UUID | str, status: str) -> None:
        with self.connection() as conn:
            conn.execute("UPDATE claims SET verification_status=? WHERE id=?", (status, str(claim_id)))

    def add_review(self, run_id: UUID | str, target_type: str, target_id: UUID | str, decision: str, reason: str) -> dict[str, Any]:
        row = {"id": str(uuid4()), "run_id": str(run_id), "target_type": target_type, "target_id": str(target_id), "decision": decision, "reason": reason, "created_at": utcnow()}
        with self.connection() as conn:
            conn.execute("INSERT INTO reviews VALUES (:id,:run_id,:target_type,:target_id,:decision,:reason,:created_at)", row)
        return row

    def list_reviews(self, run_id: UUID | str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM reviews WHERE run_id=? ORDER BY created_at", (str(run_id),)).fetchall()]

    def set_setting(self, key: str, value: dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute("INSERT INTO settings(key,value_json,updated_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=excluded.updated_at", (key, json.dumps(value), utcnow()))

    def get_setting(self, key: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute("SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row["value_json"]) if row else None

    def create_screening(self, config: dict[str, Any]) -> dict[str, Any]:
        row = {"id": str(uuid4()), "status": "queued", "config_json": json.dumps(config, ensure_ascii=False),
               "result_json": None, "error": None, "created_at": utcnow(), "updated_at": utcnow()}
        with self.connection() as conn:
            conn.execute("""INSERT INTO screening_runs VALUES (:id,:status,:config_json,:result_json,:error,:created_at,:updated_at)""", row)
        return row

    def get_screening(self, screening_id: UUID | str) -> dict[str, Any] | None:
        with self.connection() as conn:
            return self._row(conn.execute("SELECT * FROM screening_runs WHERE id=?", (str(screening_id),)).fetchone())

    def list_screenings(self) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM screening_runs ORDER BY created_at DESC").fetchall()]

    def update_screening(self, screening_id: UUID | str, *, status: str, result: Any = None, error: str | None = None) -> None:
        with self.connection() as conn:
            conn.execute("UPDATE screening_runs SET status=?,result_json=?,error=?,updated_at=? WHERE id=?",
                         (status, json.dumps(result, ensure_ascii=False) if result is not None else None, error, utcnow(), str(screening_id)))
