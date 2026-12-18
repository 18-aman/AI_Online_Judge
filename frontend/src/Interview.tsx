import { useEffect, useState } from "react";
import { api } from "./api";
import ReactMarkdown from "react-markdown";

type Report = {text:string; mode:string; kind:"prompt"|"question"|"estimate"; verdict:string; passed:number; total:number};
type Props = {submission?:string; start:()=>void};

export default function Interview({submission,start}:Props) {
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
  useEffect(()=>{
    if(!deadline||report)return;
    const timer=setInterval(()=>setNow(Date.now()),1000);
    return ()=>clearInterval(timer);
  },[deadline,report]);
  const seconds=Math.max(0,Math.ceil((deadline-now)/1000));
  async function send(){
    setBusy(true);setError("");
    try{
      const data=await api("/interview",{submission_id:entry||submission,approach:plan,
        question:question?.text||"",answer,use_ai:ai});
      if(question)setReport(data);
      else{setEntry(submission!);setQuestion(data);}
    }catch(e){setError((e as Error).message);}
    finally{setBusy(false);}
  }
  return <div>
    {!deadline?<><h3>Mock interview</h3>
      <p>Explain your approach, submit a solution, then defend a design choice. The timer is for practice and won't lock your editor.</p>
      <div className="flex gap-2"><select aria-label="Interview duration" value={minutes} onChange={e=>setMinutes(Number(e.target.value))}>
        {[15,30,45,60].map(m=><option key={m} value={m}>{m} min</option>)}</select>
      <button className="primary" onClick={()=>{start();setNow(Date.now());setDeadline(Date.now()+minutes*60000);}}>Start interview</button></div></>:
      <>
      <div className="flex items-center gap-3"><strong className="text-cyan-300">{report?"Round complete":seconds?Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0"):"Overtime"}</strong>
        <button className="ml-auto" disabled={busy} onClick={()=>{setDeadline(0);setPlan("");setAnswer("");setEntry("");setReport(undefined);setQuestion(undefined);setError("");}}>Reset round</button>
      </div>
      {!question?<><label>1. Explain your approach and expected complexity
        <textarea maxLength={4000} value={plan} onChange={e=>setPlan(e.target.value)}/></label>
        <p>2. Submit your code above. Return to Interview when judging finishes.</p></>:
        <><p><strong>Measured by the judge:</strong> {question.verdict} · {question.passed}/{question.total} tests passed</p>
          <p className="text-sm">{question.mode}</p>
          <h3>3. Follow-up</h3><p>{question.text}</p>
          <textarea aria-label="Your answer" disabled={!!report||busy} value={answer} maxLength={4000} onChange={e=>setAnswer(e.target.value)}/></>}
      {report?<><h3>{report.kind==="estimate"?"Estimated reasoning feedback":"Practice prompt"}</h3>
        <p className="text-sm">{report.mode}</p><ReactMarkdown>{report.text}</ReactMarkdown></>:
        <><label className="block mb-2"><input type="checkbox" checked={ai} onChange={e=>setAI(e.target.checked)}/> Use Groq for this round if configured. Sends your submission, verdict and responses.</label>
        <button className="primary" onClick={send} disabled={busy||plan.trim().length<10||(!entry&&!submission)||!!question&&answer.trim().length<10}>
          {busy?"Working...":question?"Get feedback":submission?"Ask follow-up":"Awaiting submission"}</button></>}
      {error&&<p role="alert">{error}</p>}
      </>}
  </div>;
}
