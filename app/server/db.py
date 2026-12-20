"""短事务存储。生成回答期间不占数据库连接，上传和工具消息不入库。"""
from copy import deepcopy
import json
import os
from pathlib import Path
import time
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool


def database_url():
    return os.getenv("DATABASE_URL", "postgresql+psycopg://localhost/fitmvp")


def stored_cards(cards):
    """数据库保留图片路径，短期 CDN 凭据只随当次响应发送。"""
    saved = deepcopy(cards)
    for group in ("looks", "items"):
        for row in saved[group]:
            if image := row.get("image"):
                for field in ("w480", "w1200"):
                    image[field] = image[field].partition("?auth_key=")[0]
    return json.dumps(saved, ensure_ascii=False)


class Store:
    def __init__(self, url):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
        options = {}
        if url in ("sqlite://", "sqlite:///:memory:"):
            options = dict(poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.engine = create_engine(url, **options)

    def migrate(self):
        script = Path(__file__).parent / "migrations/001_initial.sql"
        with self.engine.begin() as conn:
            for stmt in script.read_text(encoding="utf-8").split(";"):
                if stmt.strip():
                    conn.execute(text(stmt))

    def history(self, cid):
        with self.engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT role, content FROM messages WHERE conversation_id=:cid
                ORDER BY created_ns DESC LIMIT 20
            """), {"cid": cid}).mappings().all()
            return [dict(row) for row in reversed(rows)]

    def card_ids(self, cid):
        """只信任同一对话中已落库的助手卡片，不从历史文字提取编号。"""
        with self.engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT cards FROM messages
                WHERE conversation_id=:cid AND role='assistant' AND cards IS NOT NULL
            """), {"cid": cid}).scalars()
            ids = set()
            for raw in rows:
                cards = json.loads(raw)
                for group in ("looks", "items"):
                    ids.update(row["id"] for row in cards[group])
            return ids

    def save_turn(self, cid, mid, question, answer, cards):
        now = time.time_ns()
        with self.engine.begin() as conn:
            conn.execute(text("INSERT INTO conversations(id) VALUES (:id) ON CONFLICT(id) DO NOTHING"),
                         {"id": cid})
            conn.execute(text("""
                INSERT INTO messages(id, conversation_id, role, content, cards, created_ns)
                VALUES (:id, :cid, :role, :content, :cards, :created)
            """), [
                dict(id=str(uuid4()), cid=cid, role="user", content=question, cards=None, created=now),
                dict(id=mid, cid=cid, role="assistant", content=answer,
                     cards=stored_cards(cards), created=now + 1),
            ])

    def vote(self, mid, vote):
        with self.engine.begin() as conn:
            result = conn.execute(text("""
                INSERT INTO feedback(message_id, vote)
                SELECT id, :vote FROM messages WHERE id=:mid AND role='assistant'
                ON CONFLICT(message_id) DO UPDATE SET vote=excluded.vote, updated_at=CURRENT_TIMESTAMP
            """), {"mid": mid, "vote": vote})
            return result.rowcount == 1


if __name__ == "__main__":
    Store(database_url()).migrate()
