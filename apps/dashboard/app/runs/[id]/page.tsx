"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import { useFetch } from "@/lib/useFetch";
import { pct, fmtTime } from "@/lib/format";
import { FsmTimeline } from "@/components/FsmTimeline";
import { RawTrace } from "@/components/RawTrace";
import { EvidenceList } from "@/components/EvidenceList";
import { VerificationTable } from "@/components/VerificationTable";
import { StatusPill } from "@/components/StatusPill";
import { ErrorState, Loading, Card } from "@/components/States";

export default function Detail(){
  const {id}=useParams<{id:string}>();
  const {data:r,loading,error,reload}=useFetch(()=>api.getRun(id),[id]);
  if(loading) return <Loading/>;
  if(error || !r) return <ErrorState message={error || "No result"} onRetry={reload}/>;
  function download(){
    const url=URL.createObjectURL(new Blob([JSON.stringify(r,null,2)],{type:"application/json"}));
    const a=document.createElement("a");
    a.href=url;
    a.download=id+".json";
    a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <section className="desk grid gap-5 min-w-0 grid-cols-1">
    <div className="tools"><Link href="/runs">← Run history</Link><code>{id}</code><button onClick={download}>Export JSON</button></div>
    <div className="panel">
      <small>{r.adapter_name} / {fmtTime(r.started_at)}</small>
      <h1>{r.task_id}</h1>
      <div className="tools">{r.agent_claim.claimed_success?"Agent claimed success":"No success claim"} →
        <StatusPill kind="outcome" value={r.final_outcome.outcome}/>
        {r.final_outcome.failure_class} · {pct(r.final_outcome.confidence)} confidence
      </div>
      <p>{r.error || r.final_outcome.reason}</p>
    </div>
    <Card title="Execution timeline"><FsmTimeline transitions={r.transitions}/></Card>
    {r.rounds.map(round=><Card key={round.round_no} title={"Verification round "+round.round_no+" · "+round.outcome.outcome}>
      <VerificationTable results={round.report.results} verdicts={round.outcome.verdicts}/>
    </Card>)}
    {r.recovery_history.attempts.map(a=><Card key={a.attempt_no} title={a.strategy}>
      {a.executed?"Executed":"Skipped"} · {a.reason} {a.outcome_after}
    </Card>)}
    <Card title="Evidence"><EvidenceList evidence={r.evidence}/></Card>
    <RawTrace events={r.trace.events}/>
  </section>
}
