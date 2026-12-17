import { useEffect, useState } from "react";
import { Activity, RefreshCw } from "lucide-react";
import { api } from "../api";
import { languages } from "../utils/boilerplateGenerator";
import "./performance.css";

type Reading = {
  at: string; pending: number; running: number; oldest_seconds: number | null;
  redis: boolean; dispatcher: boolean | null; queue: number | null;
  worker: null | {
    active: number; slots: number | null; waiting: number; reserved_mb: number;
    budget_mb: number; cache_bytes: number; cache_limit: number;
  };
  recent: null | {
    count: number; rejudges: number; submissions: number; errors: number; hits: number; misses: number;
    p50: number | null; p95: number | null; wait_p95: number | null; build_p50: number | null;
    buckets: number[]; languages: {name:string; jobs:number; p95:number}[];
  };
};

function duration(ms:number|null) {
  if (ms === null) return "—";
  return ms < 1000 ? ms+" ms" : (ms/1000).toFixed(2)+" s";
}

function Service({name, up}:{name:string; up:boolean|null}) {
  return <span className={"pm-service "+(up===null?"unknown":up?"online":"offline")}>
    {name} · {up===null?"Unknown":up?"Online":"Offline"}
  </span>;
}

function Meter({name, value, limit, label}:{name:string; value:number; limit:number; label:string}) {
  return <div className="pm-meter">
    <div><span>{name}</span><strong>{label}</strong></div>
    <progress aria-label={name} value={Math.min(value, limit)} max={limit || 1}/>
  </div>;
}

export default function Performance(){
  const [data,setData] = useState<Reading>();
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const [tick,setTick] = useState(0);
  useEffect(()=>{
    const ctrl = new AbortController();
    let timer:number;
    let running = false;
    async function refresh(){
      if (running || ctrl.signal.aborted || document.hidden) return;
      clearTimeout(timer);
      running = true;
      setBusy(true);
      const timeout = window.setTimeout(()=>ctrl.abort("timeout"), 10000);
      try {
        const next = await api("/admin/performance", undefined, ctrl.signal);
        if (!ctrl.signal.aborted) {setData(next); setError("");}
      } catch {
        if (!ctrl.signal.aborted || ctrl.signal.reason==="timeout")
          setError("Update failed. Displayed readings may be stale.");
      } finally {
        clearTimeout(timeout);
        running = false;
        if (!ctrl.signal.aborted || ctrl.signal.reason==="timeout"){
          setBusy(false);
          timer = window.setTimeout(()=>setTick(t=>t+1), 5000);
        }
      }
    }
    void refresh();
    document.addEventListener("visibilitychange",refresh);
    return ()=>{ clearTimeout(timer); ctrl.abort(); document.removeEventListener("visibilitychange",refresh); };
  },[tick]);
  const w = data?.worker;
  const r = data?.recent;
  const peak = Math.max(1,...(r?.buckets ?? []));
  const eligible = r ? r.hits+r.misses : 0;
  return <div className="pm-scroll"><section className="pm">
    <header><div><h2><Activity/>Judge performance</h2>
      <small>{data ? "Updated "+new Date(data.at).toLocaleTimeString() : "Waiting for readings"} · Refreshes every 5 seconds</small></div>
      <button disabled={busy} onClick={()=>setTick(t=>t+1)}><RefreshCw size={15}/>Refresh</button>
    </header>
    {error && <p className="pm-warn" role="alert">{error}</p>}
    {!data && !error && <p role="status">Loading performance data…</p>}
    {data && <>
      <div className="pm-services">
        <Service name="Redis" up={data.redis}/>
        <Service name="Worker" up={data.redis?!!w:null}/>
        <Service name="Recovery" up={data.dispatcher}/>
      </div>
      {!data.redis ? <p className="pm-warn">Redis is unavailable. Only database counts are current.</p> :
        !w ? <p className="pm-warn">No worker heartbeat in the last 15 seconds. Check the Celery worker.</p> :
        !data.dispatcher && <p className="pm-warn">No recovery heartbeat in the last 35 seconds. Check the dispatcher.</p>}
      <div className="pm-grid">
        <article>Queue depth<b>{data.queue ?? "—"}</b><small>Run and Submit messages</small></article>
        <article>Pending submissions<b>{data.pending}</b><small>{data.oldest_seconds===null?"No backlog":"Oldest · "+data.oldest_seconds+" s"}</small></article>
        <article>Running submissions<b>{data.running}</b><small>Excludes previews</small></article>
        <article>Worker errors<b>{r?.errors ?? "—"}</b><small>Recent internal judge errors</small></article>
      </div>
      {w && <article className="pm-capacity">
        <Meter name="Active tasks" value={w.active} limit={w.slots ?? w.active} label={w.active+" / "+(w.slots ?? "—")}/>
        <Meter name="Reserved memory" value={w.reserved_mb} limit={w.budget_mb} label={w.reserved_mb+" / "+w.budget_mb+" MiB"}/>
        <Meter name="Build cache" value={w.cache_bytes} limit={w.cache_limit} label={w.cache_limit?(w.cache_bytes/1048576).toFixed(2)+" / "+w.cache_limit/1048576+" MiB":"Disabled"}/>
        {w.waiting>0 && <small>{w.waiting} waiting for memory</small>}
      </article>}
      {r && <>
        <h3>Last 15 minutes</h3>
        <small>{r.count} attempts · {r.submissions} submissions · {r.count-r.submissions-r.rejudges} previews · {r.rejudges} rejudges · Latest 500 attempts</small>
        <div className="pm-detail">
          <article>Completed attempts per minute
            <div className="pm-chart">{r.buckets.map((count,i)=>
              <div key={i} title={(15-i)+" to "+(14-i)+" minutes ago · "+count+" attempts"}>
                <small>{count||""}</small><i style={{height:Math.max(2,90*count/peak)}}/>
              </div>)}</div>
            <footer><small>15 min ago</small><small>Now</small></footer>
          </article>
          <article><dl>
            <div><dt>Median grading time</dt><dd>{duration(r.p50)}</dd></div>
            <div><dt>Grading time · p95</dt><dd>{duration(r.p95)}</dd></div>
            <div><dt>Submission wait · p95</dt><dd>{duration(r.wait_p95)}</dd></div>
            <div><dt>Median build time</dt><dd>{duration(r.build_p50)}</dd></div>
            <div><dt>Cache hits</dt><dd>{eligible?Math.round(100*r.hits/eligible)+"% ("+r.hits+"/"+eligible+")":"—"}</dd></div>
          </dl></article>
        </div>
        {r.count ? <article><table><thead><tr><th>Language</th><th>Attempts</th><th>Grading p95</th></tr></thead>
          <tbody>{r.languages.map(row=><tr key={row.name}><td>{languages[row.name] ?? row.name}</td><td>{row.jobs}</td><td>{duration(row.p95)}</td></tr>)}</tbody>
        </table></article> : <p>No recent attempts. Run or submit a solution to see timings.</p>}
        <small>Grading includes build and sandbox startup. Wait measures time to the first submission claim. The 95th percentile is the time within which 95% of attempts finished.</small>
      </>}
    </>}
  </section></div>;
}
