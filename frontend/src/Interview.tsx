import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import ReactMarkdown from "react-markdown";

type Report = {text:string; mode:string; kind:"prompt"|"question"|"estimate"; verdict:string; passed:number; total:number};
type Saved = {id:string; minutes:number; started_at:string; status:"open"|"complete"; plan:string; answer:string;
  submission_id:string|null; question:Report|null; feedback:{text:string; kind:Report["kind"]; mode:string}|null};
type Props = {problem:string; submission?:string; start:()=>void};

/** A mock-interview round. Saved on the server as it goes, so a reload resumes it. */
export default function Interview({problem,submission,start}:Props) {
  const [round,setRound]=useState<string>();
  const [deadline,setDeadline]=useState(0);
  const [minutes,setMinutes]=useState(30);
  const [now,setNow]=useState(Date.now());
  const [plan,setPlan]=useState("");
  const [answer,setAnswer]=useState("");
  const [ai,setAI]=useState(false);
  const [question,setQuestion]=useState<Report>();
  const [report,setReport]=useState<Report>();
  const [entry,setEntry]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [saved,setSaved]=useState("");
  const loaded=useRef({plan:"",answer:""});

  function restore(data:Saved|null){
    setRound(data?.id);setError("");setSaved("");
    setDeadline(data?Date.parse(data.started_at)+data.minutes*60000:0);
    setPlan(data?.plan??"");setAnswer(data?.answer??"");setEntry(data?.submission_id??"");
    setQuestion(data?.question??undefined);
    setReport(data?.feedback&&data.question?{...data.question,...data.feedback}:undefined);
    loaded.current={plan:data?.plan??"",answer:data?.answer??""};
  }
  useEffect(()=>{
    const controller=new AbortController();
    api("/interview/sessions/current?problem_id="+problem,undefined,controller.signal).then(restore)
      .catch(e=>{if(!controller.signal.aborted)setError((e as Error).message);});
    return ()=>controller.abort();
  },[problem]);
  useEffect(()=>{
    if(!deadline||report)return;
    const timer=setInterval(()=>setNow(Date.now()),1000);
    return ()=>clearInterval(timer);
  },[deadline,report]);
  // Autosave the text being written: the plan before the follow-up, the answer after it.
  useEffect(()=>{
    if(!round||report)return;
    const field=question?"answer":"plan", value=question?answer:plan;
    if(value===loaded.current[field])return;
    const timer=setTimeout(()=>{
      api("/interview/sessions/"+round,{[field]:value},undefined,"PATCH")
        .then(()=>{loaded.current[field]=value;setSaved("Saved");})
        .catch(()=>setSaved("Not saved: check your connection"));
    },800);
    return ()=>clearTimeout(timer);
  },[round,plan,answer,question,report]);

  const seconds=Math.max(0,Math.ceil((deadline-now)/1000));
  async function begin(){
    setBusy(true);setError("");
    try{
      restore(await api("/interview/sessions",{problem_id:problem,minutes}));
      setNow(Date.now());start();
    }catch(e){setError((e as Error).message);}
    finally{setBusy(false);}
  }
  async function reset(){
    setBusy(true);
    try{ if(round)await api("/interview/sessions/"+round+"/reset",{}); restore(null); }
    catch(e){setError((e as Error).message);}
    finally{setBusy(false);}
  }
  async function send(){
    setBusy(true);setError("");
    try{
      const data=await api("/interview",{submission_id:entry||submission,approach:plan,
        question:question?.text||"",answer,use_ai:ai,session_id:round});
      if(question){setReport(data);loaded.current.answer=answer;}
      else{setEntry(submission!);setQuestion(data);loaded.current.plan=plan;}
    }catch(e){setError((e as Error).message);}
    finally{setBusy(false);}
  }
  return <div>
    {!deadline?<><h3>Mock interview</h3>
      <p>Explain your approach, submit a solution, then defend a design choice. The timer is for practice and won't lock your editor. Your round is saved as you go, so you can reload or come back later.</p>
      <div className="flex gap-2"><select aria-label="Interview duration" value={minutes} onChange={e=>setMinutes(Number(e.target.value))}>
        {[15,30,45,60].map(m=><option key={m} value={m}>{m} min</option>)}</select>
      <button className="primary" disabled={busy} onClick={begin}>Start interview</button></div></>:
      <>
      <div className="flex items-center gap-3"><strong className="text-cyan-300">{report?"Round complete":seconds?Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0"):"Overtime"}</strong>
        <small role="status">{saved}</small>
        <button className="ml-auto" disabled={busy} onClick={reset}>Reset round</button>
      </div>
      {!question?<><label>1. Explain your approach and expected complexity
        <textarea maxLength={4000} value={plan} onChange={e=>{setPlan(e.target.value);setSaved("");}}/></label>
        <p>2. Submit your code above. Return to Interview when judging finishes.</p></>:
        <><p><strong>Measured by the judge:</strong> {question.verdict} · {question.passed}/{question.total} tests passed</p>
          <p className="text-sm">{question.mode}</p>
          <h3>3. Follow-up</h3><p>{question.text}</p>
          <textarea aria-label="Your answer" disabled={!!report||busy} value={answer} maxLength={4000} onChange={e=>{setAnswer(e.target.value);setSaved("");}}/></>}
      {report?<><h3>{report.kind==="estimate"?"Estimated reasoning feedback":"Practice prompt"}</h3>
        <p className="text-sm">{report.mode}</p><ReactMarkdown>{report.text}</ReactMarkdown></>:
        <><label className="block mb-2"><input type="checkbox" checked={ai} onChange={e=>setAI(e.target.checked)}/> Use Groq for this round if configured. Sends your submission, verdict and responses.</label>
        <button className="primary" onClick={send} disabled={busy||plan.trim().length<10||(!entry&&!submission)||!!question&&answer.trim().length<10}>
          {busy?"Working...":question?"Get feedback":submission||entry?"Ask follow-up":"Awaiting submission"}</button></>}
      </>}
    {error&&<p role="alert">{error}</p>}
  </div>;
}
