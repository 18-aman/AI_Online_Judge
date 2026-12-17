import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, ArrowUpRight, Bookmark, CalendarDays, Circle, CircleCheck, CircleDashed,
  Flame, Search, Shuffle, Sparkles, ChevronDown, X, ListFilter } from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { accountKey, api } from "../api";
import { Summit } from "../Summit";

type Problem = {
  id:string; title:string; difficulty:string; user_status:string;
  topics:{id:string;name:string}[];
};
type Practice = {streak:number; daily?:Problem & {done:boolean}};
type Overview = {topics:string[]; counts:Record<string,{solved:number;total:number}>};
const pageSize=20;
type Pick = {id:string; title:string; difficulty:string; focus?:string; match_score?:number; win_probability?:number};
const levels=["EASY","MEDIUM","HARD"];
function Difficulty({level}:{level:string}){
  return <span className={"level "+level}>{level.toLowerCase()}</span>;
}

export default function ProblemList(){
  const {logout}=useAuth();
  const [rows,setRows]=useState<Problem[]>([]);
  const [total,setTotal]=useState(0);
  const [page,setPage]=useState(0);
  const [summary,setSummary]=useState<Overview>({topics:[],counts:{}});
  const [practice,setPractice]=useState<Practice>();
  const [picks,setPicks]=useState<Pick[]>([]);
  const [error,setError]=useState("");
  const [loading,setLoading]=useState(true);
  const [search,setSearch]=useState("");
  const [topic,setTopic]=useState("");
  const [difficulty,setDifficulty]=useState("");
  const [status,setStatus]=useState("");
  const [onlySaved,setOnlySaved]=useState(false);
  const storageKey=accountKey()+"bookmarks";
  const [saved,setSaved]=useState<string[]>(()=>{
    try {const ids=JSON.parse(localStorage.getItem(storageKey)||"[]");return Array.isArray(ids)?ids:[];}
    catch{return [];}
  });
  const [saveWarning,setSaveWarning]=useState(false);
  const input=useRef<HTMLInputElement>(null);
  const navigate=useNavigate();
  useEffect(()=>{
    const ctrl=new AbortController();
    const get=(path:string)=>api(path,undefined,ctrl.signal);
    get("/practice").then(setPractice).catch(()=>{});
    get("/recommendations/").then(setPicks).catch(()=>{});
    get("/problems/catalog/overview").then(setSummary).catch(e=>{if(!ctrl.signal.aborted)setError(e.message);});
    function focus(e:KeyboardEvent){
      if(e.key==="/" && !e.ctrlKey && !e.metaKey && !e.altKey && document.activeElement!==input.current){
        e.preventDefault();input.current?.focus();
      }
    }
    window.addEventListener("keydown",focus);
    return ()=>{ctrl.abort();window.removeEventListener("keydown",focus);};
  },[]);
  function toggle(id:string){
    const next=saved.includes(id)?saved.filter(v=>v!==id):[...saved,id];
    setSaved(next);
    try{localStorage.setItem(storageKey,JSON.stringify(next));setSaveWarning(false);}
    catch{setSaveWarning(true);}
  }
  function clear(){setSearch("");setTopic("");setStatus("");setDifficulty("");setOnlySaved(false);}
  const filterKey=JSON.stringify({search:search.trim(),topic,difficulty:difficulty||null,status:status||null,
    saved:onlySaved?saved:null});
  const previous=useRef(filterKey);
  useEffect(()=>{
    const ctrl=new AbortController();
    setLoading(true);
    const changed=previous.current!==filterKey;
    previous.current=filterKey;
    if(changed&&page!==0){setPage(0);return;}
    const timer=setTimeout(async()=>{
      try{
        const data=await api("/problems/catalog",{...JSON.parse(filterKey),skip:page*pageSize,limit:pageSize},ctrl.signal);
        if(ctrl.signal.aborted)return;
        if(page && data.total<=page*pageSize){setPage(Math.max(0,Math.ceil(data.total/pageSize)-1));return;}
        setRows(data.items);setTotal(data.total);
      }catch(e){if(!ctrl.signal.aborted)setError((e as Error).message);}
      finally{if(!ctrl.signal.aborted)setLoading(false);}
    },search?220:0);
    return ()=>{clearTimeout(timer);ctrl.abort();};
  },[filterKey,page,search]);
  async function pickRandom(){
    try{
      const {id}=await api("/problems/catalog",{...JSON.parse(filterKey),random:true});
      if(id)navigate("/problems/"+id);
    }catch(e){setError((e as Error).message);}
  }
  const topics=summary.topics;
  const solved=Object.values(summary.counts).reduce((sum,c)=>sum+c.solved,0);
  const available=Object.values(summary.counts).reduce((sum,c)=>sum+c.total,0);
  const progress=solved/Math.max(available,1);
  const daily=practice?.daily;
  const dailyProblem=daily;
  if(error)return <div className="page-wrap" role="alert">{error} <button className="text-amber-300" onClick={()=>location.reload()}>Retry</button> <button className="ml-4 text-amber-300" onClick={logout}>Sign in again</button></div>;
  return <div className="page-wrap catalog">
    <div className="highlights">
      <section className="challenge">
        <Summit wide/>
        <div className="challenge-copy">
          <div className="eyebrow"><CalendarDays/> Daily challenge</div>
          <h1>{daily?.title||(loading?"Loading...":"Choose a problem")}</h1>
          <div className="daily-meta">{dailyProblem&&<><Difficulty level={dailyProblem.difficulty}/><span>{dailyProblem.topics.map(t=>t.name).join(" · ")}</span></>}</div>
          {daily?<Link to={"/problems/"+daily.id} className="sun-button">{daily.done?"Solved · Revisit":"Solve challenge"}<ArrowRight/></Link>:
            <a className="sun-button" href="#library">Browse problems <ArrowRight/></a>}
        </div>
      </section>
      <section className="progress-box">
        <div className="progress-header"><h2>Your progress</h2><span title="Consecutive days with an accepted solution, UTC"><Flame/>{practice?.streak??0} day streak</span></div>
        <div className="progress-body">
          <div className="solved-ring">
            <svg viewBox="0 0 120 120" aria-hidden="true">
              <circle cx="60" cy="60" r="53" fill="none" stroke="#292f43" strokeWidth="9"/>
              <circle cx="60" cy="60" r="53" fill="none" pathLength="100" stroke="#ffc16d" strokeLinecap="round" strokeWidth="9"
                strokeDasharray={progress*100+" 100"} transform="rotate(-90 60 60)" opacity={progress?1:0}/>
            </svg>
            <div><b>{solved}</b><span> / {available}</span><small>Solved</small></div>
          </div>
          <div className="counts">{levels.map(level=><div key={level}><span className={level}>{level.toLowerCase()}</span>
            <strong>{summary.counts[level]?.solved??0} <small>/ {summary.counts[level]?.total??0}</small></strong></div>)}</div>
        </div>
      </section>
    </div>
    <div className="section-head" id="library">
      <h2>Problems <small>{total}</small></h2>
      <button className="shuffle" disabled={!total||loading} onClick={pickRandom}><Shuffle/> Pick random</button>
    </div>
    <div className="filters">
      <div className="search"><Search/><input aria-label="Search problems" maxLength={200} placeholder="Search problems or topics" ref={input} value={search} onChange={e=>setSearch(e.target.value)}/>
        {search?<button aria-label="Clear search" onClick={()=>setSearch("")}><X/></button>:<kbd>/</kbd>}
      </div>
      <label><ListFilter/><select aria-label="Topic" value={topic} onChange={e=>setTopic(e.target.value)}><option value="">All topics</option>{topics.map(t=><option key={t}>{t}</option>)}</select><ChevronDown/></label>
      <label><select aria-label="Difficulty" value={difficulty} onChange={e=>setDifficulty(e.target.value)}><option value="">Difficulty</option>{levels.map(l=><option key={l} value={l}>{l[0]+l.slice(1).toLowerCase()}</option>)}</select><ChevronDown/></label>
      <label><select aria-label="Status" value={status} onChange={e=>setStatus(e.target.value)}><option value="">Status</option><option value="SOLVED">Solved</option><option value="ATTEMPTED">Attempted</option><option value="TODO">Not started</option></select><ChevronDown/></label>
      <button className="saved" aria-pressed={onlySaved} onClick={()=>setOnlySaved(!onlySaved)}><Bookmark/> Saved</button>
    </div>
    {saveWarning&&<p role="alert">Bookmarks are only available until you reload this page.</p>}
    <div className="problem-table">
      <div className="problem-row table-head"><span>Status</span><span>Title</span><span>Topic</span><span>Difficulty</span><span className="sr-only">Bookmark</span></div>
      {loading?<div role="status" className="empty-table">Loading problems...</div>:!rows.length?
        <div className="empty-table">No problems found. <button onClick={clear}>Clear filters</button></div>:
        rows.map(p=><div className="problem-row" key={p.id}>
          <span className={"state "+p.user_status} title={p.user_status==="SOLVED"?"Solved":p.user_status==="ATTEMPTED"?"Attempted":"Not started"}>
            {p.user_status==="SOLVED"?<CircleCheck/>:p.user_status==="ATTEMPTED"?<CircleDashed/>:<Circle/>}</span>
          <Link className="problem-link" to={"/problems/"+p.id}>{p.title}</Link>
          <div className="topic-list">{p.topics.map(t=><button key={t.id} onClick={()=>setTopic(t.name)}>{t.name}</button>)}</div>
          <div><Difficulty level={p.difficulty}/></div>
          <button className="bookmark" aria-label={"Save "+p.title} aria-pressed={saved.includes(p.id)} onClick={()=>toggle(p.id)}><Bookmark/></button>
        </div>)}
    </div>
    {total>pageSize&&<nav className="catalog-pages" aria-label="Problem pages">
      <button disabled={loading||!page} onClick={()=>setPage(page-1)}>Previous</button>
      <span aria-live="polite">Page {page+1} of {Math.ceil(total/pageSize)}</span>
      <button disabled={loading||(page+1)*pageSize>=total} onClick={()=>setPage(page+1)}>Next</button>
    </nav>}
    {picks.length>0&&<section className="picks">
      <h2><Sparkles/> Recommended for you</h2>
      <div>{picks.map(p=><Link key={p.id} to={"/problems/"+p.id}>
        <div><Difficulty level={p.difficulty}/><ArrowUpRight/></div><h3>{p.title}</h3>
        {p.focus&&<p>Practice {p.focus}</p>}
        {p.match_score!=null&&<p>{p.match_score.toFixed(1)}% match {p.win_probability!=null&&" · "+p.win_probability.toFixed(1)+"% estimated success"}</p>}
      </Link>)}</div>
    </section>}
  </div>;
}
