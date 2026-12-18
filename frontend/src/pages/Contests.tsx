import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import { api, stream } from "../api";
import { useAuth } from "../contexts/AuthContext";
import Similarity from "./Similarity";

type Task = {id:string;title:string;points:number};
type Mode = "practice"|"rated";
type Event = {id:string;title:string;start:string;end:string;state:string;mode:Mode;problems:Task[]};
const RULES:Record<Mode,string> = {
  practice:"Practice event: unrated. Results appear in the standings but never change contest ratings.",
  rated:"Rated contest: problems are unseen until the start, the AI coach and discussion are off while it runs, and final standings update ratings for every player who submitted.",
};
type Rank = {username:string;score:number;penalty:number;rank:number};
type Standings = {state:string;final:boolean;pending:number;failed?:number;rows:Rank[]};
type Audit = {id:string;action:string;reason:string;admin:string|null;created_at:string};

export default function Contests(){
  const {isAdmin}=useAuth();
  const [events,setEvents]=useState<Event[]>([]);
  const [tasks,setTasks]=useState<Task[]>([]);
  const [selected,setSelected]=useState("");
  const [standings,setStandings]=useState<Standings>();
  const [live,setLive]=useState(false);
  const [audit,setAudit]=useState<Audit[]>([]);
  const [notice,setNotice]=useState("");
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const [clock,setClock]=useState(Date.now());
  useEffect(()=>{
    if(isAdmin)api("/admin/problems/").then(setTasks).catch(e=>setError(e.message));
    const timer=setInterval(()=>setClock(Date.now()),1000);
    return ()=>clearInterval(timer);
  },[isAdmin]);
  useEffect(()=>{
    const controller=new AbortController();
    async function refresh(){
      try{
        const events:Event[]=await api("/contests",undefined,controller.signal);
        setEvents(events);
        if(!selected && events.length)setSelected((events.find(e=>e.state==="Live")||events[0]).id);
      }catch(e){if(!controller.signal.aborted)setError((e as Error).message);}
    }
    void refresh();
    const timer=setInterval(refresh,30000);
    return ()=>{controller.abort();clearInterval(timer);};
  },[selected,busy]);
  useEffect(()=>{
    // Standings arrive as they change. If the stream drops, read once and reconnect.
    if(!selected)return;
    const controller=new AbortController();
    (async()=>{
      while(!controller.signal.aborted){
        try{
          await stream("/contests/"+selected+"/standings/stream",data=>{setStandings(data);setLive(true);},controller.signal);
        }catch{
          if(controller.signal.aborted)return;
          setLive(false);
          try{setStandings(await api("/contests/"+selected+"/standings",undefined,controller.signal));}catch{/* retried below */}
        }
        await new Promise(resolve=>setTimeout(resolve,3000));
      }
    })();
    return ()=>controller.abort();
  },[selected,busy]);
  const active=events.find(e=>e.id===selected);
  const board=standings?.rows??[];
  const ended=active&&(active.state==="Awaiting results"||active.state==="Final");
  async function admin(action:string,body:object,question?:string){
    if(!active||(question&&!confirm(question)))return;
    setBusy(true);setError("");setNotice("");
    try{
      const result=await api("/admin/contests/"+active.id+"/"+action,body);
      setNotice(action==="rejudge"?result.queued+" rejudges queued. Apply a correction once they finish.":"Done.");
      setAudit(await api("/admin/contests/"+active.id+"/audit"));
    }catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  const remaining=active?Math.max(0,Math.ceil((Date.parse(active.state==="Upcoming"?active.start:active.end)-clock)/1000)):0;
  return <div className="events page-wrap themed">
    <h1>Contests</h1>
    <p>Each problem scores once. Ties use total minutes to solve plus 20 minutes per earlier failed attempt on solved problems.</p>
    {error&&<p role="alert" className="text-orange-300">{error}</p>}
    {isAdmin&&<details><summary>Schedule a contest</summary>
      <form className="grid gap-3" onSubmit={async e=>{
        e.preventDefault();const form=e.currentTarget;const data=new FormData(form);
        setBusy(true);setError("");
        try{
          const result=await api("/contests",{title:data.get("title"),start:new Date(String(data.get("start"))).toISOString(),
            end:new Date(String(data.get("end"))).toISOString(),problems:data.getAll("tasks"),mode:data.get("mode")});
          setStandings(undefined);setSelected(result.id);form.reset();
        }catch(e){setError((e as Error).message);}finally{setBusy(false);}
      }}>
        <input name="title" required maxLength={120} placeholder="Contest title"/>
        <label>Starts <input required name="start" type="datetime-local"/></label>
        <label>Ends <input required name="end" type="datetime-local"/></label>
        <label>Mode <select name="mode" defaultValue="practice">
          <option value="practice">Practice (unrated)</option>
          <option value="rated">Rated (must start in the future)</option>
        </select></label>
        <div className="max-h-48 overflow-auto">{tasks.map(t=><label className="block" key={t.id}><input name="tasks" value={t.id} type="checkbox"/> {t.title}</label>)}</div>
        <button className="primary" disabled={busy}>Schedule</button>
      </form></details>}
    <div className="event-grid grid md:grid-cols-3 gap-6 mt-6">
      <aside>{!events.length&&<div className="event-empty">
        <h2>No upcoming contests</h2><p>Practice a problem while you wait for the next round.</p>
        <Link className="sun-button" to="/">Browse problems</Link>
      </div>}{events.map(e=><button key={e.id} aria-pressed={e.id===selected} className="w-full mb-2 justify-between" onClick={()=>{if(e.id!==selected){setStandings(undefined);setAudit([]);setNotice("");setSelected(e.id);}}}>
        {e.title}<small>{e.state} · {e.mode==="rated"?"Rated":"Practice"}</small></button>)}</aside>
      {active&&<section className="md:col-span-2">
        <h2>{active.title} <small className={active.mode==="rated"?"text-amber-300":"text-slate-400"}>{active.mode==="rated"?"Rated":"Practice · unrated"}</small></h2>
        <p className="text-sm text-slate-400">{RULES[active.mode]}</p>
        <p>{new Date(active.start).toLocaleString()} – {new Date(active.end).toLocaleString()}</p>
        {remaining>0&&<p className="text-emerald-300">{active.state==="Upcoming"?"Starts in ":"Remaining "}{Math.floor(remaining/3600)}h {Math.floor(remaining/60)%60}m {remaining%60}s</p>}
        {active.problems.map(t=><Link className="block text-cyan-300 my-3" key={t.id} to={"/problems/"+t.id+(active.state==="Live"?"?contest="+active.id:"")}>{t.title} · {t.points} pts →</Link>)}
        <h2>Standings</h2>
        <small>{standings?.final?"Final results"
          :standings?.state==="Awaiting results"?"Provisional · "+standings.pending+" awaiting judgment"+(standings.failed?" · "+standings.failed+" failed to grade":"")
          :live?"Provisional · updates live":"Provisional · reconnecting for live updates"}</small>
        <table className="w-full text-left mt-4"><thead><tr><th>Rank</th><th>Player</th><th>Score</th><th>Minutes</th></tr></thead>
          <tbody>{board.map(r=><tr key={r.username}><td>{r.rank}</td><td>{r.username}</td><td>{r.score}</td><td>{r.penalty}</td></tr>)}</tbody></table>
        {!board.length&&<p>No judged entries yet.</p>}
        {isAdmin&&ended&&<details className="mt-6"><summary>Results administration</summary>
          {notice&&<p role="status" className="text-emerald-300">{notice}</p>}
          <div className="flex flex-wrap gap-2 my-3">
            {!standings?.final&&<button disabled={busy} onClick={()=>admin("finalize",{})}>Finalize</button>}
            {!standings?.final&&!!standings?.failed&&<button disabled={busy} onClick={()=>admin("finalize",{force:true},
              "Finalize without the "+standings.failed+" submissions that failed to grade? This is recorded in the audit log.")}>Finalize, excluding failures</button>}
            <button disabled={busy} onClick={()=>admin("rejudge",{mode:"current"},"Rejudge every submission against the current tests? Official verdicts do not change.")}>Rejudge all</button>
            {standings?.final&&<button disabled={busy} onClick={()=>{const reason=prompt("Why are the results being corrected? (at least 10 characters)");
              if(reason)void admin("corrections",{reason});}}>Apply rejudged verdicts</button>}
            <button disabled={busy} onClick={()=>api("/admin/contests/"+active.id+"/audit").then(setAudit).catch(e=>setError(e.message))}>Show audit log</button>
          </div>
          <p className="text-sm text-slate-400">Corrections recompute these results from the latest finished rejudges and replay later rated contests. Each one is recorded below.</p>
          {audit.map(a=><p key={a.id} className="text-sm"><strong>{a.action}</strong> · {a.admin??"system"} · {new Date(a.created_at+"Z").toLocaleString()}<br/>{a.reason}</p>)}
        <Similarity contest={active.id}/>
        </details>}
      </section>}
    </div>
  </div>;
}
