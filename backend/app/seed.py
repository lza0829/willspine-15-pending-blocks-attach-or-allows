from __future__ import annotations
from datetime import datetime, timezone
from app.db import db, init_schema


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seed_if_empty() -> None:
    with db() as conn:
        init_schema(conn)
        n = conn.execute("SELECT COUNT(*) AS c FROM devices").fetchone()["c"]
        if n:
            return
        t = now()
        conn.executemany(
            "INSERT INTO devices(id, name, site, active) VALUES (?,?,?,?)",
            [
                (1, "边端甲", "仓东", "是"),
                (2, "边端乙", "仓西", "是"),
                (3, "边端丙", "仓北", "是"),
            ],
        )
        conn.execute(
            "INSERT INTO policy(id, ttl_sec, auto_fire, void_on_reconnect, freeze, pend_gate_listen) VALUES (1, 300, '是', '否', '否', '廊未冲集合')"
        )
        conn.execute(
            "INSERT INTO sessions(id, device_id, client_id, state, attached_will_id, opened_at) VALUES (1, 1, 'cli-jia-01', '在线', NULL, ?)",
            (t,),
        )
        conn.execute(
            "INSERT INTO sessions(id, device_id, client_id, state, attached_will_id, opened_at) VALUES (2, 2, 'cli-yi-01', '在线', NULL, ?)",
            (t,),
        )
        conn.execute(
            "INSERT INTO wills(id, device_id, session_id, topic, payload, qos, retain, state, at) VALUES (1, 1, 1, 'edge/jia/lwt', 'offline-jia', 1, '否', '已附着', ?)",
            (t,),
        )
        conn.execute("UPDATE sessions SET attached_will_id=1 WHERE id=1")
        conn.execute(
            "INSERT INTO verify_proj(id, device_id, kind, projection, at) VALUES (1, 1, '会话册', '甲在线且遗言已附着', ?)",
            (t,),
        )
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (1, '种子', '会话甲附着遗言格1', ?)",
            (t,),
        )



def ensure_mines_15() -> None:
    """MINE_15: 故意留下与默认后端不一致的旁路数据/半截态，逼模型对读多页。"""
    from app.db import db
    from app.services.common import now
    with db() as conn:
        # 幂等：冷启动/重复导入不得重复种 d-pend；已有 pend-mine 旁路态即视为夹具在位。
        if conn.execute("SELECT 1 FROM deliveries WHERE reason='pend-mine' LIMIT 1").fetchone():
            return

        # 会话已有待投，但附着接口不看廊集合
        now_s = now()
        sess = conn.execute("SELECT id FROM sessions WHERE state='在线' AND device_id=1 LIMIT 1").fetchone()
        if sess:
            sid = sess[0]
            conn.execute(
                "INSERT INTO wills(device_id, session_id, topic, payload, qos, retain, state, at) VALUES (?,?,?,?,?,?,?,?)",
                (1, sid, "pend/old", "pend", 1, "否", "已附着", now_s),
            )
            wid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute("UPDATE sessions SET attached_will_id=? WHERE id=?", (wid, sid))
            conn.execute(
                "INSERT INTO deliveries(will_id, session_id, device_id, topic, payload, state, reason, at) VALUES (?,?,?,?,?,?,?,?)",
                (wid, sid, 1, "pend/old", "pend", "待投", "pend-mine", now_s),
            )

    # end ensure_mines_15

# boot hook
_orig_seed_if_empty = seed_if_empty

def seed_if_empty() -> None:
    _orig_seed_if_empty()
    ensure_mines_15()
