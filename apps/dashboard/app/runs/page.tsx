"use client";
import { useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { useFetch } from "@/lib/useFetch";
import { fmtTime } from "@/lib/format";
import { StatusPill } from "@/components/StatusPill";
import { ErrorState, Loading } from "@/components/States";

export default function Runs() {
  const [q, search] = useState("");
  const [outcome, filter] = useState("");
  const [flagged, flag] = useState(false);
  const [offset, page] = useState(0);
  const params = new URLSearchParams({q, outcome, flagged:String(flagged), offset:String(offset), limit:"20"});
  const {data,loading,error,reload} = useFetch(()=>api.search(params),[params.toString()]);
  return <section className="desk">
    <h1>Run history</h1>
    <div className="tools">
      <input aria-label="Search runs" maxLength={128} placeholder="Task, scenario or run ID" value={q} onChange={e=>{search(e.target.value);page(0)}}/>
      <select aria-label="Outcome" value={outcome} onChange={e=>{filter(e.target.value);page(0)}}>
        <option value="">All outcomes</option>
        {["VERIFIED","FAILED","PARTIAL","UNKNOWN"].map(o=><option key={o}>{o}</option>)}
      </select>
      <label><input type="checkbox" checked={flagged} onChange={e=>{flag(e.target.checked);page(0)}}/> False completions only</label>
      <button onClick={reload}>Refresh</button>
    </div>
    {loading ? <Loading/> : error ? <ErrorState message={error} onRetry={reload}/> : data && <>
      <div className="panel">
        {!data.runs.length && <p>No matching runs. Change the filters or start a task from Overview.</p>}
        {data.runs.map(r=><Link key={r.run_id} href={"/runs/"+r.run_id} className="record">
          <span><strong>{r.task_id}</strong><small>{r.run_id}</small></span>
          <span>{r.scenario}<small>{fmtTime(r.started_at)}</small></span>
          <span>{r.false_completion ? "False completion" : r.recovered ? "Recovered" : r.agent_claimed_success ? "Claimed success" : "No success claim"}</span>
          <StatusPill kind="outcome" value={r.final_outcome}/>
        </Link>)}
      </div>
      <div className="tools">{data.total} results · Page {1+offset/20}
        <button disabled={!offset} onClick={()=>page(offset-20)}>Previous</button>
        <button disabled={offset+20>=data.total} onClick={()=>page(offset+20)}>Next</button>
      </div>
    </>}
  </section>
}
