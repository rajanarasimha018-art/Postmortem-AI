import importlib
import os
import streamlit as st
from dotenv import load_dotenv

import agent

importlib.reload(agent)
from agent import diagnose_stateless, diagnose_with_hindsight, save_postmortem

load_dotenv()

st.set_page_config(
    page_title="PostMortem AI",
    page_icon="🚨",
    layout="wide",
)

SAMPLE_LOGS = {
    "payments-api — Redis OOM": (
        "2026-12-20T14:22:11Z ERROR [payments-api] POST /v1/charges 500 Internal Server Error\n"
        "redis.exceptions.ResponseError: OOM command not allowed when used memory > 'maxmemory'\n"
        "at IdempotencyStore.save(idempotency.py:84) -> redis_client.set(f'idempotency:{key}', payload)"
    ),
    "auth-service — Postgres Too Many Clients": (
        "2026-12-20T09:04:33Z CRITICAL [auth-service] Login endpoint failing across 24 pods\n"
        "psycopg2.OperationalError: FATAL: remaining connection slots are reserved for non-replication superuser connections\n"
        "SQLAlchemy QueuePool timeout connecting to rds-auth-primary.internal:5432"
    ),
    "order-worker — Kafka Rebalance Storm": (
        "2026-12-20T11:45:02Z WARN [order-worker] ConsumerCoordinator: Revoking previously assigned partitions [orders-0..orders-11]\n"
        "org.apache.kafka.clients.consumer.CommitFailedException: Commit cannot be completed since the group has already rebalanced "
        "and assigned the partitions to another member. max.poll.interval.ms (300000) exceeded."
    ),
    "checkout-gateway — AWS ALB 502 Bad Gateway": (
        "2026-12-20T16:12:08Z ALERT [checkout-gateway] Spike in HTTP 502 Bad Gateway from AWS ALB\n"
        "ALB Access Log: elb_status_code=502 target_status_code=- error_reason=TargetClosedConnection\n"
        "checkout-gateway app logs show 0 unhandled exceptions and healthy CPU/memory."
    ),
    "search-indexer — Elasticsearch Read-Only Watermark": (
        "2026-12-20T13:30:49Z ERROR [search-indexer] Bulk catalog indexing failed\n"
        "elasticsearch.exceptions.AuthorizationException: AuthorizationException(403, 'cluster_block_exception', "
        "'index [products-v4] blocked by: [FORBIDDEN/12/index read-only / allow delete (api)]')"
    ),
    "notification-svc — HTTP 429 Retry Storm": (
        "2026-12-20T17:05:19Z ERROR [notification-svc] OTP & campaign queue backlog 10x normal\n"
        "httpx.HTTPStatusError: Client error '429 Too Many Requests' for url 'https://api.mailprovider.example/v3/send'\n"
        "Worker threads 100% saturated retrying failed requests."
    ),
    "Custom Error Log": "",
}


def _check_env_status() -> list[str]:
    load_dotenv(override=True)
    missing = []
    hs_key = os.getenv("HINDSIGHT_API_KEY", "")
    groq_key = os.getenv("GROQ_API_KEY", "")
    if not hs_key or hs_key == "your_hindsight_api_key_here":
        missing.append("HINDSIGHT_API_KEY")
    if not groq_key or groq_key == "your_groq_api_key_here":
        missing.append("GROQ_API_KEY")
    return missing


st.markdown(
    """
    <style>
    [data-testid="stVerticalBlockBorderWrapper"] {
        overflow: hidden;
        overflow-x: auto;
    }
    [data-testid="stMarkdownContainer"] {
        overflow-wrap: anywhere;
        word-break: break-word;
    }
    [data-testid="stMarkdownContainer"] pre,
    [data-testid="stMarkdownContainer"] pre code {
        white-space: pre-wrap !important;
        word-break: break-word !important;
        font-size: 0.85rem !important;
        max-width: 100%;
        overflow-x: auto;
        display: block;
    }
    [data-testid="stMarkdownContainer"] table {
        max-width: 100%;
        overflow-x: auto;
        display: block;
    }
    [data-testid="stVerticalBlockBorderWrapper"]:has(.card-stateless) {
        border-left: 4px solid #ef4444 !important;
    }
    [data-testid="stVerticalBlockBorderWrapper"]:has(.card-hindsight) {
        border-left: 4px solid #10b981 !important;
    }
    [data-testid="stVerticalBlockBorderWrapper"]:has(.card-stateless) h3,
    [data-testid="stVerticalBlockBorderWrapper"]:has(.card-hindsight) h3 {
        font-size: 1.05rem !important;
        margin-top: 0.65rem !important;
        margin-bottom: 0.35rem !important;
    }
    .sre-hero {
        padding: 0.25rem 0 0.75rem 0;
    }
    .sre-hero h1 {
        margin: 0;
        font-size: 2.1rem;
        font-weight: 700;
        letter-spacing: -0.02em;
    }
    .sre-hero-accent {
        height: 3px;
        width: 140px;
        margin: 0.45rem 0 0.55rem 0;
        border-radius: 999px;
        background: linear-gradient(90deg, #10b981 0%, #3b82f6 60%, transparent 100%);
    }
    .sre-hero p {
        margin: 0;
        color: #94a3b8;
        font-size: 0.98rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    """
    <div class="sre-hero">
        <h1>🚨 PostMortem AI</h1>
        <div class="sre-hero-accent"></div>
        <p>Incident Response Agent with Persistent Hindsight Memory</p>
    </div>
    """,
    unsafe_allow_html=True,
)

bank_id_display = os.getenv("HINDSIGHT_BANK_ID", "postmortem.ai")
groq_model_display = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

kpi_col1, kpi_col2 = st.columns(2, gap="medium")
with kpi_col1:
    with st.container(border=True):
        st.metric("Memory Bank", bank_id_display)
with kpi_col2:
    with st.container(border=True):
        recalled_metric_placeholder = st.empty()
        recalled_metric_placeholder.metric("Memories Recalled", st.session_state.get("recalled_count", 0))

with st.sidebar:
    st.subheader("Configuration")
    st.text(f"Bank ID: {bank_id_display}")
    st.text(f"Groq Model: {groq_model_display}")
    missing_keys = _check_env_status()
    if missing_keys:
        st.warning(f"Set {', '.join(missing_keys)} in `.env` before running.")
    else:
        st.success("API keys loaded from `.env`")

tab_diagnose, tab_teach = st.tabs(["Diagnose: Before vs After", "Teach Agent: Log Post-Mortem"])

with tab_diagnose:
    selected_sample = st.selectbox(
        "Select a sample production error log (or choose Custom Error Log):",
        options=list(SAMPLE_LOGS.keys()),
    )

    error_log_input = st.text_area(
        "Production Error Log",
        value=SAMPLE_LOGS[selected_sample],
        height=140,
        placeholder="Paste production stack trace, error log, or alert payload...",
    )

    run_clicked = st.button("Run Diagnosis", type="primary", use_container_width=False)

    if run_clicked:
        if not error_log_input.strip():
            st.warning("Please enter or select a production error log first.")
        else:
            col_left, col_right = st.columns(2, gap="medium")

            with col_left:
                with st.container(border=True):
                    st.markdown('<span class="card-stateless"></span>', unsafe_allow_html=True)
                    st.subheader("Before: Stateless LLM (No Memory)")
                    st.error("Generic LLM • No past incident context")
                    with st.spinner("Querying Groq without memory..."):
                        try:
                            stateless_out = diagnose_stateless(error_log_input)
                            st.markdown(stateless_out)
                        except Exception as exc:
                            st.error(f"Stateless diagnosis failed: {exc}")

            recalled_memories = []
            reflection = ""
            with col_right:
                with st.container(border=True):
                    st.markdown('<span class="card-hindsight"></span>', unsafe_allow_html=True)
                    st.subheader("After: Hindsight Memory Agent")
                    st.success("Grounded in Hindsight Memory • Avoids failed fixes")
                    with st.spinner("Recalling & reflecting via Hindsight + Groq..."):
                        try:
                            hindsight_out, recalled_memories, reflection = diagnose_with_hindsight(error_log_input)
                            st.session_state["recalled_count"] = len(recalled_memories)
                            recalled_metric_placeholder.metric("Memories Recalled", len(recalled_memories))
                            st.markdown(hindsight_out)
                        except Exception as exc:
                            st.error(f"Hindsight diagnosis failed: {exc}")

            with st.expander("Inspect Live Recalled Memories & Hindsight Reflection", expanded=False):
                st.markdown("#### Hindsight `reflect()` Synthesis")
                if reflection:
                    st.info(reflection)
                else:
                    st.write("No reflection returned.")

                st.markdown(f"#### Hindsight `recall()` Memories ({len(recalled_memories)})")
                if not recalled_memories:
                    st.write("No memories recalled.")
                else:
                    for idx, mem in enumerate(recalled_memories, start=1):
                        with st.container(border=True):
                            st.markdown(
                                f"**Memory #{idx}** &nbsp;|&nbsp; **Context:** `{mem.get('context') or 'N/A'}` "
                                f"&nbsp;|&nbsp; **Type:** `{mem.get('type') or 'N/A'}`"
                            )
                            st.info(mem.get("text", ""))

with tab_teach:
    st.subheader("Log a Newly Resolved Post-Mortem")
    st.write(
        "Retain a new production incident into Hindsight so PostMortem AI immediately remembers "
        "its root cause, failed fixes, and verified runbook."
    )

    with st.form("postmortem_form", clear_on_submit=True):
        service = st.text_input("Service Name", placeholder="e.g., billing-worker")
        error_sig = st.text_area(
            "Error Signature / Log Snippet",
            height=90,
            placeholder="e.g., ConnectionResetError: [Errno 104] Connection reset by peer on webhook POST",
        )
        root_cause = st.text_area(
            "Root Cause",
            height=90,
            placeholder="What actually caused the incident?",
        )
        failed_fix = st.text_area(
            "What NOT To Do (Failed Fix)",
            height=90,
            placeholder="Which attempted fixes failed, wasted time, or made things worse?",
        )
        verified_fix = st.text_area(
            "Verified Fix Runbook",
            height=110,
            placeholder="Exact steps/config changes that resolved the incident.",
        )

        submitted = st.form_submit_button("Retain Post-Mortem in Hindsight", type="primary")

    if submitted:
        if not all([service.strip(), error_sig.strip(), root_cause.strip(), failed_fix.strip(), verified_fix.strip()]):
            st.warning("Please fill in all 5 fields before submitting.")
        else:
            with st.spinner("Retaining post-mortem in Hindsight..."):
                try:
                    result = save_postmortem(
                        service=service,
                        error_sig=error_sig,
                        root_cause=root_cause,
                        failed_fix=failed_fix,
                        verified_fix=verified_fix,
                    )
                    st.success(
                        f"Post-mortem retained in bank `{result['bank_id']}` "
                        f"(context: `{result['context']}`). Switch to Tab 1 to test diagnosing it!"
                    )
                except Exception as exc:
                    st.error(f"Failed to retain post-mortem: {exc}")
