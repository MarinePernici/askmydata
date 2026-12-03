# Application Components

## 1. Purpose

This document describes the main application components of AskMyData, their responsibilities, boundaries and dependencies.

It defines the logical organization of the application without prescribing detailed implementation classes or database models.

AskMyData initially follows a **modular monolith architecture** implemented with Django.

The AI query engine remains an internal module during the Foundation and MVP stages. Its boundaries are designed so that it may later be extracted into a dedicated FastAPI service if operational requirements justify it.

---

## 2. Architectural Style

AskMyData is organized as a modular monolith.

The application is deployed as a single Django application, but its business capabilities are separated into explicit modules.

```text
AskMyData
├── Accounts
├── Projects
├── Catalog
├── Conversations
├── Query Engine
├── Connectors
├── Observability
└── Shared Kernel
```

Each module:

* owns a defined business responsibility;
* exposes explicit application services;
* avoids direct access to another module's internal implementation;
* may depend on shared abstractions;
* remains testable independently;
* may later be extracted if necessary.

---

## 3. Architectural Principles

### Modular boundaries

Each component owns a cohesive part of the domain.

Modules should communicate through:

* application services;
* domain interfaces;
* explicit data contracts;
* domain events when justified.

Modules should not depend on another module's private models, repositories or internal utilities.

### Domain independence

Core business logic should not depend directly on:

* Django views;
* HTTP requests;
* ORM-specific behavior;
* LLM SDKs;
* PostgreSQL drivers;
* monitoring providers.

Infrastructure-specific implementations must remain behind interfaces.

### Dependency direction

Dependencies point toward the domain and application layers.

```text
Presentation
     |
     v
Application Services
     |
     v
Domain
     ^
     |
Infrastructure Implementations
```

### Incremental evolution

The initial implementation remains a single deployable application.

FastAPI, asynchronous workers or additional infrastructure services are introduced only when a concrete need appears.

---

## 4. High-Level Components

```text
User
  |
  v
Web Interface
  |
  v
Django Application
  |
  +--------------------+
  |                    |
  v                    v
Project Management   Conversation Management
  |                    |
  +---------+----------+
            |
            v
      Query Engine
            |
      +-----+------+
      |            |
      v            v
Knowledge Catalog  Connector
                       |
                       v
                  PostgreSQL
            |
            v
        LLM Provider
```

The diagram is conceptual. Internal calls occur inside the Django application during the initial architecture.

---

## 5. Presentation Layer

## Web Interface

### Definition

Provides the user-facing web interface of AskMyData.

The initial interface is rendered by Django using server-side templates and standard web technologies.

### Responsibilities

* display authentication pages;
* display project lists and project details;
* guide users through project initialization;
* display catalog information;
* provide the conversational exploration interface;
* display simplified execution states;
* display validation and business errors;
* distinguish successful answers, clarification requests, unsupported questions and technical failures through appropriate visual feedback;
* display a dismissible error dialog when a question fails for technical reasons;
* preserve the corresponding error message in the conversation after the dialog is dismissed;
* submit user actions to application services.

### Does Not

* execute SQL;
* access external databases directly;
* build LLM prompts;
* validate generated queries;
* implement domain rules;
* call LLM providers directly.

### Dependencies

* Accounts application services;
* Project application services;
* Catalog application services;
* Conversation application services;
* Query Engine application services.

### Initial Technology

* Django views;
* Django templates;
* HTML;
* CSS;
* limited JavaScript when required.

---

## Administration Interface

### Definition

Provides restricted administrative capabilities through Django Admin.

### Responsibilities

* manage application users;
* review, approve and reject access requests;
* create, review and revoke invitations;
* inspect projects;
* inspect failed executions;
* inspect daily question and catalog usage counters in read-only mode;
* support demonstration platform operations.

### Does Not

* expose source credentials;
* expose hidden prompts;
* expose hidden model reasoning;
* replace operational monitoring tools.

### Release

Production-ready Portfolio.

---

## 6. Accounts Component

### Definition

Manages user identity, authentication and access to the application.

### Responsibilities

* authenticate users;
* create and terminate sessions;
* activate and deactivate accounts;
* enforce account-level access rules;
* manage user preferences when enabled;
* receive public access requests;
* support administrator review of access requests;
* support invitation-only registration;
* enforce configurable account-level usage limits in Public Demo mode;
* maintain persistent daily usage counters.

### Domain Concepts

* User;
* UserPreferences;
* AccessRequest;
* Invitation;
* DailyUsage.

### Application Services

Examples:

* `AuthenticateUser`
* `LogoutUser`
* `GetCurrentUser`
* `UpdateUserPreferences`
* `SubmitAccessRequest`
* `ReviewAccessRequest`
* `CreateInvitation`
* `AcceptInvitation`
* `RevokeInvitation`
* `DeactivateUser`
* `UsageLimitService`

### Interfaces Exposed

* authentication service;
* current-user access service;
* user authorization checks;
* project creation limit checks;
* question length validation;
* daily question usage reservation;
* daily catalog usage reservation.

### Public Demo Usage Limit Service

The `UsageLimitService` is implemented within the authentication
application (`apps.authentication.usage_limits`).

It provides the following operations:

| Operation | Responsibility |
|---|---|
| `ensure_project_creation_allowed` | Check the total number of projects owned by the user |
| `ensure_question_length_allowed` | Validate the maximum permitted question length |
| `reserve_question` | Reserve one daily question attempt |
| `reserve_catalog_build` | Reserve one daily catalog generation or regeneration attempt |

The service uses application settings to determine the configured
limits and the `DailyUsage` model to persist daily usage counters.

The project creation limit is evaluated against existing projects,
including archived projects.

Daily usage reservations use conditional atomic database updates
to prevent concurrent requests from exceeding the configured quota.

Usage reservations are not reversed when subsequent execution
fails.

Superusers are exempt from project and daily usage quotas,
while daily usage tracking and question length validation
remain active in Public Demo mode.

The service does not invoke external data sources or LLM providers.

All usage limit operations are inactive outside Public Demo mode.

Usage limits are configured as described in
[Deployment Guide — Resource Protection](deployment.md#116-resource-protection).

### Dependencies

* Django authentication infrastructure;
* application database;
* application settings;
* project ownership information for project limit evaluation.

### Does Not

* manage projects;
* access external data sources;
* execute AI queries;
* store external database credentials.

---

## 7. Projects Component

### Definition

Manages the lifecycle of data exploration projects.

`Project` is the central aggregate root of AskMyData.

### Responsibilities

* create projects;
* update project information;
* manage project lifecycle;
* coordinate project initialization;
* determine whether a project is ready;
* archive projects;
* enforce project ownership.

### Domain Concepts

* Project.

### Application Services

Examples:

* `CreateProject`
* `UpdateProject`
* `GetProject`
* `ListUserProjects`
* `StartProjectConfiguration`
* `MarkProjectReady`
* `ArchiveProject`

### Interfaces Exposed

* project retrieval;
* ownership validation;
* project lifecycle transitions;
* project readiness checks.

### Dependencies

* Accounts component;
* Data Source Management;
* Catalog component;
* Conversation component.

### Business Boundary

The Projects component coordinates the project lifecycle but does not implement:

* schema discovery;
* catalog construction;
* query generation;
* SQL execution;
* conversation processing.

### Public Demo Resource Protection

The project creation entry point invokes the Usage Limit Service
before creating a new project.

The project limit check and project creation occur within the same
database transaction.

A row lock on the project owner serializes concurrent project
creation requests for the same user.

The project creation service remains independent of Public Demo
usage accounting.

---

## 8. Data Source Management

### Definition

Manages the configuration and validation of external data sources associated with projects.

This capability is implemented as a dedicated Django application (`apps.data_sources`).

### Responsibilities

* register a data source;
* validate connection parameters;
* test connectivity;
* verify required permissions;
* encrypt stored database passwords;
* support predefined PostgreSQL data sources in Public Demo mode;
* resolve demonstration connection parameters from server-side configuration;
* prevent arbitrary external database connections in Public Demo mode;
* update connection status;
* prevent use of source credentials while a project is archived.

### Domain Concepts

* DataSource.

### Application Services

Examples:

* `ConfigureDataSource`
* `TestDataSourceConnection`
* `ValidateReadOnlyPermissions`
* `GetDataSourceStatus`

### Interfaces Exposed

* connection configuration service;
* connection validation service;
* secure connection configuration retrieval for authorized infrastructure services.

### Dependencies

* Projects component;
* Connector abstraction;
* encryption service;
* server-side demonstration dataset configuration (`config.demo_datasets`);
* application database.

### Does Not

* discover schemas directly;
* execute user-generated queries;
* build the Knowledge Catalog;
* expose credentials to presentation components.

---

## 9. Catalog Component

### Definition

Manages the semantic representation of the connected data source.

The Catalog component provides the contextual knowledge used by the Query Engine.

### Responsibilities

* manage the catalog scope;
* discover selected database metadata;
* build the Knowledge Catalog;
* regenerate the Knowledge Catalog;
* create schema snapshots;
* generate and store semantic metadata automatically;
* provide catalog context to the Query Engine.

### Domain Concepts

* CatalogScope;
* KnowledgeCatalog;
* SchemaSnapshot;
* SemanticMetadata.

### Application Services

Examples:

* `DefineCatalogScope`
* `BuildKnowledgeCatalog`
* `RegenerateKnowledgeCatalog`
* `GetKnowledgeCatalog`
* `GetCatalogContext`

### Interfaces Exposed

* catalog construction and regeneration service;
* catalog query service;
* contextual catalog retrieval.

### Dependencies

* Projects component;
* Data Source Management;
* Connector abstraction;
* application database.

### Does Not

* execute user questions;
* generate SQL;
* call the LLM provider directly;
* modify the external database.

### Public Demo Resource Protection

Catalog generation and regeneration entry points reserve daily
catalog usage through the Usage Limit Service before invoking
the catalog construction service.

Both operations share the same daily quota.

When the quota is reached, the catalog operation is rejected
before schema discovery and semantic enrichment begin.

The catalog construction service does not manage usage counters
or account-level quotas.

---

## 10. Conversation Component

### Definition

Manages conversations and user-visible messages associated with projects.

### Responsibilities

* create project conversations;
* list and retrieve project conversations;
* store ordered messages;
* retrieve conversation history;
* append user and assistant messages;
* provide limited contextual history for the selected conversation;
* preserve safe assistant error messages associated with failed Question Runs;
* exclude failed question-and-answer exchanges from the contextual history provided to the Query Engine;
* archive conversations with projects.

### Domain Concepts

* Conversation;
* Message.

### Application Services

Examples:

* `ListProjectConversations`
* `GetConversation`
* `CreateProjectConversation`
* `AppendUserMessage`
* `AppendAssistantMessage`
* `GetConversationContext`
* `ArchiveConversation`

### Interfaces Exposed

* project conversation listing and retrieval;
* conversation history retrieval;
* message creation;
* contextual history selection for a specific conversation.

### Dependencies

* Projects component;
* application database.

### Does Not

* interpret user questions;
* generate SQL;
* execute queries;
* store hidden model reasoning.

### Public Demo Resource Protection

The question submission entry point validates question length
and reserves daily question usage through the Usage Limit Service
before invoking the Question Run service.

Questions exceeding the maximum permitted length are rejected
before daily usage is reserved.

Questions exceeding the daily quota are rejected before a new
Question Run is initiated.

The Conversation component does not manage usage counter persistence.

---

## 11. Query Engine Component

### Definition

Coordinates the complete AI-assisted question-answering workflow.

The Query Engine is an internal application module in the initial modular monolith.

It is designed behind explicit interfaces so it can later be extracted into a dedicated service if required.

### Responsibilities

* create and manage Question Runs;
* analyse user intent;
* determine whether clarification is required;
* build contextual input;
* create a query plan;
* generate SQL;
* validate SQL;
* execute approved queries;
* validate results;
* generate natural language answers;
* record execution traces;
* expose execution metadata for observability when required.

### Domain Concepts

* QuestionRun;
* ExecutionTrace.

### Application Services

Examples:

* `SubmitQuestion`
* `ContinueQuestionRun`
* `RejectQuestionRun`
* `GetQuestionRunStatus`
* `GetQuestionRunResult`

### Internal Services

* Question Orchestrator;
* Intent Analyzer;
* Context Builder;
* Query Planner;
* Query Generator;
* Query Validator;
* Query Executor;
* Result Validator;
* Answer Generator.

### Dependencies

* Projects component;
* Catalog component;
* Conversation component;
* Connector abstraction;
* LLM Provider abstraction;
* Observability component;
* application database.

### Does Not

* manage user authentication;
* own project lifecycle;
* expose source credentials;
* bypass query validation;
* modify external data sources;
* enforce account-level Public Demo usage quotas.

Public Demo usage limits are enforced at the application entry
points before the Query Engine is invoked.

---

## 12. Question Orchestrator

### Definition

Coordinates one Question Run from initial input to final outcome.

### Responsibilities

* initialize the run;
* call specialized services in the required order;
* manage state transitions;
* handle clarification;
* stop execution when validation fails;
* persist the final result;
* record failures and rejection reasons.

### Typical Workflow

```text
Receive Question
      |
      v
Analyse Intent
      |
      +------> Request Clarification
      |
      v
Build Context
      |
      v
Create Query Plan
      |
      v
Generate SQL
      |
      v
Validate SQL
      |
      +------> Reject
      |
      v
Execute Query
      |
      v
Validate Result
      |
      v
Generate Answer
      |
      v
Complete Run
```

### Does Not

* implement connector-specific logic;
* implement LLM-provider-specific calls;
* directly render responses to the user.

---

## 13. Intent Analyzer

### Definition

Determines whether the user request is understandable, permitted and sufficiently precise.

### Responsibilities

* identify the apparent user intent;
* detect ambiguity;
* detect requests outside the catalog scope;
* detect prohibited modification requests;
* determine whether clarification is required.

### Inputs

* user question;
* project context;
* catalog summary;
* recent context from the selected conversation, when applicable.

### Outputs

A structured result containing:

* interpreted intent;
* required clarification;
* scope assessment;
* rejection reason when applicable.

### Dependencies

* Catalog query interface;
* LLM Provider abstraction when required.

---

## 14. Context Builder

### Definition

Builds the minimal relevant context required for question processing.

### Responsibilities

* retrieve relevant technical metadata;
* retrieve semantic metadata;
* select recent messages from the selected conversation;
* exclude restricted catalog objects;
* limit context size.

### Inputs

* project;
* user question;
* current catalog;
* selected conversation, when applicable.

### Outputs

A structured context object used by downstream query services.

### Does Not

* generate SQL;
* execute queries;
* expose credentials;
* include objects outside the Catalog Scope.

---

## 15. Query Planner

### Definition

Creates a structured execution plan for answering a question.

### Responsibilities

* identify relevant tables and fields;
* identify required joins;
* determine filters and aggregations;
* define the expected result shape;
* prepare query generation.

### Outputs

A provider-independent query plan.

### Dependencies

* contextual catalog information;
* LLM Provider abstraction when required.

---

## 16. Query Generator

### Definition

Generates source-specific SQL from an approved query plan.

### Responsibilities

* generate PostgreSQL-compatible SQL;
* generate read-only statements;
* respect the Catalog Scope;
* return structured generation metadata.

### Dependencies

* Query Plan;
* Connector capabilities;
* LLM Provider abstraction.

### Does Not

* execute SQL;
* decide whether SQL is safe;
* modify the external database.

---

## 17. Query Validator

### Definition

Validates generated SQL before execution.

### Responsibilities

* parse generated SQL;
* verify that the statement is read-only;
* reject prohibited statements;
* verify referenced schemas and tables;
* enforce catalog boundaries;
* reject multiple statements when unsupported.

### Validation Layers

The initial implementation should combine:

1. structural SQL parsing;
2. explicit allowlists and denylists;
3. Catalog Scope verification;
4. read-only database permissions.

Execution limits, including query timeouts and maximum result row counts, are enforced by the Query Executor.

Prompt instructions alone are never considered a sufficient security control.

### Outputs

* approved query;
* rejected query with structured reason.

### Does Not

* rewrite unsafe queries silently;
* execute unvalidated SQL.

---

## 18. Query Executor

### Definition

Executes validated SQL against the configured external data source.

### Responsibilities

* receive an approved query;
* obtain an authorized connection;
* apply execution timeout;
* enforce result row limits;
* execute through the Connector abstraction;
* return structured results;
* record execution metadata.

### Dependencies

* Connector abstraction;
* authorized Data Source configuration;
* Observability component.

### Does Not

* accept unvalidated SQL;
* expose raw credentials;
* modify source data.

---

## 19. Result Validator

### Definition

Determines whether query results can support a reliable response.

### Responsibilities

* detect execution errors;
* detect empty results;
* detect truncated results;
* verify expected result structure;
* identify insufficient evidence;
* provide limitations to the Answer Generator.

### Outputs

* validated result;
* result limitations;
* failure or insufficiency reason.

---

## 20. Answer Generator

### Definition

Produces a natural language response grounded in validated query results.

### Responsibilities

* summarize the result;
* generate a clear natural language answer;
* report relevant limitations;
* avoid unsupported claims;
* produce a user-visible response.

### Inputs

* original question;
* validated result;
* query plan;
* relevant catalog context;
* result limitations.

### Does Not

* expose hidden prompts;
* expose hidden reasoning;
* invent information not supported by the result.

---

## 21. Connectors Component

### Definition

Provides a common abstraction for interacting with external structured data sources.

The Foundation and MVP implement only the PostgreSQL Connector.

### Responsibilities

* test connections;
* inspect source capabilities;
* retrieve schema metadata;
* execute validated read-only queries;
* normalize connector responses and errors.

### Connector Interface

The abstraction should expose capabilities equivalent to:

```text
test_connection()
validate_permissions()
discover_schema(scope=None)
execute_read_only(query, limits)
```

The exact Python interface will be defined during implementation.

### Does Not

* contain business rules;
* generate SQL;
* select catalog scope;
* call LLM providers;
* manage conversations.

---

## 22. PostgreSQL Connector

### Definition

Implements the Connector abstraction for PostgreSQL.

### Responsibilities

* establish PostgreSQL connections;
* validate connectivity;
* verify read-only permissions;
* retrieve schema metadata;
* execute approved SQL;
* translate PostgreSQL connection failures into application-level connection errors;
* normalize database execution errors without exposing raw driver exceptions or sensitive connection details.

### Dependencies

* PostgreSQL driver;
* SQLAlchemy Core or equivalent database toolkit;
* resolved PostgreSQL connection configuration.

### Security Requirements

* use a dedicated read-only database account;
* support connection timeout configuration when introduced;
* avoid exposing connection strings;
* close connections safely;
* never execute unvalidated statements.

---

## 23. LLM Provider Component

### Definition

Provides a provider-independent interface for model inference.

### Responsibilities

* send structured model requests;
* return structured responses;
* expose provider metadata when available;
* expose provider errors;
* support provider-specific reliability configuration when introduced.

Provider metadata may include token usage, model information and latency. Its persistence and monitoring are handled by the Observability component when enabled.

### Provider Interface

The abstraction may expose separate capabilities for:

* intent analysis;
* planning;
* SQL generation;
* answer generation.

### Does Not

* access source credentials;
* execute SQL;
* define business rules;
* persist user conversations directly.

### Initial Implementation

One provider and one supported model configuration are sufficient for the Foundation and MVP.

The domain and application services must not depend directly on a provider SDK.

---

## 24. Observability Component

### Definition

Provides logging, metrics and diagnostic capabilities across the application.

### Responsibilities

#### Foundation

* record execution traces;
* record execution durations;
* record normalized execution errors;
* correlate traces with Question Run identifiers.

#### Production-ready Portfolio

* produce structured application logs;
* correlate logs with Project and Question Run identifiers;
* record LLM usage metrics;
* expose a liveness endpoint (`/health/live/`) that confirms the application process can respond without checking external dependencies;
* expose a readiness endpoint (`/health/ready/`) that verifies access to the internal application database;
* extend readiness verification in Public Demo mode to include connectivity to the demonstration database server through a configured reference dataset;
* expose health information without leaking connection details or internal exception information;
* support monitoring integrations.

### Structured Application Logging

Application logs use Python's standard logging infrastructure and are emitted as JSON to the application output stream.

Structured log records contain standard operational fields such as timestamp, severity level, logger name and message. Application events may additionally include explicit correlation fields such as:

* event name;
* Project identifier;
* Question Run identifier.

Only explicitly supported structured fields are included. Arbitrary application data is not automatically added to log records.

Structured application logs complement, rather than replace, persisted `ExecutionTrace` records. Execution traces provide durable step-level traceability for Question Runs, while application logs provide operational diagnostics for the running application.

The Production-ready Portfolio supports optional external
observability through OpenTelemetry.

Application traces and operational metrics can be exported
directly to an OTLP-compatible backend without requiring a
dedicated OpenTelemetry Collector.

Grafana Cloud Free is the initial observability backend.

Structured application logs remain independent of telemetry
export and can be correlated with active OpenTelemetry spans
through trace and span identifiers.

The instrumentation strategy and telemetry privacy requirements
are documented in
[ADR-0005](adrs/0005-opentelemetry-observability.md).

### Data That May Be Recorded

* Question Run identifier;
* processing step;
* generated SQL and its validation outcome;
* duration;
* model name;
* token usage;
* estimated cost;
* result row count;
* normalized error code.

### Data That Must Not Be Recorded

* database passwords;
* complete connection strings;
* secret keys;
* hidden prompts;
* hidden model reasoning;
* unrestricted query results;
* sensitive source data.

### Release

Basic traces in Foundation; enriched monitoring in Production-ready Portfolio.

---

## 25. Shared Kernel

### Definition

Contains a minimal set of abstractions and utilities shared by several modules.

### Possible Responsibilities

* common identifiers;
* shared exceptions;
* clock abstraction;
* encryption interface;
* pagination contracts;
* common result types;
* domain event base classes.

### Rules

* The Shared Kernel must remain small.
* Business logic must not be moved into generic utility modules.
* A concept belongs in the Shared Kernel only when several modules genuinely depend on it.
* Module-specific helpers remain inside their owning module.

---

## 26. Persistence Component

### Definition

Provides persistence for AskMyData application data.

This database is separate from the external source database explored by users.

### Stored Data

* users;
* daily usage records;
* projects;
* data source configurations with encrypted passwords;
* demonstration dataset references;
* catalog scopes;
* schema snapshots;
* semantic metadata;
* conversations;
* messages;
* question runs;
* execution traces.

### Responsibilities

* persist domain entities;
* enforce data integrity;
* support transactions;
* apply schema migrations;
* enforce uniqueness of daily usage records per user and calendar date;
* support atomic daily usage counter updates;
* provide repositories through Django ORM.

### Does Not

* store external source data as a replacement for the source database;
* store plain-text credentials;
* act as the database queried by the AI engine.

---

## 27. Application Database

### Initial Technology

* PostgreSQL.

### Distinction Between Databases

AskMyData uses two conceptually different database roles:

### Application Database

Stores data required to operate AskMyData.

Examples:

* accounts;
* projects;
* conversations;
* catalog metadata;
* daily usage counters;
* execution history.

### External Data Source

Contains the business data explored through natural language.

The two roles must remain clearly separated even when both use PostgreSQL during local development.

### Public Demo Databases

The Public Demo uses predefined PostgreSQL databases hosted in a dedicated
PostgreSQL service, separate from the application database.

Each demonstration dataset has its own database and dedicated read-only
database account.

The application resolves demonstration database connections from server-side
configuration using the dataset reference associated with each project.

Demonstration databases use the same PostgreSQL Connector and AI-assisted
exploration workflow as standard external data sources.

Dataset descriptions, provenance, and limitations are documented in
[Demo Datasets](demo-datasets/README.md).

---

## 28. Component Dependencies

The following dependency rules apply:

```text
Web Interface
    |
    v
Application Services
    |
    +-------------------------+
    |                         |
    v                         v
Domain Model             Domain Interfaces
                              ^
                              |
                    Infrastructure Adapters
```

### Allowed Dependencies

* Presentation may depend on application services.
* Application services may depend on domain entities and interfaces.
* Domain services may depend on domain abstractions.
* Infrastructure implementations may depend on external libraries.
* Infrastructure adapters implement interfaces defined closer to the domain.

### Forbidden Dependencies

* Domain entities must not import Django views.
* Domain services must not depend directly on provider SDKs.
* Catalog logic must not depend on HTTP.
* Query generation must not execute SQL.
* Connectors must not contain user-interface logic.
* Presentation must not access databases directly.

---

## 29. Proposed Django Module Structure

The initial codebase may follow this organization:

```text
askmydata/
├── config/
│   ├── settings/
│   ├── urls.py
│   └── wsgi.py
│
├── apps/
│   ├── accounts/
│   ├── projects/
│   ├── catalog/
│   ├── conversations/
│   ├── query_engine/
│   ├── connectors/
│   └── observability/
│
├── shared/
│   ├── domain/
│   ├── application/
│   └── infrastructure/
│
├── templates/
├── static/
└── tests/
```

This structure is indicative.

The final package organization will be validated during project initialization.

---

## 30. Internal Module Structure

Each significant Django application should separate responsibilities where useful.

Example:

```text
apps/query_engine/
├── domain/
│   ├── entities.py
│   ├── services.py
│   └── interfaces.py
│
├── application/
│   ├── commands.py
│   ├── handlers.py
│   └── dto.py
│
├── infrastructure/
│   ├── llm/
│   ├── persistence/
│   └── sql/
│
├── models.py
├── admin.py
├── urls.py
├── views.py
└── tests/
```

This separation should remain pragmatic.

Small modules do not need unnecessary layers or empty packages.

---

## 31. Transaction Boundaries

### Project Configuration

Project creation and data source configuration may span several user actions.

The project remains in a non-ready state until initialization succeeds.

### Catalog Construction and Regeneration

Catalog construction and regeneration should:

* create a Schema Snapshot;
* store discovered technical metadata;
* generate and store semantic metadata;
* update catalog status;
* update project status;

External schema discovery cannot be part of one long database transaction.
During regeneration, the existing ready catalog remains available until the new catalog has been built successfully. If regeneration fails, the previous catalog is preserved and the project returns to the ready state.

### Question Processing

A Question Run should be persisted before external processing begins.

Each significant step updates the run and trace state independently.

A failed external call must not erase the existing Question Run history.

### Public Demo Usage Accounting

Project creation uses a database transaction covering the project
limit check and project creation.

A row lock on the user prevents concurrent project creation
requests from bypassing the configured limit.

Daily question and catalog usage reservations use atomic,
conditional database updates.

Usage reservations occur before the corresponding execution
services are invoked.

External database and LLM operations are not included in the
usage reservation transaction.

Subsequent execution failures do not roll back daily usage
reservations.

---

## 32. Error Handling

Components should return structured application errors rather than leaking raw infrastructure exceptions.

### Error Categories

* validation error;
* authorization error;
* project state error;
* connection error;
* catalog error;
* query validation error;
* query execution error;
* LLM provider error;
* timeout;
* usage limit exceeded;
* question length exceeded;
* unexpected internal error.

### Rules

* Infrastructure exceptions are translated into structured application-level errors.
* PostgreSQL connection failures are distinguished from other query execution failures.
* User-facing messages remain understandable and do not expose raw exceptions, credentials or sensitive database details.
* Failed Question Runs and their execution traces remain persistent and traceable.
* When a question fails during processing, a safe explanatory assistant message is persisted in the associated conversation.
* Failed question-and-answer exchanges remain visible in the conversation history but are excluded from subsequent LLM conversational context.
* Technical failures trigger a dismissible error dialog in the conversational interface.
* Dismissing the dialog does not remove the persistent assistant error message.
* Clarification requests and questions that cannot be answered do not trigger the technical error dialog.
* Technical details are logged safely for diagnosis.
* Public Demo usage limit violations are translated into localized
  user-facing messages.
* Usage limit violations stop processing before the corresponding
  execution service is invoked.

---

## 33. Asynchronous Processing

The initial implementation may execute short operations synchronously.

Operations likely to justify asynchronous execution later include:

* schema discovery;
* Knowledge Catalog construction;
* Knowledge Catalog regeneration;
* long-running queries;
* evaluation workflows.

No task queue is required for the initial Foundation unless actual execution times make it necessary.

The application layer should avoid coupling business logic to a specific task queue.

---

## 34. Future FastAPI Extraction

FastAPI is not part of the initial deployment architecture.

The Query Engine may later be extracted when one or more of the following conditions appear:

* independent scaling is required;
* asynchronous API workloads become significant;
* model inference deployment differs from the Django application;
* multiple clients need direct access to the Query Engine;
* separate deployment cycles become valuable;
* operational isolation becomes necessary.

### Candidate Extraction Boundary

```text
Django Application
    |
    | Internal API
    v
FastAPI Query Engine
    |
    +--> LLM Provider
    |
    +--> External Data Source
```

The following interfaces must remain stable to support extraction:

* submit question;
* continue clarification;
* retrieve run status;
* retrieve final result;
* retrieve safe execution traces.

Extraction is an architectural option, not an MVP requirement.

---

## 35. Explicitly Deferred Components

The following components are intentionally excluded from the initial implementation:

* dedicated FastAPI service;
* task queue;
* Redis;
* dedicated vector database;
* Kubernetes;
* event broker;
* service mesh;
* multiple LLM providers;
* additional database connectors;
* real-time collaborative services;
* separate frontend SPA.

They may be introduced only when supported by a concrete functional or operational need.

---

## 36. Component Summary

| Component                | Primary Responsibility                | Initial Release               |
| ------------------------ | ------------------------------------- | ----------------------------- |
| Web Interface            | User interaction                      | MVP                           |
| Administration Interface | Platform administration               | Production-ready Portfolio    |
| Accounts                 | Authentication, users and usage limits | MVP / Production-ready Portfolio |
| Projects                 | Project lifecycle and ownership       | MVP                           |
| Data Source Management   | External connection configuration     | Foundation / MVP              |
| Catalog                  | Semantic catalog and schema snapshots | Foundation / MVP              |
| Conversations            | Messages and contextual history       | MVP                           |
| Query Engine             | AI-assisted question workflow         | Foundation                    |
| Connectors               | External source abstraction           | Foundation                    |
| PostgreSQL Connector     | PostgreSQL integration                | Foundation                    |
| LLM Provider             | Provider-independent model access     | Foundation                    |
| Observability            | Logs, traces and metrics              | Foundation / Production-ready |
| Shared Kernel            | Minimal shared abstractions           | Foundation                    |
| Persistence              | Application data storage              | Foundation                    |

---

## 37. Main Architectural Rules

1. AskMyData starts as a modular monolith.
2. Django is the initial application framework.
3. Project is the central domain aggregate.
4. Modules expose explicit application services.
5. Module internals are not accessed directly by other modules.
6. Domain logic remains independent from external providers.
7. LLM provider access is hidden behind an interface.
8. External database access is hidden behind the Connector interface.
9. Only the PostgreSQL Connector is implemented initially.
10. Generated SQL is never executed before validation.
11. Presentation components never access databases directly.
12. Application data and external source data remain separate.
13. Question Runs and Execution Traces provide operational traceability.
14. Conversation context is isolated between Conversations within the same Project.
15. Sensitive information is excluded from logs and traces.
16. FastAPI extraction remains possible but is not implemented prematurely.
17. Infrastructure components are introduced only when a demonstrated need exists.
18. Public Demo usage limits are enforced server-side before
    invoking the corresponding execution services.
19. Daily usage accounting is independent of individual projects
    and external execution outcomes.