# System design

## Today: local setup

Docker Compose runs three containers. The browser only talks to one origin: nginx serves the React build and forwards `/api` to the backend, so there is no CORS to configure.

```mermaid
flowchart LR
    staff(["Staff browser"]) --> web["frontend: nginx + React build"]
    web -- "/api" --> api["backend: FastAPI + agent"]
    api -- "app user: decisions, refunds" --> db[("db: PostgreSQL 16")]
    api -- "agent_ro: read only" --> db
    api -- "HTTPS" --> llm["Claude API"]
```

## Production on AWS

```mermaid
flowchart LR
    staff(["Staff browser"]) --> cf["CloudFront"]
    cf -- "static files" --> s3[("S3: React build")]
    cf -- "/api/*" --> waf["AWS WAF"] --> alb["Application Load Balancer"]

    subgraph vpc["VPC"]
        subgraph pub["Public subnets"]
            alb
        end
        subgraph priv["Private subnets"]
            ecs["ECS Fargate: FastAPI + agent (2+ tasks)"]
            rds[("RDS PostgreSQL, Multi-AZ")]
            vpce["VPC endpoints"]
        end
    end

    alb --> ecs
    ecs -- "app user: decisions, refunds" --> rds
    ecs -- "agent_ro: read only" --> rds
    ecs --> vpce
    vpce --> bedrock["Amazon Bedrock: Claude Haiku and Sonnet"]
    vpce --> secrets["Secrets Manager"]
    vpce --> cw["CloudWatch: logs, metrics, alarms"]
```

| Piece | Why |
|---|---|
| CloudFront + S3 | The UI is static files. Cached at the edge, no servers to run. |
| WAF + ALB | Rate limits and common attack rules before traffic reaches the app; the app keeps its own limits too. |
| ECS Fargate | The API is one stateless container. Fargate runs it without managing servers and scales on CPU or request count. |
| RDS PostgreSQL (Multi-AZ) | Same database as local. Automated backups and failover. Policy search keeps using Postgres full-text search. |
| Bedrock through a VPC endpoint | Model calls stay inside AWS and never cross the public internet. The code switches with `LLM_PROVIDER=bedrock`; IAM replaces the API key. |
| Secrets Manager | Database passwords for both users. ECS injects them as environment variables; nothing is in the image or the repository. |
| CloudWatch | JSON logs with the request ID, plus alarms on error rate, latency and agent fallbacks (`agent_runs.status != 'ok'`). |

### Security

- **Two database users.** The agent connects as `agent_ro`, which can only `SELECT` from the tables it needs and cannot read staff decisions. Only the decision endpoint, with the app user, can post a refund.
- **No secrets in code.** Local runs read `.env` (ignored by git); AWS reads Secrets Manager and the task's IAM role.
- **Private network.** The database and the containers have no public IP. Only the load balancer is public.
- **Staff sign-in** is out of scope for this exercise; in production it would be the bank's identity provider (for example Cognito federated with their SSO) in front of CloudFront and the API, and the staff ID would come from the token instead of a header.

### Deployment

1. GitHub Actions runs the CI checks on every pull request.
2. On merge to `main`, it builds the backend image, pushes it to ECR and uploads the frontend build to S3. It authenticates to AWS with OIDC, without stored keys.
3. A one-off ECS task runs `alembic upgrade head`, then the service rolls out the new task definition. The load balancer health check (`/health`) keeps bad versions from taking traffic.

### Making refunds safe

```mermaid
sequenceDiagram
    participant UI as Review screen
    participant API as FastAPI
    participant DB as PostgreSQL

    UI->>API: POST /cases/7/decision (Idempotency-Key: k1)
    API->>DB: decision with key k1? no
    API->>DB: lock case 7 (SELECT ... FOR UPDATE)
    API->>DB: insert refund transaction, decision, audit log (one transaction)
    API-->>UI: 200, refund posted
    UI->>API: same request again (retry, double click)
    API->>DB: decision with key k1? yes
    API-->>UI: 200, same answer, no new refund
```

The database has the last word: `decisions.case_id` and `decisions.idempotency_key` are both unique, so even two requests racing past the checks cannot create two refunds.

### Scaling and cost

- The agent run happens inside the API process today (2 to 5 seconds with the model), in its own task, and each step streams to the screen with server-sent events. With more volume, `POST /run` would put a job on SQS and a worker would run the graph, publishing the same step events.
- The MCP server (`backend/mcp_server.py`) can run next to the API as its own read-only service, with the `agent_ro` credentials only.
- Most of the cost per case is the drafter. The classifier runs on Haiku, which is about 20 times cheaper per token than Sonnet (see the README).
