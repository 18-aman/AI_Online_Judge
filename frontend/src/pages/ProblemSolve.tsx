import { useEffect, useRef, useState } from "react";
import Interview from "../Interview";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { configureTypeScript } from "../utils/nodeTypes";
import Editor from "@monaco-editor/react";
import ReactMarkdown from "react-markdown";
import { Clock3, Cpu, Maximize2, Minimize2, Play, Send, MessagesSquare, History, Sparkles, Terminal, MessageCircle, Lightbulb } from "lucide-react";
import { api, accountKey } from "../api";
import { generateBoilerplate } from "../utils/boilerplateGenerator";

type Problem = {
  title:string; description:string; difficulty:string; time_limit:number; memory_limit:number;
  signature_schema?:Signature; test_cases:{id:string;input_data:string;expected_output:string}[];
  // Set by the contest endpoint: rated contests turn off the AI coach and discussion.
  assistance?:boolean;
};
type Case = {status:string; hidden?:boolean; error?:string; output?:string; expected?:string; runtime_ms?:number; memory_kb?:number};
type Result = {status:string; results?:Case[]};
type Attempt = {version?:number|null; id:string; language:string; verdict:string; status:string; created_at:string};
type Comment = {id:string; username:string; body:string};
import { languages, type Signature } from "../utils/boilerplateGenerator";
const panels = [["Console",Terminal],["History",History],["Coach",Sparkles],["Interview",MessagesSquare],["Discuss",MessageCircle],["Insights",Lightbulb]] as const;
type Insights = {players:number; solvers:number; submissions:number; acceptance:number|null; solved:boolean;
  languages:{language:string; solutions:number}[]; editorial:string|null;
  runtime:{language:string; yours_ms:number; players:number; median_ms:number; faster_than:number}|null};

export default function ProblemSolve() {
  const {id} = useParams();
  const [query] = useSearchParams();
  const contest = query.get("contest");
  // Contest statements come from the revision pinned when the contest was scheduled.
  const source = contest ? "/contests/" + contest + "/problems/" + id : "/problems/" + id;
  return <Workspace key={id + String(contest)} path={"/problems/" + id} source={source} contest={contest}/>;
}

function Workspace({path,source,contest}:{path:string;source:string;contest:string|null}) {
  const [problem,setProblem] = useState<Problem>();
  const [error,setError] = useState("");
  const [lang,setLang] = useState("python");
  const [drafts,setDrafts] = useState<Record<string,string>>({});
  const [save,setSave] = useState("");
  const [full,setFull] = useState(false);
  const [height,setHeight] = useState(260);
  const [panel,setPanel] = useState("Console");
  const [custom,setCustom] = useState(false);
  const [input,setInput] = useState("");
  const [result,setResult] = useState<Result>();
  const [submission,setSubmission]=useState<string>();
  const [busy,setBusy] = useState("");
  const [history,setHistory] = useState<Attempt[]>([]);
  const [pastResult,setPastResult] = useState<Result>();
  const [old,setOld] = useState<{language:string;code:string}>();
  const [hint,setHint] = useState("");
  const [coachError,setCoachError] = useState("");
  const [insights,setInsights] = useState<Insights>();
  const [level,setLevel] = useState(1);
  const [comments,setComments] = useState<Comment[]>([]);
  const [message,setMessage] = useState("");
  const [notice,setNotice] = useState("");
  const stop = useRef(new AbortController());
  const prefix = accountKey();
  const key = (language:string) => prefix + path + "/" + language;
  const draft = drafts[lang];
  const code = draft ?? generateBoilerplate(problem?.signature_schema,lang);

  function update(value:string, language=lang) {
    setDrafts(prev=>({...prev,[language]:value}));
    try {
      if (!prefix) throw new Error();
      localStorage.setItem(key(language),value);
      setSave("Saved on this device");
    } catch {setSave("Storage unavailable · unsaved");}
  }
  useEffect(()=>{
    const controller = new AbortController();
    stop.current = controller;
    api(source,undefined,controller.signal).then(setProblem).catch(e=>{if(!controller.signal.aborted)setError(e.message);});
    try {
      const saved:Record<string,string> = {};
      if(prefix) for(const language of Object.keys(languages)){
        const value = localStorage.getItem(key(language));
        if(value!==null) saved[language]=value;
      }
      setDrafts(saved);
    } catch {setSave("Storage unavailable");}
    return ()=>controller.abort();
  },[path,source,prefix]);

  useEffect(()=>{
    const controller = new AbortController();
    if(busy)return;
    if(panel==="Insights")
      api(path+"/insights",undefined,controller.signal).then(setInsights)
        .catch(e=>{if(!controller.signal.aborted)setNotice(e.message);});
    if(panel==="History" || panel==="Discuss"){
      const historyTab = panel==="History";
      api(path+(historyTab?"/history":"/comments"),undefined,controller.signal)
        .then(rows=>historyTab?setHistory(rows):setComments(rows))
        .catch(e=>{if(!controller.signal.aborted)setNotice(e.message);});
    }
    return ()=>controller.abort();
  },[panel,path,busy]);

  async function execute(submit:boolean){
    if(busy || !problem) return;
    setNotice("");setPanel("Console");setResult(undefined);
    setBusy(submit?"Submitting":"Running");
    if(submit)setSubmission(undefined);
    const signal=stop.current.signal;
    try{
      const job=await api(path+(submit?"/submit":"/run"),{language:lang,code,contest_id:contest,
        custom_input: !submit && custom ? input : undefined},signal);
      const url=submit?"/problems/submissions/"+job.submission_id:"/problems/runs/"+job.run_id;
      for(let i=0;i<120 && !signal.aborted;i++){
        await new Promise(resolve=>setTimeout(resolve,1000));
        const data=await api(url,undefined,signal);
        if(["PENDING","RUNNING"].includes(data.status)) continue;
        if(submit && data.status==="COMPLETED")setSubmission(job.submission_id);
        setResult({status:data.verdict||data.status,results:data.results});
        return;
      }
      throw new Error(submit?"Still judging. Check history later.":"Run timed out. Try again.");
    } catch(e){setResult({status:(e as Error).message});}
    finally{setBusy("");}
  }
  useEffect(()=>{
    function shortcut(e:KeyboardEvent){
      if(e.key==="Escape")setFull(false);
      if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){
        e.preventDefault();e.stopPropagation();
        if(!e.repeat) void execute(e.shiftKey);
      }
    }
    window.addEventListener("keydown",shortcut,true);
    return ()=>window.removeEventListener("keydown",shortcut,true);
  });

  async function coach(action:string){
    setBusy("Thinking");setCoachError("");
    try{
      const data=await api(path+"/"+action,{language:lang,code,hint_level:level});
      setHint(data.hint||data.review||data.message||data.analysis);
      if(action==="mentor")setLevel(Math.min(3,level+1));
    }catch(e){setCoachError((e as Error).message);}
    finally{setBusy("");}
  }
  async function view(id:string){
    setNotice("");setBusy("Loading");
    try{
      const [source,status]=await Promise.all([api("/problems/submissions/"+id+"/source"),api("/problems/submissions/"+id)]);
      setOld(source);setPastResult({status:status.verdict||status.status,results:status.results});
    }catch(e){setNotice((e as Error).message);}
    finally{setBusy("");}
  }
  if(error)return <p role="alert" className="p-8">{error}</p>;
  if(!problem)return <p className="p-8">Loading workspace...</p>;
  return <div className={"studio "+(full?"focus":"")}>
    {!full&&<article>
      <Link className="text-cyan-300" to={contest?"/contests":"/"}>← {contest?"Contests":"All problems"}</Link>
      <h1>{problem.title}</h1>
      <div className="flex flex-wrap gap-4 text-sm text-slate-400"><strong className={"level "+problem.difficulty}>{problem.difficulty}</strong>
        <span className="limit"><Clock3/>{problem.time_limit}s</span><span className="limit"><Cpu/>{problem.memory_limit} MB</span></div>
      <div className="statement"><ReactMarkdown>{problem.description}</ReactMarkdown></div>
      {problem.test_cases.map((tc,i)=><section key={tc.id}>
        <div className="bar"><strong>Example {i+1}</strong>
          <button disabled={!!busy} onClick={()=>{setInput(tc.input_data);setCustom(true);setPanel("Console");setResult(undefined);}}>Use input</button></div>
        <small>INPUT</small><pre>{tc.input_data}</pre><small>EXPECTED OUTPUT</small><pre>{tc.expected_output}</pre>
      </section>)}
    </article>}
    <div className="desk">
      <div className="bar">
        <select aria-label="Language" value={lang} disabled={!!busy} onChange={e=>{setLang(e.target.value);setResult(undefined);setHint("");setLevel(1);setSave("");}}>
          {Object.entries(languages).map(([v,label])=><option key={v} value={v}>{label}</option>)}
        </select>
        <small className="mr-auto">{save || (draft!==undefined?"Local draft":"")}</small>
        <button aria-label={full?"Exit full screen":"Full screen"} onClick={()=>setFull(!full)}>{full?<Minimize2/>:<Maximize2/>}</button>
        <button disabled={!!busy} title="Ctrl or Cmd + Enter" onClick={()=>execute(false)}><Play/> Run</button>
        <button className="primary" disabled={!!busy} title="Ctrl or Cmd + Shift + Enter" onClick={()=>execute(true)}><Send/> {contest?"Submit to contest":"Submit"}</button>
      </div>
      <div className="flex-1 min-h-0"><Editor key={lang} height="100%" language={lang} theme="night-judge" value={code}
        beforeMount={monaco=>{
          if(lang==="typescript") configureTypeScript(monaco);
          monaco.editor.defineTheme("night-judge",{
          base:"vs-dark",inherit:true,rules:[
            {token:"keyword",foreground:"C6A0FF"},{token:"string",foreground:"83DEB7"},
            {token:"number",foreground:"FFC27D"},{token:"comment",foreground:"8591AE",fontStyle:"italic"}
          ],colors:{"editor.background":"#10131F","editor.foreground":"#DFE5F7",
            "editorLineNumber.foreground":"#68718C","editorLineNumber.activeForeground":"#FFBF69",
            "editor.lineHighlightBackground":"#191E30","editor.selectionBackground":"#39325B","editorCursor.foreground":"#FFC477"}
          });
        }}
        onChange={v=>update(v??"")} options={{minimap:{enabled:false},fontSize:14,lineHeight:23,padding:{top:18},scrollBeyondLastLine:false,automaticLayout:true}}/></div>
      <div className="grip" onPointerDown={e=>e.currentTarget.setPointerCapture(e.pointerId)}
        onPointerMove={e=>{if(e.currentTarget.hasPointerCapture(e.pointerId))setHeight(Math.max(130,Math.min(window.innerHeight-e.clientY,window.innerHeight*.58)));}}/>
      {problem.assistance===false&&<p className="text-sm text-amber-300 px-3">Rated contest: the AI coach and discussion are off until the contest ends.</p>}
      <div className="bar tabs">{panels.filter(([name])=>!(contest&&(name==="Interview"||name==="Insights"))&&!(problem.assistance===false&&(name==="Coach"||name==="Discuss"))).map(([name,Icon])=><button key={name} aria-pressed={panel===name} onClick={()=>{setPanel(name);setNotice("");}}><Icon/>{name}</button>)}<small role="status">{busy}</small></div>
      <div className="output" style={{height}}>
        {notice&&<p role="alert">{notice}</p>}
        {panel==="Console"&&<>
          <div className="flex gap-2 mb-3">{["Samples","Custom input"].map((label,i)=><button key={label} disabled={!!busy} aria-pressed={custom===!!i}
            onClick={()=>{setCustom(!!i);setResult(undefined);}}>{label}</button>)}</div>
          {custom&&<textarea disabled={!!busy} aria-label="Custom input" placeholder={problem.signature_schema?.io_version===2?"JSON argument array, e.g. [[2,7,11],9]":"Standard input, one parameter per line"} maxLength={50000} value={input} onChange={e=>setInput(e.target.value)}/>}
          {result?<Results result={result}/>:<p className="text-slate-400">Ctrl / Cmd + Enter to run. Add Shift to submit against all tests.</p>}
        </>}
        {panel==="History"&&<>
          {old&&<section><div className="bar">{old.language}<button onClick={()=>{if(confirm("Replace your "+old.language+" draft with this submission?")){update(old.code,old.language);setLang(old.language);setResult(pastResult);setPanel("Console");setHint("");setLevel(1);}}}>Restore draft</button>
            <button onClick={()=>setOld(undefined)}>Close</button></div><pre>{old.code}</pre>{pastResult&&<Results result={pastResult}/>}</section>}
          {!history.length&&"No submissions yet."}
          {history.map(h=><button className="w-full justify-between mb-2" disabled={!!busy} key={h.id} onClick={()=>view(h.id)}>
            <span>{h.verdict||h.status} · {h.language} {"\u00b7"} {h.version ? "v"+h.version : "Legacy"}</span><small>{new Date(h.created_at+"Z").toLocaleString()}</small></button>)}
        </>}
        {panel==="Coach"&&<>
          <div className="flex gap-2 flex-wrap mb-3">{Object.entries({mentor:"Hint "+level+"/3",review:"Review",debug:"Debug",explain:"Explain",complexity:"Big-O"}).map(([action,label])=>
          <button disabled={!!busy} key={action} onClick={()=>coach(action)}>{label}</button>)}</div>
          {coachError&&<p role="alert" className="text-amber-300">Coach unavailable: {coachError}</p>}
          <ReactMarkdown>{hint||"Ask for a guiding question, a technique, then a concrete next step. Your code is sent to the configured AI provider."}</ReactMarkdown>
        </>}
        {!contest&&<div hidden={panel!=="Interview"}><Interview problem={path.split("/").pop()!} submission={submission} start={()=>setSubmission(undefined)}/></div>}
        {panel==="Insights"&&!contest&&insights&&<>
          <p>{insights.players} {insights.players===1?"player has":"players have"} tried this problem and {insights.solvers} solved it
            {insights.acceptance!=null&&<> · {Math.round(insights.acceptance*100)}% of judged submissions accepted</>}.</p>
          {insights.languages.length>0&&<p className="text-sm">Accepted solutions: {insights.languages.map(l=>l.language+" "+l.solutions).join(" · ")}</p>}
          {!insights.solved&&insights.editorial==null?<p>Solve the problem to unlock the editorial and see how your runtime compares.</p>:<>
            {insights.runtime&&<p>Your fastest {insights.runtime.language} solution takes {insights.runtime.yours_ms} ms on its slowest test.
              The median among {insights.runtime.players} {insights.runtime.language} {insights.runtime.players===1?"player":"players"} is {insights.runtime.median_ms} ms;
              you are faster than {Math.round(insights.runtime.faster_than*100)}% of them.</p>}
            <h3>Editorial</h3>
            {insights.editorial?<ReactMarkdown>{insights.editorial}</ReactMarkdown>:<p>No editorial has been written for this problem yet.</p>}</>}
        </>}
        {panel==="Discuss"&&<>
          <form onSubmit={async e=>{e.preventDefault();setNotice("");setBusy("Posting");try{await api(path+"/comments",{body:message});setMessage("");}catch(e){setNotice((e as Error).message);}finally{setBusy("");}}}>
            <textarea aria-label="Comment" value={message} onChange={e=>setMessage(e.target.value)} maxLength={2000} placeholder="Discuss the approach with other learners"/>
            <button disabled={!message.trim()||!!busy}>Post comment</button></form>
          {comments.map(c=><section key={c.id}><strong>{c.username}</strong><p className="whitespace-pre-wrap">{c.body}</p></section>)}
        </>}
      </div>
    </div>
  </div>;
}

function Results({result}:{result:Result}){
  const rows=result.results||[];
  return <div aria-live="polite"><h3 className={["Accepted","Executed"].includes(result.status)?"text-emerald-300":"text-orange-300"}>
    {result.status} {rows.some(r=>r.status==="Accepted"||r.status==="Wrong Answer")&&" · "+rows.filter(r=>r.status==="Accepted").length+"/"+rows.length+" passed"}</h3>
    {rows.map((row,i)=><details key={i} open={!row.hidden&&row.status!=="Accepted"}>
      <summary>{row.hidden?"Hidden test":row.status==="Compilation Error"?"Build":"Case"} {i+1} · {row.status}
        <small> {row.runtime_ms!=null&&row.runtime_ms+" ms"} {row.memory_kb!=null&&" · "+(row.memory_kb/1024).toFixed(1)+" MiB"}</small></summary>
      {row.hidden?"Test data is private.":<>{row.error&&<pre>{row.error}</pre>}{row.output!==undefined&&<>Output<pre>{row.output}</pre></>}{row.expected!==undefined&&<>Expected<pre>{row.expected}</pre></>}</>}
    </details>)}</div>;
}
