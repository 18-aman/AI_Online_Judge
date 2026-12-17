import { useEffect, useState } from "react";
import { api } from "../api";

type Report = {
  id:string; problem:string; language:string; score:number; shared_fingerprints:number; players:[string,string];
  status:"open"|"dismissed"|"follow-up"; algorithm:string; scope:string; explanation:string;
};
type Detail = Report & {code:[string|null,string|null]; reviews:{action:string;note:string;admin:string|null;created_at:string}[]};

/** Admin-only similarity leads for one finished contest. A lead is never a moderation decision. */
export default function Similarity({contest}:{contest:string}){
  const [reports,setReports]=useState<Report[]>([]);
  const [detail,setDetail]=useState<Detail>();
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  const load=()=>api("/admin/contests/"+contest+"/similarity").then(setReports).catch(e=>setMessage(e.message));
  useEffect(()=>{setDetail(undefined);setReports([]);void load();},[contest]);
  async function analyze(){
    setBusy(true);setMessage("");
    try{
      const run=await api("/admin/contests/"+contest+"/similarity",{});
      setMessage(`Compared ${run.pairs_compared} pairs in ${run.groups} groups; ${run.new_reports} new leads (${run.algorithm}).`);
      await load();
    }catch(e){setMessage((e as Error).message);}finally{setBusy(false);}
  }
  async function review(id:string,action:Report["status"]){
    const note=action==="open"?"":prompt("Optional note for the review log")??"";
    try{
      await api("/admin/similarity/"+id+"/review",{action,note});
      await load();
      if(detail?.id===id)setDetail(await api("/admin/similarity/"+id));
    }catch(e){setMessage((e as Error).message);}
  }
  return <section className="mt-4">
    <h3>Similarity review</h3>
    <p className="text-sm text-slate-400">Compares each player's latest submission within the same problem revision and language. Scores are a heuristic for human review, never proof of copying, and they do not affect results. Opening a report is logged.</p>
    <button disabled={busy} onClick={analyze}>{busy?"Analyzing…":"Find similar submissions"}</button>
    {message&&<p role="status" className="text-sm">{message}</p>}
    {!reports.length&&<p className="text-sm text-slate-400">No leads above the threshold.</p>}
    <table className="w-full text-left text-sm mt-2">{reports.length>0&&<thead><tr><th>Score</th><th>Players</th><th>Problem</th><th>Status</th><th/></tr></thead>}
      <tbody>{reports.map(r=><tr key={r.id}>
        <td>{Math.round(r.score*100)}%</td><td>{r.players.join(" · ")}</td><td>{r.problem} ({r.language})</td><td>{r.status}</td>
        <td className="flex gap-2">
          <button onClick={()=>api("/admin/similarity/"+r.id).then(setDetail).catch(e=>setMessage(e.message))}>Review</button>
          {r.status!=="dismissed"&&<button onClick={()=>review(r.id,"dismissed")}>Dismiss</button>}
          {r.status!=="follow-up"&&<button onClick={()=>review(r.id,"follow-up")}>Follow up</button>}
          {r.status!=="open"&&<button onClick={()=>review(r.id,"open")}>Reopen</button>}
        </td></tr>)}</tbody></table>
    {detail&&<div className="mt-3">
      <p className="text-sm text-amber-300">{detail.explanation}</p>
      <p className="text-sm text-slate-400">{detail.scope} Method {detail.algorithm}; {detail.shared_fingerprints} shared fingerprints.</p>
      <div className="grid md:grid-cols-2 gap-3">{detail.code.map((code,i)=><div key={i}>
        <strong>{detail.players[i]}</strong><pre className="max-h-80 overflow-auto">{code??"Source unavailable"}</pre></div>)}</div>
      <ul className="text-sm">{detail.reviews.map((r,i)=><li key={i}>{r.action} · {r.admin??"unknown"} · {new Date(r.created_at+"Z").toLocaleString()}{r.note&&" · "+r.note}</li>)}</ul>
      <button onClick={()=>setDetail(undefined)}>Close</button>
    </div>}
  </section>;
}
