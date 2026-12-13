"use client";

import { useEffect, useState, type ReactNode } from "react";
import { api, ApiError, authorize, API_BASE } from "@/lib/api";

export function Access({children}: {children: ReactNode}) {
  const [state, setState] = useState("checking");
  const [message, setMessage] = useState("");

  async function unlock(token: string) {
    setState("checking");
    authorize(token);
    try {
      const data = await api.access();
      setState(data.protected ? "secure" : "local");
    } catch (err) {
      authorize("");
      const locked = err instanceof ApiError && err.status === 401;
      setMessage(locked ? (token ? "Token rejected. Try again." : "") : "Could not reach the API.");
      setState(locked ? "locked" : "offline");
    }
  }
  useEffect(() => { void unlock(""); }, []);
  if (state === "local") return children;
  if (state === "secure") return <>
    <button className="fixed bottom-4 right-4 z-20 rounded-lg border bg-zinc-900 px-4 py-2 text-xs"
      onClick={() => { authorize(""); setMessage(""); setState("locked"); }}>Lock workspace</button>
    {children}
  </>;
  return <main className="desk grid min-h-screen place-items-center p-6">
    <div className="panel w-full max-w-md">
      <small>AOIE / OPERATOR ACCESS</small>
      <h1>{state === "checking" ? "Connecting..." : state === "locked" ? "Unlock workspace" : "API unavailable"}</h1>
      <p>{API_BASE}</p>
      {message && <p role="alert">{message}</p>}
      {state === "offline" && <button onClick={() => unlock("")}>Retry connection</button>}
      {state === "locked" && <form className="tools" onSubmit={e => {
        e.preventDefault();
        void unlock(String(new FormData(e.currentTarget).get("token") || ""));
      }}>
        <input name="token" type="password" required autoComplete="off" aria-label="Operator token"
          placeholder="Operator token" className="w-full"/>
        <button>Unlock</button>
        <small>Use the token printed by the launcher. Refreshing this page locks it again.</small>
      </form>}
    </div>
  </main>;
}
