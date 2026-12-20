import os
import re
from typing import Any
from dotenv import load_dotenv
from groq import Groq
from hindsight_client import Hindsight

load_dotenv()


def _get_config() -> dict[str, str]:
    load_dotenv(override=True)
    return {
        "hindsight_api_key": os.getenv("HINDSIGHT_API_KEY", ""),
        "hindsight_base_url": os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io"),
        "hindsight_bank_id": os.getenv("HINDSIGHT_BANK_ID", "postmortem.ai"),
        "groq_api_key": os.getenv("GROQ_API_KEY", ""),
        "groq_model": os.getenv("GROQ_MODEL", "qwen/qwen3-32b"),
    }


def _get_groq_client(cfg: dict[str, str]) -> Groq:
    if not cfg["groq_api_key"] or cfg["groq_api_key"] == "your_groq_api_key_here":
        raise ValueError("GROQ_API_KEY is not configured in .env.")
    return Groq(api_key=cfg["groq_api_key"])


def _get_hindsight_client(cfg: dict[str, str]) -> Hindsight:
    if not cfg["hindsight_api_key"] or cfg["hindsight_api_key"] == "your_hindsight_api_key_here":
        raise ValueError("HINDSIGHT_API_KEY is not configured in .env.")
    return Hindsight(base_url=cfg["hindsight_base_url"], api_key=cfg["hindsight_api_key"])


def _clean_llm_output(text: str) -> str:
    """Strip <think>...</think> blocks, <br> tags, and stray inline HTML tags."""
    cleaned = re.sub(r"<think>.*?</think>\s*", "", text, flags=re.DOTALL)
    cleaned = re.sub(r"<br\s*/?>", "\n", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"</?(?:b|strong|i|em|u|ul|ol|li|p|div|span)\b[^>]*>",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned.strip()


def diagnose_stateless(error_log: str) -> str:
    """Baseline Groq LLM call with no organizational incident memory."""
    cfg = _get_config()
    groq_client = _get_groq_client(cfg)

    system_prompt = (
        "You are a senior SRE / DevOps engineer. Diagnose the following production error log "
        "using only your general engineering knowledge.\n\n"
        "Use ONLY bold text, bullet points, numbered steps, and fenced code blocks. "
        "Never use pipe `|` characters or HTML tags. Keep the total response under 200 words.\n\n"
        "Follow this exact structure:\n\n"
        "### Root Cause Hypothesis\n"
        "- **Likely Cause:** ...\n"
        "- **Mechanism:** ...\n\n"
        "### Suggested Remediation\n"
        "1. **Step title:** Short explanation.\n"
        "```bash\n"
        "command here\n"
        "```"
    )

    completion = groq_client.chat.completions.create(
        model=cfg["groq_model"],
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Production Error Log:\n```\n{error_log}\n```"},
        ],
        temperature=0.2,
    )
    content = completion.choices[0].message.content or ""
    return _clean_llm_output(content)


def diagnose_with_hindsight(error_log: str) -> tuple[str, list[dict[str, Any]], str]:
    """
    Recall past incidents and reflect on organizational memory via Hindsight,
    then synthesize a structured incident response runbook with Groq.
    Returns (response, recalled_memories, reflection).
    """
    cfg = _get_config()
    hs_client = _get_hindsight_client(cfg)
    groq_client = _get_groq_client(cfg)
    bank_id = cfg["hindsight_bank_id"]

    recall_resp = hs_client.recall(
        bank_id=bank_id,
        query=error_log,
        max_tokens=4096,
    )

    recalled_memories: list[dict[str, Any]] = []
    for item in recall_resp.results or []:
        recalled_memories.append(
            {
                "id": getattr(item, "id", None),
                "text": getattr(item, "text", ""),
                "context": getattr(item, "context", None),
                "type": getattr(item, "type", None),
                "scores": getattr(item, "scores", None),
                "mentioned_at": str(getattr(item, "mentioned_at", "")) if getattr(item, "mentioned_at", None) else None,
            }
        )

    reflect_query = (
        "Based on our past production incidents and post-mortems, what past incident matches this error log, "
        "what fixes previously FAILED or made things worse, and what is the VERIFIED fix?\n\n"
        f"Error Log:\n{error_log}"
    )
    reflect_resp = hs_client.reflect(
        bank_id=bank_id,
        query=reflect_query,
        context="incident-response-triage",
    )
    reflection = (reflect_resp.text or "").strip()

    memories_block = "\n\n".join(
        f"[Memory {i}] (context={m['context']}, type={m['type']})\n{m['text']}"
        for i, m in enumerate(recalled_memories, start=1)
    ) or "No matching memories recalled."

    system_prompt = (
        "You are PostMortem AI, an Incident Response & DevOps Memory Agent. "
        "Use the recalled organizational incident memories and Hindsight reflection below to diagnose "
        "the incoming production error log. Ground your answer strictly in the recalled history when a match exists, "
        "and clearly distinguish past verified fixes from failed fixes.\n\n"
        "Use ONLY bold text, bullet points, numbered steps, and fenced code blocks. "
        "Never use pipe `|` characters or HTML tags. Keep the total output crisp and scannable (250-350 words).\n\n"
        "Follow this exact template:\n\n"
        "### 1. Matched Past Incident & Root Cause\n"
        "- **Incident:** ...\n"
        "- **Root Cause:** ...\n\n"
        "### 2. What NOT To Do (Failed Fixes)\n"
        "- **Action:** 1-line reason it failed.\n\n"
        "### 3. Verified Fix Runbook\n"
        "1. **Step title:** Short explanation.\n"
        "```bash\n"
        "command here\n"
        "```\n\n"
        "### 4. Confidence & Memory Source\n"
        "1-2 sentences citing recalled memory/incident IDs."
    )

    user_prompt = (
        f"Incoming Error Log:\n```\n{error_log}\n```\n\n"
        f"--- Hindsight Reflection ---\n{reflection or 'No reflection generated.'}\n\n"
        f"--- Recalled Incident Memories ---\n{memories_block}"
    )

    completion = groq_client.chat.completions.create(
        model=cfg["groq_model"],
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.1,
    )
    response_text = _clean_llm_output(completion.choices[0].message.content or "")
    return response_text, recalled_memories, reflection


def save_postmortem(
    service: str,
    error_sig: str,
    root_cause: str,
    failed_fix: str,
    verified_fix: str,
) -> dict[str, Any]:
    """Retain a newly resolved incident post-mortem into Hindsight immediately."""
    cfg = _get_config()
    hs_client = _get_hindsight_client(cfg)

    slug = re.sub(r"[^a-z0-9]+", "-", service.lower()).strip("-") or "service"
    context = f"incident:{slug}:postmortem"

    content = (
        f"Service: {service.strip()}\n"
        f"Error Signature: {error_sig.strip()}\n"
        f"Root Cause: {root_cause.strip()}\n"
        f"FAILED Fix (Do NOT Do): {failed_fix.strip()}\n"
        f"VERIFIED Fix: {verified_fix.strip()}"
    )

    resp = hs_client.retain(
        bank_id=cfg["hindsight_bank_id"],
        content=content,
        context=context,
    )
    return {
        "success": getattr(resp, "success", True),
        "bank_id": cfg["hindsight_bank_id"],
        "context": context,
        "items_count": getattr(resp, "items_count", None),
    }
