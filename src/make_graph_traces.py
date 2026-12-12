"""Create the trace files of the four paths, the thread demo and the graph diagram (milestone 2).

Run:  python -m src.make_graph_traces     (writes to docs/traces_m2/ and docs/graph.mmd)
Everything runs with the mock decision component: no key, no cost.
"""
from __future__ import annotations

import json
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from .graph import GraphSession, build_graph
from .mocks import FlakyLoader

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "traces_m2"
FULL = "גיל 26, סטודנט, מועסק, הכנסה 4,000"


def main() -> None:
    # path 1: success
    s = GraphSession(build_graph(), "success", OUT / "01_success.jsonl")
    print("01 success:", s.send(FULL)["status"])

    # path 2: missing information. The run stops at interrupt(). The graph object is then REBUILT with the
    # same checkpointer, and the run is resumed from the saved state with the answer to the question.
    saver = InMemorySaver()
    first = GraphSession(build_graph(checkpointer=saver), "missing-info", OUT / "02_missing_info_interrupt_resume.jsonl")
    print("02 first run:", first.send("גיל 26, סטודנט")["status"], "| paused before:", first.next_nodes())
    resumed = GraphSession(build_graph(checkpointer=saver), "missing-info", first.trace_path)
    resumed.events = first.events  # one trace file for the whole story
    print("02 resume 1:", resumed.resume("4000")["status"])
    print("02 resume 2:", resumed.resume("כן")["status"])

    # path 3: transient failure, recovered after retries, and a failure that never recovers
    ok = GraphSession(build_graph(loader=FlakyLoader(failures=2)), "flaky-ok", OUT / "03a_transient_failure_recovered.jsonl")
    print("03a recovered:", ok.send(FULL)["status"], "| attempts:", ok.values()["tool_log"][0]["attempts"])
    bad = GraphSession(build_graph(loader=FlakyLoader(failures=None)), "flaky-stop", OUT / "03b_transient_failure_controlled_stop.jsonl")
    print("03b controlled stop:", bad.send(FULL)["reason"])

    # path 4: step budget exhausted
    tight = GraphSession(build_graph(max_steps=3), "budget", OUT / "04_step_budget_exhausted.jsonl")
    print("04 budget:", tight.send(FULL)["reason"])

    # two separate threads on the same graph and the same checkpointer
    app = build_graph()
    a, b = GraphSession(app, "thread-a"), GraphSession(app, "thread-b")
    a.send("גיל 40, לא סטודנט, מועסק, הכנסה 9,000")
    b.send("גיל 26, סטודנט")
    b.resume("4000")
    summary = {
        name: {"profile": sess.values().get("profile"), "eligible_ids": sess.values().get("eligible_ids"),
               "next": list(sess.next_nodes()), "messages": len(sess.values().get("messages", []))}
        for name, sess in (("thread-a", a), ("thread-b", b))
    }
    (OUT / "05_two_threads.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("05 threads:", json.dumps(summary, ensure_ascii=False))

    (ROOT / "docs" / "graph.mmd").write_text(build_graph().get_graph().draw_mermaid(), encoding="utf-8")
    print("graph diagram written to docs/graph.mmd")


if __name__ == "__main__":
    main()
