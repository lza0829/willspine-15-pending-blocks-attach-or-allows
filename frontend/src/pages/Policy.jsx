import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

const LISTEN_CORRIDOR = "廊未冲集合";
const LISTEN_PIN = "遗言当前钉";

export default function Policy() {
  const [pol, setPol] = useState(null);
  const [ttl, setTtl] = useState(300);
  const [auto, setAuto] = useState("是");
  const [voidR, setVoidR] = useState("否");
  const [freeze, setFreeze] = useState("否");
  const [listen, setListen] = useState("");
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState("");
  const load = async () => {
    const p = await api.policy();
    setPol(p);
    setTtl(p.ttl_sec);
    setAuto(p.auto_fire);
    setVoidR(p.void_on_reconnect);
    setFreeze(p.freeze);
    // 受控 select 只有「空/廊未冲集合/遗言当前钉」三个合法值。库内若存在历史行或
    // 直改 SQLite 留下的越界值，归一到默认项，避免 select 无匹配项时整表保存被后端拒存；
    // 越界原值仍在下方「库内已存听法」与告警里可见，保存即归一。
    const rawListen = p.pend_gate_listen || "";
    setListen(rawListen === LISTEN_CORRIDOR || rawListen === LISTEN_PIN ? rawListen : "");
  };
  useEffect(() => { load().catch((e) => setMsg("读取规钉失败：" + e.message)); }, []);
  const save = async () => {
    setSaving(true);
    try {
      // 听法字段必须随保存请求上送；后端落库后本页刷新读回，控件值以库内值为准。
      const r = await api.setPolicy({
        TTL秒: ttl,
        自动投递: auto,
        重连作废: voidR,
        冻结: freeze,
        待投门禁听法: listen,
      });
      setMsg(formatResult(r));
      await load();
    } catch (e) {
      setMsg("保存失败：" + e.message);
    } finally {
      setSaving(false);
    }
  };
  const effectiveListen = pol?.有效待投门禁听法 || listen || LISTEN_CORRIDOR;
  return (
    <div>
      <h1>规钉页</h1>
      <p className="lead">
        遗嘱 TTL、异常是否自动投递、重连是否作废、全局冻结。半投途会把当时快照钉住。
        「待投门禁听法」决定同一会话挂着未冲待投时，新附着裁决听哪一个权威读数：拨档后到附着条重试，成败与三处对读会整体翻面。
      </p>
      <div className="row">
        <label>TTL秒<input type="number" value={ttl} onChange={(e) => setTtl(+e.target.value || 0)} /></label>
        <label>自动投递
          <select value={auto} onChange={(e) => setAuto(e.target.value)}>
            <option value="是">是</option><option value="否">否</option>
          </select>
        </label>
        <label>重连作废
          <select value={voidR} onChange={(e) => setVoidR(e.target.value)}>
            <option value="否">否</option><option value="是">是</option>
          </select>
        </label>
        <label>冻结
          <select value={freeze} onChange={(e) => setFreeze(e.target.value)}>
            <option value="否">否</option><option value="是">是</option>
          </select>
        </label>
        <label>待投门禁听法
          <select value={listen} onChange={(e) => setListen(e.target.value)}>
            <option value="">（未选，按廊未冲集合裁决）</option>
            <option value={LISTEN_CORRIDOR}>{LISTEN_CORRIDOR}（有未冲投递〈待投/半投〉即挡新附着）</option>
            <option value={LISTEN_PIN}>{LISTEN_PIN}（看当前钉遗言状态，活钉放行并并入旁读）</option>
          </select>
        </label>
        <button onClick={save} disabled={saving}>{saving ? "保存中…" : "保存"}</button>
        <button className="secondary" onClick={load}>刷新</button>
      </div>
      <div className="gate-note">
        <div><b>库内已存听法：</b>{pol ? (pol.pend_gate_listen || "（空）") : "加载中…"}</div>
        <div><b>当前生效听法：</b>{effectiveListen}</div>
        {pol && pol.pend_gate_listen && pol.pend_gate_listen !== LISTEN_CORRIDOR && pol.pend_gate_listen !== LISTEN_PIN && (
          <div className="gate-note-warn">
            库内听法值「{pol.pend_gate_listen}」不在两档之内，门禁已按默认「{LISTEN_CORRIDOR}」裁决；本页保存后将归一为所选听法。
          </div>
        )}
        <div className="gate-note-detail">
          {effectiveListen === LISTEN_CORRIDOR
            ? "廊未冲集合档：附着提交时查该会话投递廊中未冲完（state=待投 或 半投在途）的记录；集合非空即拒绝新附着，旧投递保持原态、可继续冲投/收口。"
            : "遗言当前钉档：附着提交时读会话当前钉对应的遗言格状态；当前钉已进待投/半投未结才挡，否则放行换钉，廊内旧投递原样保留并写「门禁并入/并入旁读」事件。"}
        </div>
      </div>
      {pol && (
        <div className="kpi">
          <div className="cell"><div className="n">{pol.ttl_sec}</div><div className="l">TTL秒</div></div>
          <div className="cell"><div className="n">{pol.auto_fire}</div><div className="l">自动投递</div></div>
          <div className="cell"><div className="n">{pol.void_on_reconnect}</div><div className="l">重连作废</div></div>
          <div className="cell"><div className="n">{pol.freeze}</div><div className="l">冻结</div></div>
          <div className="cell"><div className="n gate-listen-n">{pol.pend_gate_listen || "默认廊档"}</div><div className="l">待投门禁听法</div></div>
        </div>
      )}
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
