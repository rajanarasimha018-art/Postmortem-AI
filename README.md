# 🚨 PostMortem AI

**PostMortem AI** is an Incident Response & DevOps Memory Agent built with [Hindsight](https://hindsight.vectorize.io/), [Groq](https://groq.com/), and [Streamlit](https://streamlit.io/).

Instead of diagnosing every production outage from scratch like a stateless LLM, PostMortem AI retains past incident post-mortems, recalls matching error signatures and failed remediation attempts, and reflects on organizational history to deliver verified fix runbooks.

## How It Works

PostMortem AI uses Hindsight's core memory operations (`retain`, `recall`, and `reflect`) alongside Groq inference:

- **`retain()`**: Stores structured production post-mortems—service name, error signature, root cause, **failed fixes** (what made the outage worse), and **verified fixes**—into a persistent Hindsight memory bank (`postmortem.ai`).
- **`recall()`**: Retrieves relevant past incidents and operational facts matching an incoming error log or stack trace.
- **`reflect()`**: Synthesizes recalled memories to surface what previously failed and what actually resolved the issue.
- **Before vs. After Comparison**: Side-by-side Streamlit UI comparing a stateless Groq LLM (no memory) against the Hindsight-grounded Memory Agent.
- **Continuous Learning**: Log newly resolved post-mortems directly from the UI so the agent remembers them immediately for future incidents.

## Project Structure

- `app.py` — Wide-layout Streamlit UI with **Diagnose: Before vs After** and **Teach Agent: Log Post-Mortem** tabs.
- `agent.py` — `diagnose_stateless()`, `diagnose_with_hindsight()`, and `save_postmortem()` powered by `hindsight-client` and `groq`.
- `seed_incidents.py` — Seeds 6 realistic production incidents (`payments-api` Redis OOM, `auth-service` Postgres/PgBouncer exhaustion, `order-worker` Kafka rebalance storm, `checkout-gateway` AWS ALB 502 keep-alive mismatch, `search-indexer` Elasticsearch read-only disk watermark, `notification-svc` HTTP 429 retry storm).
- `requirements.txt` — Python dependencies (`hindsight-client`, `groq`, `streamlit`, `python-dotenv`).
- `.env.example` — Environment variable template.

## Setup

1. **Install dependencies**

   ```bash
   pip install -r requirements.txt
   ```

2. **Configure environment variables**

   Copy `.env.example` to `.env` and fill in your API keys:

   ```bash
   cp .env.example .env
   ```

   Required variables in `.env`:
   - `HINDSIGHT_API_KEY` — Your Hindsight API key
   - `HINDSIGHT_BASE_URL` — Defaults to `https://api.hindsight.vectorize.io`
   - `HINDSIGHT_BANK_ID` — Defaults to `postmortem.ai`
   - `GROQ_API_KEY` — Your Groq API key
   - `GROQ_MODEL` — Defaults to `openai/gpt-oss-120b`

3. **Seed initial production incidents**

   ```bash
   python seed_incidents.py
   ```

4. **Launch the Streamlit app**

   ```bash
   streamlit run app.py
   ```

## Resources

- Hindsight Documentation: https://hindsight.vectorize.io/
- Hindsight GitHub: https://github.com/vectorize-io/hindsight
