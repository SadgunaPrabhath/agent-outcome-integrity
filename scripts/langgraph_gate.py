"""LangGraph example with independent SQLite read-back after an agent claim."""

from __future__ import annotations

import sqlite3
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from engine.gate import Batch, Observation, evaluate


class State(TypedDict, total=False):
    claimed: bool
    outcome: str
    route: str


def build(db: sqlite3.Connection):
    def inspect(state: State) -> State:
        # Keep task definition and database handle outside agent-controlled state.
        try:
            rows = db.execute("SELECT status FROM orders WHERE id=?", (42,)).fetchmany(2)
            status = "PASS" if rows == [("shipped",)] else "FAIL"
        except sqlite3.Error:
            status = "INCONCLUSIVE"
        batch = Batch(
            checks=["shipped"],
            observations=[Observation(check="shipped", source="database", status=status, age_ms=0)],
        )
        return {"outcome": evaluate(batch)["outcome"]}

    builder = StateGraph(State)
    builder.add_node("verify", inspect)
    builder.add_node("accept", lambda state: {"route": "accepted"})
    builder.add_node("review", lambda state: {"route": "manual_review"})
    builder.add_edge(START, "verify")
    builder.add_conditional_edges(
        "verify", lambda state: "accept" if state["outcome"] == "VERIFIED" else "review"
    )
    builder.add_edge("accept", END)
    builder.add_edge("review", END)
    return builder.compile()


if __name__ == "__main__":
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, status TEXT)")
        graph = build(db)
        for value, expected in [("pending", "manual_review"), ("shipped", "accepted")]:
            db.execute("INSERT OR REPLACE INTO orders VALUES (42, ?)", (value,))
            db.commit()
            result = graph.invoke({"claimed": True})
            assert result["route"] == expected
            print(value, result)
