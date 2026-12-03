"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )
            # 航次核对轮次：核对号稳定可恢复，留存每轮的一致材料快照与签实状态。
            db.execute(
                "CREATE TABLE IF NOT EXISTS voyage_checks ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "check_no TEXT UNIQUE NOT NULL, "
                "voyage_number TEXT NOT NULL, "
                "payload TEXT NOT NULL, "
                "created_at TEXT NOT NULL, "
                "updated_at TEXT NOT NULL)"
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit(self, module):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, module, records))
            try:
                yield
                db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), module),
                )
            finally:
                self.active.reset(token)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, current, records = active
            return records if module == current else self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    @contextmanager
    def snapshot(self, modules):
        """在单个只读事务里读取多个模块，保证一次归集的所有分类来自同一时点。

        处于 ``edit`` 写事务内时复用该事务连接及其快照；否则新开连接并显式
        ``BEGIN``，使后续多条 SELECT 看到同一份已提交数据。
        """
        names = list(modules)
        active = self.active.get()
        if active is not None:
            db, current, records = active
            yield {
                name: (records if name == current else self.read(db, name))
                for name in names
            }
            return
        with closing(self.connect()) as db:
            db.execute("BEGIN")
            try:
                yield {name: self.read(db, name) for name in names}
                db.commit()
            except Exception:
                db.rollback()
                raise

    # ── 航次核对轮次持久化 ──────────────────────────────────

    def save_check(self, check: dict) -> None:
        """插入或整份更新一个核对轮次（按核对号幂等）。"""
        payload = json.dumps(check, ensure_ascii=False)
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO voyage_checks (check_no, voyage_number, payload, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(check_no) DO UPDATE SET "
                "voyage_number=excluded.voyage_number, payload=excluded.payload, "
                "updated_at=excluded.updated_at",
                (
                    check["check_no"],
                    check.get("voyage_number", ""),
                    payload,
                    check.get("created_at", ""),
                    check.get("updated_at", ""),
                ),
            )

    def get_check(self, check_no: str) -> dict | None:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT payload FROM voyage_checks WHERE check_no=?", (check_no,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def list_checks(self, voyage_number: str | None = None) -> list[dict]:
        sql = "SELECT payload FROM voyage_checks"
        params: tuple = ()
        if voyage_number is not None:
            sql += " WHERE voyage_number=?"
            params = (voyage_number,)
        sql += " ORDER BY id ASC"
        with closing(self.connect()) as db:
            rows = db.execute(sql, params).fetchall()
        return [json.loads(row[0]) for row in rows]

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
