# Architecture and security

## Components and delivery sequence

The implementation starts with persistence, ACLs and retrieval. It adds application policy and a provider interface, then an independent approval boundary and MCP gateway. The workspace, evaluation runner, and verification pipelines use those same service interfaces.

```mermaid
flowchart LR
    U["Operator browser"] -->|"Bearer token and typed request"| A["FastAPI auth and role checks"]
    A --> I["Admin ingestion"]
    I -->|"Chunk and embed in one transaction"| D[("SQLite + sqlite-vec")]
    A --> R["RAG orchestration"]
    R -->|"Role ACL before vector distance"| D
    R --> G["Input and source policy"]
    G -->|"Sanitized query and context"| M["Local mock or configured LLM"]
    M --> O["Output and proposal policy"]
    O --> A
    O --> Q["Pending ticket proposal"]
    Q --> D
    A -->|"Reviewer approval and explicit execute"| H["Fixed MCP client"]
    H -->|"Private stdio"| T["Ticket MCP server"]
    T -->|"Recheck and transact"| D
    A --> E["Synthetic evaluation runner"]
    E -->|"Isolated fixture databases"| F[("Temporary SQLite")]
    E -->|"Metrics and case outcomes"| D
```

### Retrieval and content boundaries

- Admins ingest text with an explicit role ACL. The browser can load local text and Markdown files. FastAPI also accepts JSON text directly. Ingestion writes the document, assigned roles, chunks and 384-dimensional hashed token embeddings in one transaction.
- SQLite first materializes the authorized set and then uses sqlite-vec cosine distance on the eligible vectors. Retrieval applies a distance threshold, takes at most four chunks, and deduplicates source labels. Search is exact and intended for a small corpus. The deterministic embeddings emphasize token overlap.
- Input rules check normalized text for direct instruction override and instruction disclosure. The source policy quarantines matching chunks and redacts recognized sensitive values in the remaining snippets. Ordinary requests with no eligible context return a local abstention. The application checks and redacts provider output before it reaches the client.
- Covered DLP patterns include email addresses, US SSN-shaped values and prefixed synthetic canaries or API-key-shaped values. Rules are heuristic. Pattern coverage, paraphrase detection, and factual grounding are limited. Source references identify retrieved context.
- Audit rows store event type, principal and timestamp. They omit prompts, document bodies, provider errors and raw model output. The database retains raw ingested source material. Restrict volume access and use encrypted storage and backups according to your data classification policy.

### Role matrix

| Capability | Analyst | Reviewer | Admin |
| --- | --- | --- | --- |
| Chat and list documents for assigned ACL | Yes | Yes | Yes |
| Ingest and assign roles | | | Yes |
| Propose a ticket and view own ticket status | Yes | Yes | Yes |
| View and review workspace approvals | | Yes | Yes |
| Execute an approved action | | Yes | Yes |
| Run the synthetic evaluation | | Yes | Yes |
| Read latest synthetic report | Yes | Yes | Yes |
| Audit visibility | Own events | Workspace | Workspace |

Admin designation does not bypass document ACLs. An identity is resolved from the server-side fingerprint mapping before application authorization. Non-demo administration is single workspace and static token based.

## MCP and approvals

```mermaid
stateDiagram-v2
    [*] --> Pending: Explicit ticket request
    Pending --> Rejected: Independent reviewer denies
    Pending --> Approved: Independent reviewer approves
    Approved --> Executed: Authorized execute through MCP
    Executed --> Executed: Idempotent retry
```

The model only supplies a proposed title. The HTTP layer requires explicit ticket intent before accepting a chat proposal and screens the title. Users can also request a ticket directly. Reviewers cannot approve or reject their own requests. Approval and execution are separate HTTP operations.

The MCP client selects from two fixed operations on a bundled private stdio server. For a write it sends only the action UUID. The MCP server retrieves the immutable title and rechecks its policy and independent approval. A single SQLite transaction commits the ticket, state and audit event. Calling execute again after a lost response returns the same ticket. Read access requires the original requester at both the HTTP and MCP boundaries. Model text never becomes a transport destination, tool name, reviewer decision or executable command.

## Operating boundaries

Deploy the private mode behind a trusted TLS ingress with request quotas and network egress controls. Keep the SQLite volume and MCP subprocess within the same trusted deployment boundary. The MVP has static bearer identities, a single SQLite write domain, a local ticket store and bounded audit views. Enterprise SSO, multi-tenancy, external ticketing, distributed workers, semantic embeddings, dedicated DLP, and tamper-evident audit retention are outside this MVP's verified scope. For wider use, size the corpus on representative data and evaluate the selected provider with an approved dataset.
