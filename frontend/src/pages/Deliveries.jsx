import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

const STATES = ["全部", "待投", "半投", "已投", "作废"];

export default function Deliveries() {
  const [did, setDid] = useState(1);
  const [list, setList] = useState([]);
  const [tid, setTid] = useState(1);
  const [stateF, setStateF] = useState("全部");
  const [kw, setKw] = useState("");
  const [msg, setMsg] = useState("");
  const load = async () => setList((await api.deliveries(did, {
    state: stateF === "全部" ? "" : stateF,
    q: kw.trim(),
  })).列表 || []);
  useEffect(() => { load().catch(console.error); /* eslint-disable-next-line */ }, [did]);
  const flush = async () => {
    setMsg(formatResult(await api.flush({ 投递ID: tid })));
    await load();
  };
  const voidD = async () => {
    setMsg(formatResult(await api.voidD({ 投递ID: tid, 原因: "人工作废" })));
    await load();
  };
  return (
    <div>
      <h1>投递廊</h1>
      <p className="lead">异常断开触发的遗言投递队列。可冲成已投，也可作废。按状态筛选「待投」、按主题/载荷/原因/ID 搜 d-pend 一类标识。</p>
      <div className="row">
        <label>端ID<input type="number" value={did} onChange={(e) => setDid(+e.target.value || 1)} /></label>
        <label>状态
          <select value={stateF} onChange={(e) => setStateF(e.target.value)}>
            {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        <label>标识关键词<input value={kw} placeholder="如 pend/old 或投递ID" onChange={(e) => setKw(e.target.value)} /></label>
        <label>投递ID<input type="number" value={tid} onChange={(e) => setTid(+e.target.value || 1)} /></label>
        <button onClick={load}>筛选/刷新</button>
        <button onClick={flush}>冲投</button>
        <button className="secondary" onClick={voidD}>作废</button>
      </div>
      <div className="panel">
        <table>
          <thead><tr><th>ID</th><th>遗言</th><th>会话</th><th>主题</th><th>状态</th><th>原因</th><th>时间</th></tr></thead>
          <tbody>
            {list.map((d) => (
              <tr key={d.id}>
                <td>{d.id}</td><td>{d.will_id}</td><td>{d.session_id}</td>
                <td>{d.topic}</td><td>{d.state}</td><td>{d.reason}</td><td>{d.at}</td>
              </tr>
            ))}
            {!list.length && <tr><td colSpan={7}>无匹配投递</td></tr>}
          </tbody>
        </table>
      </div>
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
