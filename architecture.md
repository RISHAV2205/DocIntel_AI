# DocIntel AI Architecture

## 1. System overview

DocIntel AI is a document question-answering application built around a FastAPI backend, a React frontend, PostgreSQL with pgvector, Redis and Celery workers, AWS S3, an embedding API, and an LLM API.

```mermaid
flowchart TB
    subgraph Client[Client]
        User([User])
        UI[React + Vite UI]
        User --> UI
    end

    subgraph Backend[Application backend]
        API[FastAPI API]
        Auth[JWT authentication and ownership checks]
        Chat[Chat and query services]
        Ingest[Document upload service]
        API --> Auth
        Auth --> Chat
        Auth --> Ingest
    end

    subgraph Async[Background indexing]
        Redis[(Redis task broker)]
        Worker[Celery worker]
        Extract[Extract text and preserve PDF pages]
        Chunk[Clean and create page-aware chunks]
        Redis --> Worker --> Extract --> Chunk
    end

    subgraph Data[Data stores]
        DB[(PostgreSQL + pgvector)]
        S3[(AWS S3 originals)]
    end

    Embed[Embedding API]
    LLM[LLM API]

    UI <-->|JSON / SSE; bearer JWT| API
    Ingest -->|store original| S3
    Ingest -->|document row| DB
    Ingest -->|enqueue task| Redis
    Worker -->|download original| S3
    Chunk -->|chunk vectors| Embed
    Embed -->|embeddings| Worker
    Worker -->|chunks, pages, vectors, status| DB
    Chat <-->|history and hybrid retrieval| DB
    Chat -->|question embedding| Embed
    Embed -->|query vector| Chat
    Chat -->|context + history + citation labels| LLM
    LLM -->|generated answer| Chat
```

The frontend is a single-page React app. FastAPI owns authentication, document and chat APIs, retrieval orchestration, and calls to external AI services. PostgreSQL stores application records, messages, chunk text, page metadata, and vectors. Uploaded originals are stored in S3. Celery handles document indexing asynchronously, using Redis as its broker.

## 2. Main components

| Component | Responsibility | Code |
|---|---|---|
| React + Vite | Login, registration, document upload/listing, chat interface | `frontend/src/` |
| FastAPI | API routes, authentication dependencies, request orchestration | `app/main.py`, `app/router/` |
| PostgreSQL | User, document, chunk, chat, and message data | `app/models.py`, `app/database.py` |
| pgvector | Similarity search over chunk embeddings | `document_chunks.embedding`, `app/services/retrieval_service.py` |
| Redis | Celery broker; the chat service also has a Redis client available | `app/services/redis_client.py`, `app/celery_app.py` |
| Celery worker | Asynchronous document extraction, chunking, embedding, persistence | `app/services/document_task.py` |
| AWS S3 | Uploaded original documents | `app/services/storage.py` |
| Embedding API | Embeds document chunks and user questions | `app/services/embedding.py` |
| LLM API | Generates answer text from retrieved context and chat history | `app/services/llm.py` |
| Alembic | Database schema migrations | `alembic/` |

## 3. Document upload and indexing

This sequence expands the **document upload** path in the system diagram.

```mermaid
sequenceDiagram
    actor User
    participant UI as React UI
    participant API as FastAPI
    participant S3 as AWS S3
    participant DB as PostgreSQL
    participant Redis
    participant Worker as Celery worker
    participant Embed as Embedding API

    User->>UI: Choose PDF, TXT, or DOCX
    UI->>API: POST /documents/upload (JWT + file)
    API->>S3: Store original file
    API->>DB: Create Document(status=queued)
    API->>Redis: Enqueue process_document_task(document_id)
    API-->>UI: Upload accepted
    Redis->>Worker: Deliver task
    Worker->>DB: Set document status=processing
    Worker->>S3: Download original file
    Worker->>Worker: Extract text; retain PDF page boundaries
    Worker->>Worker: Clean and split text into chunks
    Worker->>Embed: Generate chunk vectors in batches
    Embed-->>Worker: Embeddings
    Worker->>DB: Save chunk text, index, page_number, and embedding
    Worker->>DB: Set document status=ready
```

The upload service validates the extension, stores the file in S3, creates a `Document` row, and schedules `process_document_task`. The API returns while indexing continues in the background.

The worker downloads the source to a temporary file. PDF extraction reads each page independently and chunking keeps each chunk associated with a one-based `page_number`. TXT and DOCX chunks have a null page number because the current extractors do not provide dependable page boundaries. Chunk embeddings are generated in batches and stored on `DocumentChunk` rows.

## 4. Query and answer generation

This sequence expands the **chat and retrieval** path in the system diagram.

```mermaid
sequenceDiagram
    actor User
    participant UI as React UI
    participant API as FastAPI chat route
    participant DB as PostgreSQL + pgvector
    participant Embed as Embedding API
    participant LLM as LLM API

    User->>UI: Ask a question in a chat
    UI->>API: POST /chat/{chat_id}/message (JWT + query)
    API->>DB: Verify chat ownership; save user message
    API->>Embed: Embed question
    Embed-->>API: Query vector
    API->>DB: Vector top-k search, scoped to user's documents
    API->>API: BM25 lexical ranking and reciprocal-rank fusion
    API->>DB: Load recent messages and retrieved chunk metadata
    API->>LLM: Prompt with history and labeled retrieved chunks
    LLM-->>API: Answer text
    API->>DB: Save assistant answer
    API-->>UI: Answer and retrieved source records
    UI->>User: Display answer and source details
```

The chat service retrieves chunks using a hybrid approach:

1. Generate an embedding for the question.
2. Rank user-owned chunks by pgvector cosine distance.
3. Rank the user's chunk corpus lexically with BM25.
4. Combine ranks with reciprocal rank fusion (RRF), then select the final chunks.
5. Return structured records with `chunk_id`, `document_id`, `filename`, `chunk_index`, `page_number`, and `text`.

The prompt builder labels retrieved context with identifiers such as `[S1]` and asks the LLM to cite claims with those identifiers. The chat response currently returns these source records in `retrieved_chunks`. The frontend source panel currently reads `sources`, so these response property names need to be aligned for the panel to render. Citation labels are model-produced and should be treated as references to retrieved context, not as independent proof of factual support.

The `/chat/{chat_id}/message/stream` endpoint streams answer tokens and then emits a `sources` server-sent event. The current frontend uses the non-streaming endpoint.

There is also a `/query` route in `app/router/query.py`; it uses a separate retrieval path and does not currently produce the same structured citations as the chat service.

## 5. Data model

```mermaid
erDiagram
    USERS ||--o{ DOCUMENTS : owns
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : contains
    USERS ||--o{ CHATS : owns
    CHATS ||--o{ MESSAGES : contains

    USERS {
        int id PK
        string email
        string password
        datetime created_at
    }
    DOCUMENTS {
        int id PK
        int owner_id FK
        string filename
        string file_path
        string status
        datetime created_at
    }
    DOCUMENT_CHUNKS {
        int id PK
        int document_id FK
        int chunk_index
        int page_number "nullable; one-based PDF page"
        text chunk_text
        vector embedding
    }
    CHATS {
        int id PK
        int owner_id FK
        string title
        datetime created_at
    }
    MESSAGES {
        int id PK
        int chat_id FK
        string role
        text content
        datetime created_at
    }
```

`DocumentChunk.page_number` is nullable. Existing chunks and non-PDF chunks may have no page number. Source metadata is built from the chunk row and its parent document; it is not duplicated in the chat message table.

## 6. API surface

Routes are registered in `app/main.py`; protected routes use JWT authentication.

| Route | Purpose |
|---|---|
| `/users` and `/login` | Registration and authentication (see `app/router/user.py`, `app/router/auth.py`) |
| `/documents/upload` | Upload and queue document indexing |
| `/documents/` | List the current user's documents |
| `/documents/delete-docs/{document_id}` | Delete a document |
| `/chat/create` | Create a chat |
| `/chat/` | List chats |
| `/chat/{chat_id}/messages` | Load chat history |
| `/chat/{chat_id}/message` | Ask a question and receive an answer with retrieved chunk records |
| `/chat/{chat_id}/message/stream` | Stream answer tokens and a source event |
| `/query` | Alternate query endpoint with a separate implementation |

## 7. Security and ownership boundaries

- The frontend attaches the stored JWT as a Bearer token in `frontend/src/services/api.js`.
- FastAPI dependencies resolve the current user for protected routes.
- Chat operations check chat ownership.
- Retrieval SQL filters documents by the current user's `owner_id`.
- Document listing and deletion are scoped to the current user.
- Original document bytes are stored in S3; the database stores the storage key and document metadata.

## 8. Operational dependencies

The application requires PostgreSQL with pgvector, Redis, an S3 bucket and credentials, an embedding API key, and an LLM API key. The API server and Celery worker run as separate processes. Alembic applies database changes; the page-number schema change is represented by the migration under `alembic/versions/`.

## 9. Current implementation notes

- Page numbers are recorded for newly processed PDFs. Existing PDF chunks need reprocessing to populate page numbers.
- TXT and DOCX chunks currently have no page number.
- Chat messages persist answer text, but source metadata is not persisted with the message. Reopened chat history therefore does not reconstruct source panels.
- The non-streaming response currently uses `retrieved_chunks`; the React message renderer expects `sources`. Align one field name on both sides before relying on the citation panel.
- The standalone `/query` route has not been unified with chat retrieval and citations.
- Some service and README descriptions mention reranking components that are not used in the active chat retrieval path; this document describes the code paths currently wired into chat.
