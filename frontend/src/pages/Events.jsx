import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Events() {
  const [did, setDid] = useState(1);
  const [kw, setKw] = useState("");
  const [appliedKw, setAppliedKw] = useState("");
  const [list, setList] = useState([]);
  const load = async () => setList((await api.events(did, appliedKw)).列表 || []);
  useEffect(() => { load().catch(console.error); /* eslint-disable-next-line */ }, [did, appliedKw]);
  const search = () => setAppliedKw(kw.trim());
  return (
    <div>
      <h1>事件读</h1>
      <p className="lead">附着、离线、投递、重连、规钉变更、门禁拒附/并入旁读等流水，便于旁读主链。</p>
      <div className="row">
        <label>端ID<input type="number" value={did} onChange={(e) => setDid(+e.target.value || 1)} /></label>
        <label>关键词<input value={kw} placeholder="如 门禁并入 / 并入旁读 / pend" onChange={(e) => setKw(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") search(); }} /></label>
        <button onClick={search}>搜索</button>
        <button className="secondary" onClick={load}>刷新</button>
      </div>
      <div className="panel">
        <table>
          <thead><tr><th>ID</th><th>种类</th><th>明细</th><th>时间</th></tr></thead>
          <tbody>
            {list.map((e) => (
              <tr key={e.id}>
                <td>{e.id}</td><td>{e.kind}</td><td className="evt-detail">{e.detail}</td><td>{e.at}</td>
              </tr>
            ))}
            {!list.length && <tr><td colSpan={4}>无匹配事件</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
