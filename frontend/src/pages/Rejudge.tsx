import { useEffect, useState } from "react";
import { api } from "../api";
import { languages } from "../utils/boilerplateGenerator";
import "./rejudge.css";

type Mode = "original" | "current";
type Result = {
  id:string; status:string; verdict:string|null; created_at:string; version:number|null;
  runner:null|{image:string; wrapper:string; engine:string; checker_image?:string};
};
type Submission = Result & {username:string; problem:string; language:string};
type Comparison = Result & {mode:Mode; requested_by:string|null};
const waiting = (row:Result) => ["PENDING","RUNNING"].includes(row.status);
const version = (row:Result) => row.version ? "v"+row.version : "Legacy";
const when = (row:Result) => new Date(row.created_at+"Z").toLocaleString();

function Inspector({item}:{item:Submission}){
  const [runs,setRuns] = useState<Comparison[]>([]);
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const [tick,refresh] = useState(0);
  const [queued,setQueued] = useState(false);
  const path = "/admin/submissions/"+item.id;
  useEffect(()=>{
    const ctrl = new AbortController();
    let timer:number;
    async function load(){
      try {
        const rows:Comparison[] = await api(path+"/rejudges",undefined,ctrl.signal);
        if(ctrl.signal.aborted) return;
        setRuns(rows);
        setQueued(false);
        if(rows.some(waiting)) timer = window.setTimeout(load,2000);
      } catch(e){ if(!ctrl.signal.aborted) setError((e as Error).message); }
    }
    void load();
    return ()=>{ctrl.abort();clearTimeout(timer);};
  },[path,tick]);

  async function submit(mode:Mode){
    setBusy(true);
    setError("");
    try {
      await api(path+"/rejudge",{mode});
      setQueued(true);
    } catch(e){setError((e as Error).message);}
    finally{refresh(n=>n+1);setBusy(false);}
  }
  const locked = busy || queued || runs.some(waiting) || waiting(item);
  return <section className="rj-inspector">
    <small>Official result · {version(item)}</small>
    <h3>{item.problem}</h3>
    <p>{item.username} · {languages[item.language]} · {when(item)}</p>
    <strong>{item.verdict || item.status}</strong>
    <details><summary>Grading environment</summary>
      <p>Submission {item.id}</p>
      {item.runner ? <><p>Image {item.runner.image}</p><p>Wrapper {item.runner.wrapper}</p>
        <p>Engine {item.runner.engine}</p>{item.runner.checker_image && <p>Checker image {item.runner.checker_image}</p>}</>
        : <p>No runner recorded.</p>}
    </details>
    {!item.version && <p>This submission predates versioning. Only the current tests are available.</p>}
    <div className="rj-actions">
      <button disabled={locked || !item.version || !item.runner} onClick={()=>submit("original")}>Replay original</button>
      <button disabled={locked} onClick={()=>submit("current")}>Judge current version</button>
    </div>
    {error && <p role="alert">{error}</p>}
    <h4>Comparison history</h4>
    {queued && <p role="status">Comparison queued…</p>}
    {!queued && !runs.length && <p>No comparisons yet.</p>}
    {runs.map(run=><div className="rj-run" key={run.id}>
      <span>{run.mode==="original"?"Original":"Current"} {run.version ? version(run) : ""}</span>
      <strong className={run.status==="COMPLETED" && run.verdict!==item.verdict?"rj-change":""}>{run.verdict || run.status}</strong>
      <small>{when(run)} · {run.requested_by || "Admin"}</small>
    </div>)}
  </section>;
}

export default function Rejudge(){
  const [offset,setOffset] = useState(0);
  const [tick,refresh] = useState(0);
  const [items,setItems] = useState<Submission[]>([]);
  const [id,select] = useState("");
  const [error,setError] = useState("");
  const [loading,setLoading] = useState(true);
  useEffect(()=>{
    const ctrl = new AbortController();
    setLoading(true);
    setError("");
    api("/admin/submissions?skip="+offset,undefined,ctrl.signal)
      .then(rows=>{if(!ctrl.signal.aborted)setItems(rows);})
      .catch(e=>{if(!ctrl.signal.aborted)setError(e.message);})
      .finally(()=>{if(!ctrl.signal.aborted)setLoading(false);});
    return ()=>ctrl.abort();
  },[offset,tick]);
  const item = items.find(row=>row.id===id) ?? items[0];
  return <div className="rj-scroll"><section className="rj">
    <h2>Rejudge submissions</h2>
    <p>Compare verdicts without changing official results, progress or contest scores.</p>
    <div className="rj-actions">
      <button disabled={loading || !offset} onClick={()=>setOffset(n=>n-50)}>Previous</button>
      Page {offset/50+1}
      <button disabled={loading || items.length<50} onClick={()=>setOffset(n=>n+50)}>Next</button>
      <button disabled={loading} onClick={()=>refresh(n=>n+1)}>Refresh</button>
    </div>
    {error ? <p role="alert">{error}</p> : loading ? <p>Loading submissions…</p> : !item ?
      <p>No submissions on this page.</p> : <div className="rj-layout">
        <div className="rj-list">{items.map(row=>
          <button key={row.id} aria-pressed={item.id===row.id} onClick={()=>select(row.id)}>
            <b>{row.problem} · {version(row)}</b><span>{row.verdict || row.status}</span>
            <small>{row.username} · {languages[row.language]} · {when(row)}</small>
          </button>)}</div>
        <Inspector key={item.id} item={item}/>
      </div>}
  </section></div>;
}
