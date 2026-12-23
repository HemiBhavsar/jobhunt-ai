"""LangGraph 5-agent workflow orchestrator with explicit Human-in-the-Loop gate before Agent 5."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, TypedDict

from app.agents.agent1_discovery import run_agent1_discovery
from app.agents.agent2_gap import run_agent2_gap_analysis
from app.agents.agent3_tailor import run_agent3_tailor_resumes
from app.agents.agent4_prefill import run_agent4_prefill
from app.config import Settings
from app.llm.client import GeminiClient
from app.models import CandidateProfile
from app.rag.retriever import HybridRAGService
from app.storage.csv_store import CSVJobStore

logger = logging.getLogger(__name__)


class PipelineState(TypedDict, total=False):
    run_id: str
    max_jobs: int
    use_mock_if_needed: bool
    stop_after_stage: Optional[str]
    target_job_ids: Optional[List[str]]
    agent1_result: Dict[str, Any]
    agent2_result: Dict[str, Any]
    agent3_result: Dict[str, Any]
    agent4_result: Dict[str, Any]
    awaiting_human_approval: bool
    errors: List[str]


def build_and_run_preparation_pipeline(
    *,
    run_id: str,
    profile: CandidateProfile,
    settings: Settings,
    csv_store: CSVJobStore,
    rag: HybridRAGService,
    llm: GeminiClient,
    gap_reports_dir=None,
    tailored_resumes_dir=None,
    prefills_dir=None,
    max_jobs: int = 10,
    use_mock_if_needed: bool = True,
    stop_after_stage: Optional[str] = None,
    target_job_ids: Optional[List[str]] = None,
    event_cb: Optional[Callable[[str, str, str], None]] = None,
) -> PipelineState:
    """
    Execute Agents 1 -> 2 -> 3 -> 4 via LangGraph StateGraph.
    Intentionally pauses at the Human-in-the-Loop Approval Gate BEFORE Agent 5.
    """
    def emit(stage: str, message: str, level: str = "INFO") -> None:
        if event_cb:
            event_cb(stage, message, level)

    def node_agent1(state: PipelineState) -> PipelineState:
        emit("agent1", "Agent 1 starting UK job discovery (all job types)...")
        res = run_agent1_discovery(
            profile=profile,
            settings=settings,
            csv_store=csv_store,
            rag=rag,
            llm=llm,
            max_jobs=state.get("max_jobs", 10),
            use_mock_if_needed=state.get("use_mock_if_needed", True),
            log_cb=lambda m: emit("agent1", m),
        )
        return {"agent1_result": res}

    def node_agent2(state: PipelineState) -> PipelineState:
        emit("agent2", "Agent 2 starting Hybrid RAG gap analysis...")
        res = run_agent2_gap_analysis(
            profile=profile,
            csv_store=csv_store,
            rag=rag,
            llm=llm,
            gap_reports_dir=gap_reports_dir or settings.gap_reports_dir,
            job_ids=state.get("target_job_ids"),
            log_cb=lambda m: emit("agent2", m),
        )
        return {"agent2_result": res}

    def node_agent3(state: PipelineState) -> PipelineState:
        emit("agent3", "Agent 3 tailoring ATS-optimized resumes with claim verification...")
        res = run_agent3_tailor_resumes(
            profile=profile,
            csv_store=csv_store,
            rag=rag,
            llm=llm,
            tailored_dir=tailored_resumes_dir or settings.tailored_resumes_dir,
            job_ids=state.get("target_job_ids"),
            log_cb=lambda m: emit("agent3", m),
        )
        return {"agent3_result": res}

    def node_agent4(state: PipelineState) -> PipelineState:
        emit("agent4", "Agent 4 preparing prefilled forms & cover notes (NO submission)...")
        res = run_agent4_prefill(
            profile=profile,
            settings=settings,
            csv_store=csv_store,
            rag=rag,
            llm=llm,
            prefills_dir=prefills_dir or settings.prefills_dir,
            job_ids=state.get("target_job_ids"),
            log_cb=lambda m: emit("agent4", m),
        )
        return {"agent4_result": res, "awaiting_human_approval": bool(res.get("prepared_count", 0) > 0)}

    initial: PipelineState = {
        "run_id": run_id,
        "max_jobs": max_jobs,
        "use_mock_if_needed": use_mock_if_needed,
        "stop_after_stage": stop_after_stage,
        "target_job_ids": target_job_ids,
        "awaiting_human_approval": False,
        "errors": [],
    }

    # Try compiling & invoking through LangGraph StateGraph (falls back to sequential if unavailable)
    try:
        from langgraph.graph import END, StateGraph

        graph = StateGraph(PipelineState)
        graph.add_node("agent1", node_agent1)
        graph.add_node("agent2", node_agent2)
        graph.add_node("agent3", node_agent3)
        graph.add_node("agent4", node_agent4)

        graph.set_entry_point("agent1")
        if stop_after_stage == "agent1":
            graph.add_edge("agent1", END)
        else:
            graph.add_edge("agent1", "agent2")
            if stop_after_stage == "agent2":
                graph.add_edge("agent2", END)
            else:
                graph.add_edge("agent2", "agent3")
                if stop_after_stage == "agent3":
                    graph.add_edge("agent3", END)
                else:
                    graph.add_edge("agent3", "agent4")
                    graph.add_edge("agent4", END)

        app = graph.compile()
        return app.invoke(initial)
    except Exception as exc:
        logger.info("LangGraph invoke fallback (%s); running sequential pipeline.", exc)
        state = dict(initial)
        state.update(node_agent1(state))  # type: ignore[arg-type]
        if stop_after_stage == "agent1":
            return state  # type: ignore[return-value]
        state.update(node_agent2(state))  # type: ignore[arg-type]
        if stop_after_stage == "agent2":
            return state  # type: ignore[return-value]
        state.update(node_agent3(state))  # type: ignore[arg-type]
        if stop_after_stage == "agent3":
            return state  # type: ignore[return-value]
        state.update(node_agent4(state))  # type: ignore[arg-type]
        return state  # type: ignore[return-value]
