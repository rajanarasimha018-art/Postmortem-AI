import os
import sys
from dotenv import load_dotenv
from hindsight_client import Hindsight

load_dotenv()

HINDSIGHT_API_KEY = os.getenv("HINDSIGHT_API_KEY", "")
HINDSIGHT_BASE_URL = os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io")
HINDSIGHT_BANK_ID = os.getenv("HINDSIGHT_BANK_ID", "postmortem.ai")

INCIDENTS = [
    {
        "service": "payments-api",
        "context": "incident:payments-api:redis-oom",
        "content": (
            "Service: payments-api\n"
            "Incident Title: Redis OOM Crash During Idempotency Key Burst\n"
            "Error Signature: redis.exceptions.ResponseError: OOM command not allowed when used memory > 'maxmemory'; "
            "payments-api HTTP 500 on POST /v1/charges with RedisCommandExecutionException\n"
            "Root Cause: Idempotency keys in payments-api were written with SET without a TTL after a refactor of "
            "IdempotencyStore.save(), causing Redis memory to fill to 100% of maxmemory (16GB) under normal checkout traffic. "
            "Eviction policy was set to 'noeviction', so all writes failed.\n"
            "FAILED Fix (Do NOT Do): Increasing Redis maxmemory from 16GB to 32GB and restarting the Redis pod only delayed "
            "the outage by 4 hours; switching maxmemory-policy to 'allkeys-lru' caused silent duplicate charges because active "
            "idempotency keys were evicted mid-flight.\n"
            "VERIFIED Fix: Keep maxmemory-policy as 'noeviction', deploy hotfix restoring EX=86400 (24h TTL) on all "
            "idempotency:* keys, and run a cursor-based SCAN + UNLINK script on keys matching 'idempotency:*' with TTL == -1 "
            "older than 24h (never use KEYS * in production)."
        ),
    },
    {
        "service": "auth-service",
        "context": "incident:auth-service:postgres-too-many-clients",
        "content": (
            "Service: auth-service\n"
            "Incident Title: Postgres Connection Exhaustion Due to Bypassed PgBouncer\n"
            "Error Signature: psycopg2.OperationalError: FATAL: remaining connection slots are reserved for non-replication "
            "superuser connections / FATAL: sorry, too many clients already\n"
            "Root Cause: A Kubernetes ConfigMap update for auth-service accidentally pointed DATABASE_URL directly to the "
            "RDS Postgres primary endpoint (port 5432) instead of the PgBouncer sidecar/service (port 6432). When HPA scaled "
            "auth-service from 8 to 28 pods during morning login traffic, 28 * 20 = 560 direct connections exhausted Postgres "
            "max_connections=500.\n"
            "FAILED Fix (Do NOT Do): Raising Postgres max_connections on RDS or restarting auth-service pods made things worse: "
            "restarting pods triggered a thundering herd of reconnects and OOM-pressured the RDS instance.\n"
            "VERIFIED Fix: Revert DATABASE_URL in auth-service ConfigMap to route through PgBouncer on port 6432 with "
            "transaction pooling, set SQLAlchemy pool_size=5, max_overflow=2 per pod, and terminate idle-in-transaction "
            "direct connections on Postgres before rolling pods."
        ),
    },
    {
        "service": "order-worker",
        "context": "incident:order-worker:kafka-rebalance-storm",
        "content": (
            "Service: order-worker\n"
            "Incident Title: Kafka Consumer Group Rebalance Storm & Duplicate Order Processing\n"
            "Error Signature: org.apache.kafka.clients.consumer.CommitFailedException: Commit cannot be completed since "
            "the group has already rebalanced and assigned the partitions to another member; ConsumerCoordinator: Revoking "
            "previously assigned partitions [orders-0..orders-11]\n"
            "Root Cause: A downstream warehouse API slowdown increased per-message processing time from 80ms to 1.8s. With "
            "max.poll.records=500, a single batch took ~900s, exceeding max.poll.interval.ms=300000 (5 min). The broker "
            "kicked the consumer out of the group, triggering continuous rebalances across all 12 workers and reprocessing "
            "uncommitted offsets.\n"
            "FAILED Fix (Do NOT Do): Scaling order-worker replicas from 12 to 24 or deleting/recreating the consumer group "
            "increased rebalance churn and caused duplicate shipment dispatches.\n"
            "VERIFIED Fix: Reduce max.poll.records from 500 to 50, increase max.poll.interval.ms to 600000, enable "
            "CooperativeStickyAssignor, and add a 5s per-call timeout on the warehouse HTTP client."
        ),
    },
    {
        "service": "checkout-gateway",
        "context": "incident:checkout-gateway:alb-502-keepalive",
        "content": (
            "Service: checkout-gateway\n"
            "Incident Title: Intermittent AWS ALB 502 Bad Gateway from Keep-Alive Timeout Race\n"
            "Error Signature: HTTP 502 Bad Gateway returned by AWS ALB; ALB access logs show target_status_code=- and "
            "elb_status_code=502 with error_reason=TargetClosedConnection; checkout-gateway app logs show zero 5xx errors.\n"
            "Root Cause: AWS ALB default idle timeout was 60 seconds, while Node.js/Express in checkout-gateway had default "
            "server.keepAliveTimeout = 5000ms (5s). When ALB reused a pooled TCP connection right as checkout-gateway closed "
            "it at 5s, ALB received TCP RST/FIN mid-request and returned 502 to clients.\n"
            "FAILED Fix (Do NOT Do): Increasing checkout-gateway pod CPU/memory limits, disabling ALB health check grace, "
            "or retrying non-idempotent POST /checkout requests at the ingress layer.\n"
            "VERIFIED Fix: Set Node.js server.keepAliveTimeout = 65000 (65s) and server.headersTimeout = 66000 (66s) so "
            "upstream keep-alive is strictly greater than AWS ALB's 60s idle timeout."
        ),
    },
    {
        "service": "search-indexer",
        "context": "incident:search-indexer:es-readonly-watermark",
        "content": (
            "Service: search-indexer\n"
            "Incident Title: Elasticsearch Index Locked Read-Only by Flood-Stage Disk Watermark\n"
            "Error Signature: elasticsearch.exceptions.AuthorizationException: AuthorizationException(403, "
            "'cluster_block_exception', 'index [products-v4] blocked by: [FORBIDDEN/12/index read-only / allow delete (api)]')\n"
            "Root Cause: Unrotated debug/audit indices filled data node disks past 95% (cluster.routing.allocation.disk."
            "watermark.flood_stage). Elasticsearch automatically flipped all indices on those nodes to "
            "index.blocks.read_only_allow_delete=true, blocking all catalog updates.\n"
            "FAILED Fix (Do NOT Do): Clearing the read_only_allow_delete block without freeing disk space first—Elasticsearch "
            "immediately re-applied the lock within 30 seconds on the next disk check. Restarting ES nodes also failed.\n"
            "VERIFIED Fix: First delete old unreferenced indices (audit-logs-*) to bring disk usage below 80% (low watermark), "
            "then run PUT /_all/_settings {\"index.blocks.read_only_allow_delete\": null} to unlock writes, and enable ILM "
            "retention policies."
        ),
    },
    {
        "service": "notification-svc",
        "context": "incident:notification-svc:http-429-retry-storm",
        "content": (
            "Service: notification-svc\n"
            "Incident Title: HTTP 429 Retry Storm Against External Email/SMS Provider\n"
            "Error Signature: httpx.HTTPStatusError: Client error '429 Too Many Requests' for url "
            "'https://api.mailprovider.example/v3/send'; queue depth spiking 10x and worker threads saturated.\n"
            "Root Cause: A marketing campaign burst hit the provider's 100 req/s rate limit. notification-svc workers had a "
            "fixed 100ms retry loop with max_retries=10 and no backoff or Retry-After handling, multiplying traffic 10x "
            "and keeping the provider rate-limit window permanently saturated.\n"
            "FAILED Fix (Do NOT Do): Scaling up notification-svc worker concurrency from 10 to 50 threads made the 429 storm "
            "5x worse and got the API key temporarily throttled for 15 minutes.\n"
            "VERIFIED Fix: Cap worker concurrency, respect the HTTP Retry-After header, switch retries to exponential backoff "
            "with full jitter (base=1s, cap=60s), and route bulk campaign emails to a separate rate-limited queue so "
            "transactional OTPs are never starved."
        ),
    },
]


def main() -> None:
    if not HINDSIGHT_API_KEY or HINDSIGHT_API_KEY == "your_hindsight_api_key_here":
        print("ERROR: Please set a valid HINDSIGHT_API_KEY in .env before running seed_incidents.py.")
        sys.exit(1)

    client = Hindsight(base_url=HINDSIGHT_BASE_URL, api_key=HINDSIGHT_API_KEY)
    print(f"Seeding {len(INCIDENTS)} production incidents into Hindsight bank '{HINDSIGHT_BANK_ID}'...")

    for idx, inc in enumerate(INCIDENTS, start=1):
        print(f"[{idx}/{len(INCIDENTS)}] Retaining {inc['service']} ({inc['context']})...")
        client.retain(
            bank_id=HINDSIGHT_BANK_ID,
            content=inc["content"],
            context=inc["context"],
        )

    print("Done! All 6 production incidents have been retained in Hindsight.")


if __name__ == "__main__":
    main()
