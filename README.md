# SAP Order-to-Cash Context Graph

An interactive graph visualization and LLM-powered query interface for exploring SAP O2C business data.

**Live demo:** [your-deployment-url]  
**GitHub:** https://github.com/aditya190804

---

## What it does

- Ingests SAP O2C JSONL data into a SQLite database
- Builds an interactive **vis.js graph** of entities and their relationships
- Provides a **natural language chat interface** that translates user questions into SQL queries
- Returns data-backed answers with highlighted graph nodes corresponding to query results
- Enforces **domain guardrails** — refuses off-topic questions

---

## Architecture

### Stack

| Layer | Choice | Rationale |
|---|---|---|
| Storage | SQLite (single file) | Zero setup, ships with Python, perfect for this dataset size (~1200 rows across core tables). The O2C data is fundamentally relational — SQL is the natural query language, and the LLM excels at generating it. A graph DB (Neo4j) would add deployment complexity without benefit at this scale. |
| Backend | Python `http.server` (stdlib only) | No dependencies to install. Serves static files + JSON API. Production replacement would be FastAPI. |
| Graph viz | vis.js Network | Battle-tested, handles expand/collapse natively, runs entirely in the browser, CDN-loaded. |
| LLM | Anthropic Claude (via direct browser API call) | High-quality SQL generation, easy JSON output mode. Free tier / user-provided key. The API is called from the frontend to keep the backend dependency-free. |
| Frontend | Single HTML file | No build step, easy to deploy anywhere (GitHub Pages, Netlify, etc.) |

### Graph model

**Nodes** (8 entity types):
- `customer` — Business partners (soldToParty)
- `sales_order` — Sales order headers
- `delivery` — Outbound delivery headers
- `billing` — Billing document headers (invoices)
- `journal` — Journal entry items (accounts receivable, type RV)
- `payment` — Payment/clearing records
- `product` — Product master data
- `plant` — Plant/warehouse locations

**Edges** (typed, directed):
- `customer → sales_order` — "placed" (via soldToParty)
- `sales_order → delivery` — "fulfilled by" (via `outbound_delivery_items.referenceSdDocument`)
- `delivery → billing` — "billed as" (via `billing_document_items.referenceSdDocument`)
- `billing → journal` — "posted to" (via `journal_entries.referenceDocument = billingDocument`)
- `journal → payment` — "cleared by" (via `payments.accountingDocument`)
- `sales_order → product` — "contains" (via `sales_order_items.material`)

This models the full O2C flow:  
`Customer → Sales Order → Delivery → Billing → Journal Entry → Payment`

### LLM integration & prompting strategy

The system prompt provides:

1. **Role framing** — "data analyst for O2C dataset only"
2. **Structured output contract** — LLM must return a specific JSON schema with `is_domain_question`, `sql`, `sql_explanation`, and `answer_template` fields. This makes response parsing deterministic.
3. **Full schema description** — every table, every key column, with English explanations of what the data means
4. **Key join patterns** — explicitly listed because multi-hop joins (SO → delivery → billing → journal) are non-trivial and the LLM benefits from examples
5. **SQLite gotchas** — amounts are TEXT (need CAST), dates are ISO strings, booleans are stored as 'True'/'False' text

The structured JSON output approach (vs. free-form text) was chosen because:
- It separates SQL generation from natural language answering
- The SQL can be executed server-side for ground truth
- The answer template anchors the response to actual data, preventing hallucination

### Guardrails

The system prompt instructs the LLM to set `is_domain_question: false` for any off-topic request, returning a fixed refusal message. This is enforced at two levels:

1. **LLM-level** — System prompt explicitly instructs refusal with examples
2. **Backend-level** — `/api/query` only accepts SELECT/WITH statements (no DDL/DML)
3. **Frontend-level** — User's API key is used, so abuse is self-limiting

### Bonus features implemented

- **Node highlighting** — Graph nodes referenced in query results are highlighted with an amber glow and the view animates to fit them
- **Expandable nodes** — Click any node → "Expand neighbors" button fetches a 2-hop subgraph centered on that node
- **Node inspector** — Click any node to see all metadata with human-readable field names and status indicators
- **SQL transparency** — Every response includes a collapsible SQL block so users can verify the query
- **Suggested questions** — Pre-built example queries to onboard users

---

## Running locally

```bash
# 1. Unzip the dataset
unzip sap-order-to-cash-dataset.zip -d sap-o2c-data/

# 2. Build the database (run once)
python3 build_db.py

# 3. Start the server
python3 backend/server.py 8000

# 4. Open http://localhost:8000
# 5. Enter your Anthropic API key in the chat panel
```

**Requirements:** Python 3.9+ (stdlib only, no pip installs needed)

---

## Deployment (GitHub Pages + Render / Railway)

Since the backend is a simple file server + SQLite reader, you can deploy it free on Railway or Render (Dockerfile below), and serve the frontend from GitHub Pages pointing at the deployed backend URL.

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN python3 build_db.py
EXPOSE 8000
CMD ["python3", "backend/server.py", "8000"]
```

For GitHub Pages (frontend-only), update `API_BASE` in `index.html` to point to your deployed backend URL.

---

## Key design decisions

**Why SQLite over a graph database?**  
The dataset is inherently relational SAP data. The O2C flow is a well-defined DAG, not an arbitrary graph. SQL naturally expresses all the required queries (path tracing, missing links, aggregations). SQLite requires zero infrastructure and is queryable by the LLM with high reliability. A dedicated graph DB would add operational cost for no analytical benefit at this scale.

**Why structured JSON output from the LLM?**  
Free-form LLM responses about data are unreliable — models hallucinate numbers. By forcing the LLM to generate SQL that is then executed against the actual database, every data point in the response is guaranteed to be from the real dataset. The LLM's role is query translation, not data recall.

**Why vis.js over D3/Cytoscape?**  
vis.js Network is the simplest library for the expand-on-click interaction pattern. It handles physics-based layout, click handlers, and node metadata display out of the box. D3 would offer more customization but requires significantly more code for the same result.

---

## AI coding session logs

See `ai-session-logs/` directory for the conversation transcripts used to build this project.
