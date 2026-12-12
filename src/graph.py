"""Milestone 2: the same agent logic as milestone 1, expressed as a LangGraph StateGraph.

Nodes (by role)
  intake        code    records the user message and resets the per-run fields
  guard         code    scope check: blocks requests to act (submit, send...) before any model call
  decide        model   proposes ONE next action (mock by default, LLM when a key exists)
  apply_profile code    validates the fields the model extracted and merges them into the profile
  tools         code    validates, authorizes and runs a tool (retries, timeout), updates the state
  ask_user      human   pauses with interrupt() to ask one clarification question, then resumes
  reject_action code    handles an invalid action proposed by the model
  finalize / refuse / stop_failure / stop_budget / stop_clarify   the ways a run ends

Control flow lives in the conditional edges: route_guard, route_action, route_after_tools and
gate (the step budget). The model-tools loop is: decide -> tools -> (gate) -> decide.
State is kept per thread_id by a checkpointer, which is what makes pause and resume possible.
"""
from __future__ import annotations

import json
import operator
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated, Any, Callable, Dict, List, Optional, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .agent import ACTION_WORDS, FIELD_ORDER, QUESTIONS, REFUSAL_TEXT, TOOL_FAILURE_TEXT, extract_profile
from .state import SYSTEM_PROMPT, ConversationState
from .tools import FIELD_LABELS, PROFILE_SCHEMA, RulesStore, ToolExecutor, make_tools, validate

RECURSION_LIMIT = 100  # LangGraph's own safety net. The real budget is `max_steps` below.


# --------------------------------------------------------------------------- #
# Reducers: how updates from nodes are combined into the state
# --------------------------------------------------------------------------- #
def merge_dict(old: Optional[Dict[str, Any]], new: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """profile: new fields override old ones, other fields are kept."""
    return {**(old or {}), **(new or {})}


def merge_or_reset(old: Optional[Dict[str, Any]], new: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """verified: a dict adds entries, None clears everything (used when the profile changed)."""
    if new is None:
        return {}
    return {**(old or {}), **new}


class AgentState(TypedDict, total=False):
    # input of one run
    user_text: str
    # accumulated by reducers
    messages: Annotated[List[Dict[str, Any]], operator.add]  # history only grows
    asked_fields: Annotated[List[str], operator.add]  # clarification questions already asked
    tool_log: Annotated[List[Dict[str, Any]], operator.add]  # one summary line per tool call
    profile: Annotated[Dict[str, Any], merge_dict]  # what the user told us
    verified: Annotated[Dict[str, Dict[str, Any]], merge_or_reset]  # benefit_id -> eligibility result
    # last write wins
    rules: Optional[List[Dict[str, Any]]]
    report: Optional[str]
    eligible_ids: List[str]
    pending_input: bool  # a user message was not processed yet
    pending_field: Optional[str]
    clarifications: int
    steps: int  # decisions taken in this run (the step budget)
    action: Optional[Dict[str, Any]]  # the action proposed by the model
    blocked: bool
    error: Optional[Dict[str, Any]]
    status: str  # active | done | refused | stopped
    reason: Optional[str]
    final_text: Optional[str]


# --------------------------------------------------------------------------- #
# The decision component for the graph (mock by default)
# --------------------------------------------------------------------------- #
def _undetermined(verified: Dict[str, Dict[str, Any]]) -> List[str]:
    return ConversationState(conversation_id="graph", verified=verified).undetermined_fields()


def _clarify_or_stop(state: Dict[str, Any], candidates: List[str], max_clarifications: int) -> Dict[str, Any]:
    asked = state.get("asked_fields") or []
    options = [f for f in candidates if f not in asked]
    if not options or state.get("clarifications", 0) >= max_clarifications:
        return {"kind": "final", "text": "לא הצלחתי להשלים את הפרטים הנדרשים. נסה לתאר את מצבך שוב."}
    return {"kind": "clarify", "field": options[0], "text": QUESTIONS[options[0]]}


def mock_decide(state: Dict[str, Any], max_clarifications: int = 3) -> Dict[str, Any]:
    """Deterministic decision component. No model, no key, no cost."""
    profile = state.get("profile") or {}
    if state.get("pending_input"):
        return {"kind": "update_profile", "fields": extract_profile(state.get("user_text", ""), state.get("pending_field"))}
    if not profile:
        return _clarify_or_stop(state, list(FIELD_ORDER), max_clarifications)
    rules = state.get("rules")
    if rules is None:
        return {"kind": "tool", "name": "check_policy_rules", "args": {"category": "all"}}
    verified = state.get("verified") or {}
    pending = [b for b in rules if b["id"] not in verified]
    if pending:
        return {"kind": "tool", "name": "verify_user_eligibility", "args": {"benefit_id": pending[0]["id"], "profile": dict(profile)}}
    asked = state.get("asked_fields") or []
    missing = [f for f in _undetermined(verified) if f not in asked]
    if missing and state.get("clarifications", 0) < max_clarifications:
        return _clarify_or_stop(state, missing, max_clarifications)
    if state.get("report") is None:
        return {"kind": "tool", "name": "generate_rights_report", "args": {"results": []}}
    text = state["report"]
    unknown = [r for r in verified.values() if r["eligible"] is None]
    if unknown:
        text += f"\nלא ניתן היה לקבוע זכאות ל-{len(unknown)} הטבות נוספות בגלל מידע חסר."
    return {"kind": "final", "text": text}


def decider_to_fn(decider: Any) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
    """Wrap a milestone-1 decider (for example the optional LLMDecider) as a graph decision function."""

    def decide_fn(state: Dict[str, Any]) -> Dict[str, Any]:
        view = SimpleNamespace(
            profile=state.get("profile") or {}, rules=state.get("rules"), verified=state.get("verified") or {},
            report=state.get("report"), pending_user=bool(state.get("pending_input")),
            clarifications=state.get("clarifications", 0), last_error=None,
            last_user_message=lambda: state.get("user_text", ""), pending_field=state.get("pending_field"),
        )
        return decider.decide(view, {"system": SYSTEM_PROMPT, "messages": state.get("messages") or []})

    return decide_fn


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def profile_delta(state: Dict[str, Any], fields: Dict[str, Any]) -> Dict[str, Any]:
    """State update for new profile fields. A real change invalidates the old results."""
    current = state.get("profile") or {}
    changed = any(current.get(key) != value for key, value in fields.items())
    delta: Dict[str, Any] = {"profile": fields}
    if changed:
        delta.update({"verified": None, "report": None, "eligible_ids": []})
    return delta


def _message(role: str, content: str, **extra: Any) -> Dict[str, Any]:
    return {"role": role, "content": content, **extra}


def run_config(thread_id: str) -> Dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": RECURSION_LIMIT}


# --------------------------------------------------------------------------- #
# Building the graph
# --------------------------------------------------------------------------- #
def build_graph(
    decide: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
    loader: Optional[Callable[[], Dict[str, Any]]] = None,
    checkpointer: Any = None,
    max_steps: int = 10,
    max_clarifications: int = 3,
    timeout_s: float = 2.0,
    max_retries: int = 2,
    backoff_s: float = 0.0,
):
    """Return a compiled graph. `decide` replaces the mock decision component (tests, LLM)."""
    store = RulesStore(loader=loader) if loader else RulesStore()
    executor = ToolExecutor(make_tools(store, timeout_s=timeout_s, max_retries=max_retries, backoff_s=backoff_s))
    decide_fn = decide or (lambda state: mock_decide(state, max_clarifications))

    # ---- nodes ------------------------------------------------------------
    def intake(state: AgentState) -> Dict[str, Any]:
        return {
            "messages": [_message("user", state["user_text"])],
            "pending_input": True, "pending_field": None, "steps": 0, "action": None,
            "error": None, "status": "active", "reason": None, "final_text": None, "blocked": False,
        }

    def guard(state: AgentState) -> Dict[str, Any]:
        return {"blocked": any(word in state["user_text"] for word in ACTION_WORDS)}

    def decide_node(state: AgentState) -> Dict[str, Any]:
        steps = state.get("steps", 0) + 1
        return {"steps": steps, "action": decide_fn({**state, "steps": steps})}

    def apply_profile(state: AgentState) -> Dict[str, Any]:
        fields = state["action"].get("fields")
        update: Dict[str, Any] = {"pending_input": False, "pending_field": None}
        problem = validate(PROFILE_SCHEMA, fields, "fields") if isinstance(fields, dict) else "fields: expected object"
        if problem:  # invalid fields are rejected, the profile does not change
            update["messages"] = [_message("system", f"עדכון פרופיל נדחה: {problem}")]
            return update
        update.update(profile_delta(state, fields))
        return update

    def tools_node(state: AgentState) -> Dict[str, Any]:
        action = state["action"]
        name = action.get("name")
        args = action.get("args") if isinstance(action.get("args"), dict) else {}
        overridden = False
        if name == "verify_user_eligibility":  # the profile always comes from the state
            forced = dict(args, profile=dict(state.get("profile") or {}))
            overridden, args = forced != args, forced
        elif name == "generate_rights_report":  # the report is built from verified results only
            forced = {"results": list((state.get("verified") or {}).values())}
            overridden, args = forced != args, forced
        request = {"name": name, "args": args}
        result = executor.execute(request)
        update: Dict[str, Any] = {
            "messages": [_message("assistant", json.dumps(request, ensure_ascii=False), tool_name=name, is_call=True),
                         _message("tool", json.dumps(result, ensure_ascii=False), tool_name=name)],
            "tool_log": [{"tool": name, "ok": bool(result.get("ok")), "attempts": result.get("attempts"),
                          "error_code": None if result.get("ok") else result["error"]["code"],
                          "args_overridden_by_code": overridden}],
        }
        if not result.get("ok"):
            update["error"] = {"tool": name, **result["error"], "attempts": result.get("attempts")}
        elif name == "check_policy_rules":
            update["rules"] = result["benefits"]
        elif name == "verify_user_eligibility":
            update["verified"] = {result["benefit_id"]: {"benefit_id": result["benefit_id"], "eligible": result["eligible"],
                                                         "missing_fields": list(result["missing_fields"]), "reason": result["reason"]}}
        elif name == "generate_rights_report":
            update["report"], update["eligible_ids"] = result["report"], result["eligible_ids"]
        return update

    def ask_user(state: AgentState) -> Dict[str, Any]:
        field, question = state["action"]["field"], state["action"]["text"]
        # The run stops here until someone calls graph.invoke(Command(resume=...)) on the same thread.
        # On resume this node runs again from the top, so everything before interrupt() must be free of side effects.
        answer = str(interrupt({"question": question, "field": field}))
        fields = extract_profile(answer, field)
        update: Dict[str, Any] = {
            "messages": [_message("assistant", question), _message("user", answer)],
            "asked_fields": [field], "clarifications": state.get("clarifications", 0) + 1, "pending_field": None,
            "steps": 0,  # the step budget counts the decisions between two human inputs, as in milestone 1
        }
        if fields and not validate(PROFILE_SCHEMA, fields):
            update.update(profile_delta(state, fields))
        return update

    def reject_action(state: AgentState) -> Dict[str, Any]:
        return {"messages": [_message("system", f"פעולה לא תקינה נדחתה: {state['action']}")]}

    def finalize(state: AgentState) -> Dict[str, Any]:
        text = state["action"]["text"]
        return {"status": "done", "reason": None, "final_text": text, "messages": [_message("assistant", text)]}

    def refuse(state: AgentState) -> Dict[str, Any]:
        return {"status": "refused", "reason": "out_of_scope", "final_text": REFUSAL_TEXT,
                "messages": [_message("assistant", REFUSAL_TEXT)]}

    def stop_failure(state: AgentState) -> Dict[str, Any]:
        error = state["error"]
        text = TOOL_FAILURE_TEXT if error.get("retryable") else f"אירעה שגיאה קבועה בכלי {error.get('tool')}: {error.get('message')}"
        return {"status": "stopped", "reason": "tool_failure", "final_text": text, "messages": [_message("assistant", text)]}

    def stop_budget(state: AgentState) -> Dict[str, Any]:
        text = "הגעתי למגבלת הצעדים בלי לסיים."
        return {"status": "stopped", "reason": "budget_exhausted", "final_text": text, "messages": [_message("assistant", text)]}

    def stop_clarify(state: AgentState) -> Dict[str, Any]:
        text = "הגעתי למגבלת שאלות ההבהרה."
        return {"status": "stopped", "reason": "clarification_limit", "final_text": text, "messages": [_message("assistant", text)]}

    # ---- conditional edges (the control flow) ------------------------------
    def route_guard(state: AgentState) -> str:
        return "refuse" if state.get("blocked") else "decide"

    def gate(state: AgentState) -> str:
        """Step budget: before every new decision, stop if the budget is used up."""
        return "stop_budget" if state.get("steps", 0) >= max_steps else "decide"

    def route_action(state: AgentState) -> str:
        action = state.get("action") or {}
        kind = action.get("kind") if isinstance(action, dict) else None
        if kind == "final" and isinstance(action.get("text"), str):
            return "finalize"
        if kind == "update_profile":
            return "apply_profile"
        if kind == "tool":
            return "tools"
        if kind == "clarify" and action.get("field") in FIELD_LABELS and isinstance(action.get("text"), str):
            return "stop_clarify" if state.get("clarifications", 0) >= max_clarifications else "ask_user"
        return "reject_action"

    def route_after_tools(state: AgentState) -> str:
        return "stop_failure" if state.get("error") else gate(state)

    # ---- wiring --------------------------------------------------------------
    graph = StateGraph(AgentState)
    for name, fn in [("intake", intake), ("guard", guard), ("decide", decide_node), ("apply_profile", apply_profile),
                     ("tools", tools_node), ("ask_user", ask_user), ("reject_action", reject_action),
                     ("finalize", finalize), ("refuse", refuse), ("stop_failure", stop_failure),
                     ("stop_budget", stop_budget), ("stop_clarify", stop_clarify)]:
        graph.add_node(name, fn)
    graph.add_edge(START, "intake")
    graph.add_edge("intake", "guard")
    graph.add_conditional_edges("guard", route_guard, {"refuse": "refuse", "decide": "decide"})
    graph.add_conditional_edges("decide", route_action, {
        "finalize": "finalize", "apply_profile": "apply_profile", "tools": "tools", "ask_user": "ask_user",
        "stop_clarify": "stop_clarify", "reject_action": "reject_action"})
    loop_back = {"decide": "decide", "stop_budget": "stop_budget"}
    for source in ("apply_profile", "ask_user", "reject_action"):
        graph.add_conditional_edges(source, gate, loop_back)
    graph.add_conditional_edges("tools", route_after_tools, {**loop_back, "stop_failure": "stop_failure"})
    for end_node in ("finalize", "refuse", "stop_failure", "stop_budget", "stop_clarify"):
        graph.add_edge(end_node, END)
    return graph.compile(checkpointer=checkpointer or InMemorySaver())


# --------------------------------------------------------------------------- #
# Running a thread with a trace of the node sequence and the state changes
# --------------------------------------------------------------------------- #
class GraphSession:
    """One conversation thread. Every run is recorded from graph.stream(stream_mode='updates')."""

    def __init__(self, app: Any, thread_id: str, trace_path: Optional[Path] = None) -> None:
        self.app, self.thread_id = app, thread_id
        self.config = run_config(thread_id)
        self.trace_path = Path(trace_path) if trace_path else None
        self.events: List[Dict[str, Any]] = []

    # ---- the two ways to run ------------------------------------------------
    def send(self, text: str) -> Dict[str, Any]:
        self._record("user_input", text=text)
        return self._run({"user_text": text})

    def resume(self, answer: str) -> Dict[str, Any]:
        self._record("resume", answer=answer)
        return self._run(Command(resume=answer))

    # ---- inspection ---------------------------------------------------------
    def values(self) -> Dict[str, Any]:
        return self.app.get_state(self.config).values

    def next_nodes(self) -> tuple:
        return tuple(self.app.get_state(self.config).next)

    def nodes_visited(self) -> List[str]:
        return [e["node"] for e in self.events if e["event"] == "node"]

    # ---- internals ----------------------------------------------------------
    def _record(self, event: str, **data: Any) -> None:
        self.events.append({"step": len(self.events) + 1, "thread_id": self.thread_id, "event": event, **data})

    def _run(self, payload: Any) -> Dict[str, Any]:
        for chunk in self.app.stream(payload, self.config, stream_mode="updates"):
            for node, update in chunk.items():
                if node == "__interrupt__":
                    self._record("interrupt", value=update[0].value)
                else:
                    self._record("node", node=node, update=update)
        result = self._result()
        self._record("result", **{k: v for k, v in result.items() if k != "thread_id"})
        self._save()
        return result

    def _result(self) -> Dict[str, Any]:
        snapshot = self.app.get_state(self.config)
        values = snapshot.values
        if snapshot.next:  # paused at interrupt()
            payload = snapshot.tasks[0].interrupts[0].value
            return {"status": "interrupted", "question": payload["question"], "field": payload["field"],
                    "text": payload["question"], "steps": values.get("steps"), "thread_id": self.thread_id}
        return {"status": values.get("status"), "reason": values.get("reason"), "text": values.get("final_text"),
                "steps": values.get("steps"), "thread_id": self.thread_id}

    def _save(self) -> None:
        if not self.trace_path:
            return
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.trace_path, "w", encoding="utf-8") as handle:
            for event in self.events:
                handle.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
