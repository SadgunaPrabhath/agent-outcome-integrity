"use client";
import Link from "next/link";
import { api } from "@/lib/api";
import { useFetch } from "@/lib/useFetch";
import { pct } from "@/lib/format";
import { TriggerRun } from "@/components/TriggerRun";
import { ErrorState, Loading } from "@/components/States";
import { StatusPill } from "@/components/StatusPill";

export default function Overview(){
  const {data,loading,error,reload}=useFetch(async()=>{
    const [metrics,runs]=await Promise.all([api.metrics(),api.listRuns(36)]);
    return {metrics,runs};
  },[]);
  const m=data?.metrics;
  return <section className="desk">
    <div className="tools justify-between">
      <div><small>WORKSPACE / ALL AGENTS</small><h1>Outcome monitor</h1></div>
      <button onClick={reload}>Refresh ↻</button>
    </div>
    {loading?<Loading/>:error?<ErrorState message={error} onRetry={reload}/>:m?.total_runs?
      <>
      <div className="grid gap-4 lg:grid-cols-[1.6fr_1fr] mb-4">
        <div className="panel">
          <small>SUCCESS RATES / {m.total_runs} RUNS</small>
          {[["Agent claim",m.apparent_success_rate],["Independently verified",m.verified_success_rate]].map(([name,value],i)=>
            <div className="mt-5" key={name}>
              <div className="flex items-center justify-between">{name}<strong className="text-2xl">{pct(Number(value))}</strong></div>
              <div className="track"><div style={{width:Number(value)*100+"%",background:i?"#56dfbb":"#8faafe"}}/></div>
            </div>)}
        </div>
        <div className="panel highlight">
          <small>FALSE COMPLETIONS</small>
          <div className="text-5xl tracking-tight font-semibold mt-5 mb-3 text-rose-300">{pct(m.false_completion_rate)}</div>
          <p>Share of success claims that failed verification or stayed unresolved.</p>
          <Link href="/runs">Investigate runs →</Link>
        </div>
      </div>
      <div className="panel mb-5">
        <div className="flex flex-wrap justify-between gap-2"><strong>Recent outcomes</strong><small>Last {data?.runs.length} · newest on right</small></div>
        <div className="strip">{data?.runs.slice().reverse().map(r=><Link key={r.run_id} href={"/runs/"+r.run_id} data-state={r.final_outcome} aria-label={r.task_id+" "+r.final_outcome} title={r.task_id+" / "+r.scenario+" / "+r.final_outcome}/>)}</div>
        <div className="flex flex-wrap gap-4">{Object.entries(m.outcome_counts??{}).map(([k,v])=><span key={k}><StatusPill value={k} kind="outcome"/> {v}</span>)} <span className="ml-auto">{m.recovered_runs} recovered · all runs</span></div>
      </div>
      </>:<div className="panel mb-5">
        <h2 className="text-xl">Did the write actually persist?</h2>
        <p>Try profile_name with fail_backend_write. Compare the success banner against the stored record.</p>
        <Link href="/benchmarks">Or start with the reference benchmark →</Link>
      </div>}
    <TriggerRun onDone={reload}/>
  </section>
}
