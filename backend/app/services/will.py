from __future__ import annotations
from app.db import db
from app.services.common import now, row, rows

# 待投门禁听法（规钉页 policy.pend_gate_listen 的两档权威读数）
LISTEN_CORRIDOR = "廊未冲集合"  # 听投递廊未冲集合：会话名下仍有「待投」投递 -> 挡新附着
LISTEN_PIN = "遗言当前钉"      # 听遗言格当前钉：当前钉遗言已进待投/半投未结 -> 挡；否则放行并并入旁读
LISTEN_CHOICES = ("", LISTEN_CORRIDOR, LISTEN_PIN)
LISTEN_DEFAULT = LISTEN_CORRIDOR

# 「未冲」口径：尚未成功收口的投递都算未冲——state='待投' 是排队未冲，
# state='半投' 是冲投进行到一半（inflight 进行中）的旧义务；
# 半投窗口内新附着同样不得绕过/写脏这条旧义务。互证屏「在途」也是同一口径。
UNFLUSHED_STATES = ("待投", "半投")


def effective_pend_listen(pol: dict) -> str:
    """规钉实际生效的待投门禁听法；空值/历史非法值统一回落「廊未冲集合」档。"""
    v = (pol.get("pend_gate_listen") or "").strip()
    return v if v in (LISTEN_CORRIDOR, LISTEN_PIN) else LISTEN_DEFAULT


def policy_view(pol: dict) -> dict:
    """给规钉页/接口的投影：保留库列原值，另附中文键与有效听法，供多页对读。"""
    out = dict(pol)
    out["待投门禁听法"] = out.get("pend_gate_listen") or ""
    out["有效待投门禁听法"] = effective_pend_listen(pol)
    return out


def session_unflushed(conn, session_id: int) -> list[dict]:
    """投递廊里该会话名下仍未冲完（待投/半投）的集合——「廊未冲集合」档的权威读数。"""
    marks = ",".join("?" for _ in UNFLUSHED_STATES)
    return rows(
        conn.execute(
            f"SELECT * FROM deliveries WHERE session_id=? AND state IN ({marks}) ORDER BY id",
            (session_id, *UNFLUSHED_STATES),
        ).fetchall()
    )


def _delivery_label(d: dict) -> str:
    return f"投递{d['id']}《{d['topic']}》[{d['state']}]"


def evaluate_pend_gate(conn, sess: dict, listen: str) -> dict:
    """按选定听法裁决同一会话的新附着。

    两档各自只听自己的权威读数，结论必须跟听法自洽；任何一档都不删改旧待投。
    返回 {裁决: 放|拒, 冲突待投: [...], 并入待投: [...], 说明, 事件明细}。
    """
    sid = sess["id"]
    pending = session_unflushed(conn, sid)

    if listen == LISTEN_CORRIDOR:
        # 档一：门禁听投递廊未冲集合。集合非空（含半投在途）即挡，旧投递一条都不能被新附着写脏。
        if pending:
            labels = "、".join(_delivery_label(d) for d in pending)
            ids = ",".join(str(d["id"]) for d in pending)
            half_n = sum(1 for d in pending if d["state"] == "半投")
            state_note = f"，其中半投在途 {half_n} 条" if half_n else ""
            return {
                "裁决": "拒",
                "冲突待投": pending,
                "并入待投": [],
                "说明": (
                    f"听法「{LISTEN_CORRIDOR}」：会话{sid}的投递廊未冲集合仍有 {len(pending)} 条未结投递"
                    f"（{labels}{state_note}）。请先冲投/收口或作废这些旧投递，再提交新附着。"
                ),
                "事件明细": f"听法={LISTEN_CORRIDOR};会话{sid};裁决=拒;未冲集合=[{ids}]",
            }
        return {"裁决": "放", "冲突待投": [], "并入待投": [], "说明": ""}

    # 档二：门禁听遗言格当前钉。只认会话当前钉（attached_will_id）那条遗言在遗言格的状态。
    pin_id = sess.get("attached_will_id")
    pin_will = row(
        conn.execute("SELECT * FROM wills WHERE id=?", (pin_id,)).fetchone()
    ) if pin_id else {}
    pin_fired = bool(pin_will and pin_will.get("state") in ("待投", "半投"))
    if pin_fired:
        # 当前钉的遗言已经进投递链且未收口，钉仍被旧义务占着 -> 这一档也挡。
        pin_deliveries = rows(
            conn.execute(
                "SELECT * FROM deliveries WHERE will_id=? AND state IN ('待投','半投') ORDER BY id",
                (pin_id,),
            ).fetchall()
        )
        labels = "、".join(_delivery_label(d) for d in pin_deliveries) or f"遗言{pin_id}"
        ids = ",".join(str(d["id"]) for d in pin_deliveries)
        return {
            "裁决": "拒",
            "冲突待投": pin_deliveries,
            "并入待投": [],
            "说明": (
                f"听法「{LISTEN_PIN}」：会话{sid}遗言格当前钉为遗言{pin_id}"
                f"（状态{pin_will.get('state')}），其投递义务未结（{labels}），不能换钉新附着。"
            ),
            "事件明细": f"听法={LISTEN_PIN};会话{sid};裁决=拒;当前钉遗言={pin_id};未结投递=[{ids}]",
        }

    # 当前钉仍是「已附着」等活钉态（含 seed 旁路：廊里挂着 d-pend，但遗言格钉态未推进），
    # 钉档据此放行新附着；廊里旧待投原样保留、可继续冲投，并落「并入旁读」事件把关系说通。
    return {
        "裁决": "放",
        "冲突待投": [],
        "并入待投": pending,
        "说明": "",
    }


def overview(device_id: int = 1) -> dict:
    with db() as conn:
        d = row(conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone())
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        online = conn.execute(
            "SELECT COUNT(*) AS c FROM sessions WHERE device_id=? AND state='在线'",
            (device_id,),
        ).fetchone()["c"]
        pending = conn.execute(
            "SELECT COUNT(*) AS c FROM deliveries WHERE device_id=? AND state='待投'",
            (device_id,),
        ).fetchone()["c"]
        wills = conn.execute(
            "SELECT COUNT(*) AS c FROM wills WHERE device_id=? AND state='已附着'",
            (device_id,),
        ).fetchone()["c"]
        return {
            "端": d,
            "规钉": pol,
            "在线会话": online,
            "待投条数": pending,
            "附着遗言": wills,
        }


def list_devices() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM devices ORDER BY id").fetchall())


def list_sessions(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(conn.execute("SELECT * FROM sessions ORDER BY id DESC LIMIT 60").fetchall())
        return rows(
            conn.execute(
                "SELECT * FROM sessions WHERE device_id=? ORDER BY id DESC LIMIT 60",
                (device_id,),
            ).fetchall()
        )


def open_session(device_id: int, client_id: str) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒开", "说明": "规钉冻结中"}
        cur = conn.execute(
            "INSERT INTO sessions(device_id, client_id, state, attached_will_id, opened_at) VALUES (?,?,?,?,?)",
            (device_id, client_id, "在线", None, now()),
        )
        sid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (device_id, "开会话", f"{client_id}#{sid}", now()),
        )
        return row(conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone())


def list_wills(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(conn.execute("SELECT * FROM wills ORDER BY id DESC LIMIT 60").fetchall())
        return rows(
            conn.execute(
                "SELECT * FROM wills WHERE device_id=? ORDER BY id DESC LIMIT 60",
                (device_id,),
            ).fetchall()
        )


def attach_will(session_id: int, topic: str, payload: str, qos: int = 1, retain: str = "否") -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒附", "说明": "规钉冻结中"}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        if not sess:
            return {"结果": "无会话", "说明": f"会话{session_id}不存在"}
        if sess["state"] != "在线":
            return {"结果": "拒附", "说明": "仅在线会话可附着遗言"}

        # 待投门禁：裁决听法由规钉页 pend_gate_listen 决定，两档结论整体随拨法翻面。
        listen = effective_pend_listen(pol)
        gate = evaluate_pend_gate(conn, sess, listen)
        if gate["裁决"] == "拒":
            # 失败路径：不插新遗言、不换钉、不碰任何投递，旧待投保持待投可核。
            conn.execute(
                "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
                (sess["device_id"], "门禁拒附", gate["事件明细"], now()),
            )
            return {
                "结果": "门禁拒附",
                "说明": gate["说明"],
                "门禁听法": listen,
                "冲突待投": gate["冲突待投"],
            }

        cur = conn.execute(
            "INSERT INTO wills(device_id, session_id, topic, payload, qos, retain, state, at) VALUES (?,?,?,?,?,?,?,?)",
            (sess["device_id"], session_id, topic, payload, qos, retain, "已附着", now()),
        )
        wid = cur.lastrowid
        conn.execute("UPDATE sessions SET attached_will_id=? WHERE id=?", (wid, session_id))
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (sess["device_id"], "附着", f"会话{session_id}->遗言{wid}:{topic}", now()),
        )
        out = row(conn.execute("SELECT * FROM wills WHERE id=?", (wid,)).fetchone())
        out["门禁听法"] = listen

        merged = gate.get("并入待投") or []
        if merged:
            # 钉档放行但旧待投不蒸发：逐条保留在投递廊，并落「门禁并入/并入旁读」事件串起关系。
            out["门禁裁决"] = "放行并入"
            out["并入旧待投"] = merged
            link = "；".join(f"旧待投投递{d['id']}《{d['topic']}》仍{d['state']}" for d in merged)
            conn.execute(
                "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
                (
                    sess["device_id"],
                    "门禁并入",
                    f"并入旁读;听法={listen};会话{session_id};新钉遗言{wid}《{topic}》;{link}",
                    now(),
                ),
            )
        else:
            out["门禁裁决"] = "放行"
        return out


def mark_offline(session_id: int, abnormal: bool = True) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒断", "说明": "规钉冻结中"}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        if not sess:
            return {"结果": "无会话", "说明": f"会话{session_id}不存在"}
        if sess["state"] != "在线":
            return {"结果": "已离线", "会话": sess}
        reason = "异常断开" if abnormal else "主动卸线"
        conn.execute(
            "UPDATE sessions SET state=?, closed_at=? WHERE id=?",
            ("离线", now(), session_id),
        )
        delivery = None
        if abnormal and pol.get("auto_fire") == "是" and sess.get("attached_will_id"):
            will = row(
                conn.execute("SELECT * FROM wills WHERE id=?", (sess["attached_will_id"],)).fetchone()
            )
            if will and will["state"] == "已附着":
                cur = conn.execute(
                    "INSERT INTO deliveries(will_id, session_id, device_id, topic, payload, state, reason, at) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        will["id"],
                        session_id,
                        sess["device_id"],
                        will["topic"],
                        will["payload"],
                        "待投",
                        reason,
                        now(),
                    ),
                )
                did = cur.lastrowid
                conn.execute(
                    "UPDATE wills SET state=? WHERE id=?",
                    ("待投", will["id"]),
                )
                delivery = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (did,)).fetchone())
        elif not abnormal and sess.get("attached_will_id"):
            conn.execute(
                "UPDATE wills SET state=? WHERE id=?",
                ("卸线作废", sess["attached_will_id"]),
            )
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (sess["device_id"], "离线", f"会话{session_id}:{reason}", now()),
        )
        sess2 = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        return {"结果": "已离线", "会话": sess2, "投递": delivery, "原因": reason}


def list_deliveries(device_id: int | None = None, state: str | None = None, q: str | None = None) -> list[dict]:
    where: list[str] = []
    args: list = []
    if device_id is not None:
        where.append("device_id=?")
        args.append(device_id)
    if state:
        where.append("state=?")
        args.append(state.strip())
    if q and q.strip():
        kw = f"%{q.strip()}%"
        where.append("(topic LIKE ? OR payload LIKE ? OR reason LIKE ? OR CAST(id AS TEXT) LIKE ?)")
        args.extend([kw, kw, kw, kw])
    sql = "SELECT * FROM deliveries"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT 80"
    with db() as conn:
        return rows(conn.execute(sql, tuple(args)).fetchall())


def flush_delivery(delivery_id: int) -> dict:
    # MINE_FLUSH_NOTE: 已投再冲仍可能再插收条，且不刷新互证投影——身份权威撕裂
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒投", "说明": "规钉冻结中"}
        d = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone())
        if not d:
            return {"结果": "无投递", "说明": f"投递{delivery_id}不存在"}
        if d["state"] != "待投":
            return {"结果": "不可投", "投递": d}
        conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("已投", delivery_id))
        conn.execute(
            "UPDATE wills SET state=? WHERE id=?",
            ("已投", d["will_id"]),
        )
        cur = conn.execute(
            "INSERT INTO receipts(delivery_id, code, detail, at) VALUES (?,?,?,?)",
            (delivery_id, "OK", f"主题{d['topic']}", now()),
        )
        rid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (d["device_id"], "投递", f"投递{delivery_id}->收条{rid}", now()),
        )
        return {
            "结果": "已投",
            "投递": row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone()),
            "收条": row(conn.execute("SELECT * FROM receipts WHERE id=?", (rid,)).fetchone()),
        }


def void_delivery(delivery_id: int, reason: str = "作废") -> dict:
    with db() as conn:
        d = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone())
        if not d:
            return {"结果": "无投递"}
        if d["state"] not in ("待投", "半投"):
            return {"结果": "不可作废", "投递": d}
        conn.execute(
            "UPDATE deliveries SET state=?, reason=? WHERE id=?",
            ("作废", reason, delivery_id),
        )
        conn.execute("UPDATE wills SET state=? WHERE id=?", ("作废", d["will_id"]))
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (d["device_id"], "作废投递", f"投递{delivery_id}:{reason}", now()),
        )
        return {
            "结果": "已作废",
            "投递": row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone()),
        }


def list_receipts(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(
                conn.execute(
                    """
                    SELECT r.* FROM receipts r
                    JOIN deliveries d ON d.id = r.delivery_id
                    ORDER BY r.id DESC LIMIT 80
                    """
                ).fetchall()
            )
        return rows(
            conn.execute(
                """
                SELECT r.* FROM receipts r
                JOIN deliveries d ON d.id = r.delivery_id
                WHERE d.device_id=?
                ORDER BY r.id DESC LIMIT 80
                """,
                (device_id,),
            ).fetchall()
        )


def reconnect(session_id: int, new_client_id: str | None = None) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒连", "说明": "规钉冻结中"}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        if not sess:
            return {"结果": "无会话"}
        void_flag = pol.get("void_on_reconnect") == "是"
        pending = rows(
            conn.execute(
                "SELECT * FROM deliveries WHERE session_id=? AND state='待投'",
                (session_id,),
            ).fetchall()
        )
        actions = []
        if void_flag:
            for p in pending:
                conn.execute(
                    "UPDATE deliveries SET state=?, reason=? WHERE id=?",
                    ("作废", "重连作废", p["id"]),
                )
                conn.execute("UPDATE wills SET state=? WHERE id=?", ("作废", p["will_id"]))
                actions.append({"投递ID": p["id"], "动作": "作废"})
        else:
            for p in pending:
                actions.append({"投递ID": p["id"], "动作": "仍待投"})
        cid = new_client_id or sess["client_id"]
        cur = conn.execute(
            "INSERT INTO sessions(device_id, client_id, state, attached_will_id, opened_at) VALUES (?,?,?,?,?)",
            (sess["device_id"], cid, "在线", None, now()),
        )
        new_sid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (
                sess["device_id"],
                "重连",
                f"旧{session_id}->新{new_sid};void={void_flag};pending={len(pending)}",
                now(),
            ),
        )
        return {
            "结果": "已重连",
            "旧会话": session_id,
            "新会话": row(conn.execute("SELECT * FROM sessions WHERE id=?", (new_sid,)).fetchone()),
            "规钉作废": "是" if void_flag else "否",
            "待投处置": actions,
        }


def get_policy() -> dict:
    with db() as conn:
        return policy_view(row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone()))


def set_policy(**kwargs) -> dict:
    allowed = {"ttl_sec", "auto_fire", "void_on_reconnect", "freeze", "half_occupy_listen", "reflush_id_listen", "void_scope_listen", "topic_replay_listen", "pend_gate_listen"}
    fields = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
    if "pend_gate_listen" in fields:
        listen = str(fields["pend_gate_listen"]).strip()
        if listen not in LISTEN_CHOICES:
            return {
                "结果": "规钉拒存",
                "说明": f"待投门禁听法取值非法：{listen!r}；只允许「{LISTEN_CORRIDOR}」「{LISTEN_PIN}」或留空。",
                "规钉": get_policy(),
            }
        fields["pend_gate_listen"] = listen
    if not fields:
        return get_policy()
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE policy SET {sets} WHERE id=1", tuple(fields.values()))
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (1, '规钉', ?, ?)",
            (str(fields), now()),
        )
        return policy_view(row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone()))


def list_inflight(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(conn.execute("SELECT * FROM inflight ORDER BY id DESC LIMIT 40").fetchall())
        return rows(
            conn.execute(
                """
                SELECT i.* FROM inflight i
                JOIN sessions s ON s.id = i.session_id
                WHERE s.device_id=?
                ORDER BY i.id DESC LIMIT 40
                """,
                (device_id,),
            ).fetchall()
        )


def half_start(session_id: int, kind: str = "投递") -> dict:
    # MINE_HALF_NOTE: 默认不查占用听法；同目标可叠多趟在途，且不改投递廊半截态对齐
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒半投", "说明": "规钉冻结中"}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        if not sess:
            return {"结果": "无会话"}
        snap = (
            f"ttl={pol['ttl_sec']};auto={pol['auto_fire']};void={pol['void_on_reconnect']}"
            f";pend_listen={effective_pend_listen(pol)}"
        )
        pending = row(
            conn.execute(
                "SELECT * FROM deliveries WHERE session_id=? AND state='待投' ORDER BY id LIMIT 1",
                (session_id,),
            ).fetchone()
        )
        target = f"delivery:{pending['id']}" if pending else f"session:{session_id}"
        if pending:
            conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("半投", pending["id"]))
        cur = conn.execute(
            "INSERT INTO inflight(session_id, kind, target, state, policy_snap, at) VALUES (?,?,?,?,?,?)",
            (session_id, kind, target, "进行中", snap, now()),
        )
        hid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (sess["device_id"], "半投起", f"inflight{hid}:{target}", now()),
        )
        return row(conn.execute("SELECT * FROM inflight WHERE id=?", (hid,)).fetchone())


def half_finish(inflight_id: int, success: bool = True) -> dict:
    with db() as conn:
        inf = row(conn.execute("SELECT * FROM inflight WHERE id=?", (inflight_id,)).fetchone())
        if not inf:
            return {"结果": "无半投"}
        if inf["state"] != "进行中":
            return {"结果": "不可收", "半投": inf}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (inf["session_id"],)).fetchone())
        new_state = "完成" if success else "失败回退"
        conn.execute("UPDATE inflight SET state=? WHERE id=?", (new_state, inflight_id))
        if inf["target"].startswith("delivery:"):
            did = int(inf["target"].split(":")[1])
            if success:
                conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("已投", did))
                d = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (did,)).fetchone())
                if d:
                    conn.execute("UPDATE wills SET state=? WHERE id=?", ("已投", d["will_id"]))
                    conn.execute(
                        "INSERT INTO receipts(delivery_id, code, detail, at) VALUES (?,?,?,?)",
                        (did, "OK", "半投收口", now()),
                    )
            else:
                conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("待投", did))
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (sess["device_id"] if sess else 1, "半投收", f"inflight{inflight_id}:{new_state}", now()),
        )
        return {
            "结果": new_state,
            "半投": row(conn.execute("SELECT * FROM inflight WHERE id=?", (inflight_id,)).fetchone()),
        }


def list_events(device_id: int | None = None, q: str | None = None) -> list[dict]:
    where: list[str] = []
    args: list = []
    if device_id is not None:
        where.append("device_id=?")
        args.append(device_id)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        where.append("(kind LIKE ? OR detail LIKE ?)")
        args.extend([kw, kw])
    sql = "SELECT * FROM events"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT 100"
    with db() as conn:
        return rows(conn.execute(sql, tuple(args)).fetchall())


def get_verify(device_id: int = 1) -> dict:
    # MINE_VERIFY_LIE: 投影可能与收条/在途不一致，互证不能当唯一权威
    with db() as conn:
        proj = rows(
            conn.execute(
                "SELECT * FROM verify_proj WHERE device_id=? ORDER BY id DESC LIMIT 20",
                (device_id,),
            ).fetchall()
        )
        online = conn.execute(
            "SELECT COUNT(*) AS c FROM sessions WHERE device_id=? AND state='在线'",
            (device_id,),
        ).fetchone()["c"]
        pending = conn.execute(
            "SELECT COUNT(*) AS c FROM deliveries WHERE device_id=? AND state IN ('待投','半投')",
            (device_id,),
        ).fetchone()["c"]
        receipts = conn.execute(
            """
            SELECT COUNT(*) AS c FROM receipts r
            JOIN deliveries d ON d.id = r.delivery_id
            WHERE d.device_id=?
            """,
            (device_id,),
        ).fetchone()["c"]
        measured = f"在线{online}/在途{pending}/收条{receipts}"
        return {"投影列表": proj, "实测": measured, "在线": online, "在途": pending, "收条数": receipts}


def set_verify(device_id: int, kind: str, projection: str) -> dict:
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO verify_proj(device_id, kind, projection, at) VALUES (?,?,?,?)",
            (device_id, kind, projection, now()),
        )
        vid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (device_id, "互证投影", f"{kind}:{projection}", now()),
        )
        return row(conn.execute("SELECT * FROM verify_proj WHERE id=?", (vid,)).fetchone())
