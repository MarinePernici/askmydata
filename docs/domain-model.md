# Domain Model

## 1. Purpose

This document defines the business concepts of AskMyData, their relationships and the business rules governing the application.

The domain model describes **what the application manages**, independently from any implementation technology.

It does not describe:

- the application architecture;
- the database schema;
- the API;
- the user interface;
- the infrastructure.

Those aspects are documented separately.

---

# 2. Domain Overview

AskMyData enables users to explore structured databases using natural language.

The central concept of the application is the **Project**.

A Project represents a complete data exploration workspace containing everything required to query a single structured data source.

A Project may contain:

- one external data source;
- one catalog scope;
- one Knowledge Catalog;
- multiple conversations;
- conversation messages;
- question execution history;
- execution traces.

The external database always remains the source of truth.

The Knowledge Catalog provides semantic context but never modifies the source data.

---

# 3. Aggregate Boundaries

## Project Aggregate

`Project` is the aggregate root of the domain.

Data exploration operations are performed inside a project.

Account management, access control and Public Demo usage accounting
operate independently of individual projects.

The Project aggregate owns:

- DataSource
- CatalogScope
- KnowledgeCatalog
- Conversation
- QuestionRun
- ExecutionTrace

The aggregate guarantees the consistency of the exploration workspace.

External systems (PostgreSQL, LLM providers, authentication providers...) are not part of the domain model.

---

# 4. Main Entities

## User

### Definition

Represents an authenticated user of AskMyData.

### Responsibilities

- authenticate;
- own projects;
- manage personal preferences;
- access owned projects.

### Main Attributes

- id
- email
- password_hash
- is_active
- created_at
- updated_at
- last_login_at

### Relationships

A User:

- owns zero or more Projects;
- has zero or one UserPreferences;
- owns zero or more DailyUsage records.

### Business Rules

- Email addresses must be unique.
- Passwords are never stored in plain text.
- Users may only access projects they own.
- Inactive users cannot authenticate.
- Public Demo users are subject to configurable account-level usage limits.

### Release

MVP

---

## UserPreferences

### Definition

Stores user-level application preferences.

| Attribute | Description |
|---|---|
| language | Preferred application interface language (`fr` or `en`) |

### Relationships

One User owns at most one UserPreferences.

### Business Rules

- The interface language may be French or English.
- The language of AI-generated answers is determined from the language of each question and is not stored as a user preference.
- Additional preferences such as timezone and theme are deferred beyond the current portfolio roadmap.

### Release

Production-ready Portfolio

---

## DailyUsage

### Definition

Represents the daily consumption of restricted application and AI
resources by a user in Public Demo mode.

DailyUsage records account for execution attempts independently
of individual projects and conversations.

### Responsibilities

- track daily question attempts;
- track daily catalog generation and regeneration attempts;
- support enforcement of user-level daily quotas;
- provide historical usage information for administration.

### Main Attributes

| Attribute | Description |
|---|---|
| id | Unique record identifier |
| date | UTC calendar date associated with the usage record |
| question_count | Number of reserved question attempts |
| catalog_count | Number of reserved catalog generation and regeneration attempts |

### Relationships

A DailyUsage record:

- belongs to exactly one User;
- is independent of individual Projects and Conversations.

A User may own zero or more DailyUsage records.

### Business Rules

- Only one DailyUsage record may exist per user and calendar date.
- Usage counters are non-negative integers.
- Counters are initialized to zero.
- Daily quotas renew at the beginning of each UTC calendar day.
- Catalog generation and regeneration share the same counter.
- Usage is reserved before the corresponding execution service is invoked.
- Failed execution attempts remain counted.
- Questions exceeding the maximum permitted length do not consume
  the daily question quota.
- Deleting an incomplete project does not reset daily usage.
- Historical usage records are retained across calendar days.
- Deleting a user also removes their associated DailyUsage records.
- Usage accounting applies exclusively in Public Demo mode.

### Release

Production-ready Portfolio

---

## AccessRequest

### Definition

Represents a request submitted by a person who wants access to the public demonstration platform.

An access request does not grant access by itself. It must be reviewed by an administrator.

### Main Attributes

- id
- first_name
- last_name
- email
- reason
- status
- created_at
- reviewed_at

### Status Values

- pending
- approved
- rejected

### Relationships

An approved AccessRequest may result in an Invitation.

An Invitation may also be created directly by an administrator without an AccessRequest.

### Business Rules

- Anyone may submit an access request from the public demonstration interface.
- Submitting an access request does not create a user account.
- New access requests have `pending` status.
- Administrators review access requests.
- An administrator may approve or reject a pending access request.
- Approving an access request may create an Invitation for the request email address.
- Rejecting an access request does not create an Invitation.
- Direct administrator-created invitations do not require an AccessRequest.
- Access requests do not contain credentials or passwords.

### Release

Production-ready Portfolio

---

## Invitation

### Definition

Represents an invitation allowing a person to register on the platform.

Invitations are intended for the public demonstration platform.

### Main Attributes

- id
- email
- token_hash
- status
- expires_at
- created_at
- accepted_at
- revoked_at

### Status Values

- pending
- accepted
- expired
- revoked

### Relationships

An Invitation may originate from an approved AccessRequest or may be created directly by an administrator.

### Business Rules

- Invitations are single-use.
- Expired invitations cannot be accepted.
- Tokens are stored as hashes.
- Public registration is disabled in the Public Demo v1.
- Invitations are created and managed by administrators.
- AskMyData generates an invitation link but does not send invitation messages in the Public Demo v1.
- Invitation links are transmitted manually by the administrator outside AskMyData.

### Release

Production-ready Portfolio

---

## Project

### Definition

Represents the central data exploration workspace.

A Project groups all resources required to explore one structured data source.

### Responsibilities

- manage one data source;
- define the catalog scope;
- own the Knowledge Catalog;
- own conversations;
- own execution history;

### Main Attributes

- id
- name
- description
- business_context (optional)
- status
- created_at
- updated_at
- archived_at

### Status Values

- draft
- configuring
- building_catalog
- ready
- regenerating_catalog
- archived

Failures during configuration, initial catalog generation or catalog regeneration do not introduce additional permanent project lifecycle states.

### Relationships

A Project:

- belongs to one User;
- owns zero or one DataSource;
- owns zero or one CatalogScope;
- owns zero or one KnowledgeCatalog;
- owns zero or more Conversation;
- owns zero or more QuestionRuns.

### Lifecycle

```text
Draft
  |
  v
Configuring
  |
  v
Building Catalog
  |
  v
Ready
  |
  +------> Regenerating Catalog -----+
  |                                  |
  +----------------------------------+
  |
  v
Archived
```
A project may be archived only from the `ready` state. Projects that have not completed setup may be deleted, while a project in the `regenerating_catalog` state cannot be archived until the operation completes.

### Business Rules

- Projects are created in the `draft` state.
- A project becomes `ready` only after successful catalog generation.
- Only ready projects may answer questions.
- Archived projects cannot execute new questions.
- Project history is preserved after archival.
- Projects that have not completed setup may be physically deleted.
- Ready projects are preserved and may be archived instead of deleted.
- Business context is optional and limited to 2,000 characters.
- Changes to business context require successful catalog regeneration to take effect.

#### Public Demo

- The total number of projects owned by a user is subject to a
  configurable limit.
- Incomplete, active and archived projects count towards this limit.
- Deleting an incomplete project releases a project slot.
- Archiving a project does not release a project slot.
- Business context is predefined for each demonstration dataset and cannot be modified by users.

### Release

MVP

## DataSource

### Definition

Represents the external structured data source connected to a Project.

A DataSource provides access to the database explored by AskMyData.

### Responsibilities

- store the connection configuration;
- validate connectivity;
- expose database metadata;
- execute validated read-only queries.

### Main Attributes

- id
- source_type
- demo_dataset_key (optional)
- connection_status
- host
- port
- database
- username
- encrypted_password
- last_connection_at
- created_at
- updated_at

### Supported Source Types

#### MVP

- postgresql

#### Future

- MySQL
- MariaDB
- SQL Server
- Oracle
- DuckDB
- Snowflake
- BigQuery

### Connection Status

- not_tested
- connected
- failed

### Relationships

A DataSource:

- belongs to one Project.

### Business Rules

- A project contains at most one DataSource.
- Stored database passwords are encrypted.
- Only read-only database accounts are supported.
- The connection must be validated before schema discovery.
- The source database remains the single source of truth.
- AskMyData never modifies the external database.

#### Public Demo

- A DataSource must reference a predefined demonstration dataset through `demo_dataset_key`.
- The dataset key must correspond to a valid server-side dataset configuration.
- Connection parameters and credentials are resolved from the server-side demonstration dataset configuration.
- User-provided connection parameters are not used in Public Demo mode.
- Missing or invalid demonstration dataset keys prevent database connections.
- Outside Public Demo mode, `demo_dataset_key` is optional and the standard stored connection configuration is used.

### Release

- Foundation: standard PostgreSQL data source.
- Production-ready Portfolio: predefined demonstration data sources.

---

## CatalogScope

### Definition

Represents the subset of database objects exposed to the AI engine.

The CatalogScope defines the exploration boundary of a Project.

### Responsibilities

- select accessible schemas;
- select accessible tables;
- limit the AI context;
- enforce the exploration perimeter.

### Main Attributes

- id
- selected_schemas
- selected_tables
- created_at
- updated_at

### Relationships

A CatalogScope:

- belongs to one Project;
- is used to build one KnowledgeCatalog.

### Business Rules

- At least one table must be selected.
- Objects outside the scope cannot be queried.
- Catalog regeneration preserves the existing CatalogScope.

### Release

MVP

---

## KnowledgeCatalog

### Definition

Represents the semantic representation of the selected database.

The Knowledge Catalog provides the business context used by the AI Query Engine.

### Responsibilities

- store discovered metadata;
- store semantic metadata;
- expose searchable business knowledge;
- provide context for question answering.

### Main Attributes

- id
- version
- status
- created_at
- updated_at
- last_regenerated_at

### Status Values

- pending
- building
- ready
- outdated
- failed

### Relationships

A KnowledgeCatalog:

- belongs to one Project;
- is built from one CatalogScope;
- contains one or more SchemaSnapshots;
- contains zero or more SemanticMetadata entries.

### Business Rules

- Technical metadata is generated automatically.
- Semantic metadata is generated automatically.
- The catalog cannot modify the source database.
- A project becomes Ready only when the catalog is Ready.
- Regenerating the catalog creates a new SchemaSnapshot.
- Business context is captured in the catalog snapshot and used during semantic enrichment and SQL generation.
- Failed regeneration preserves the previously active catalog and its business context.

### Release

Foundation, then MVP enrichment

---

## SchemaSnapshot

### Definition

Represents an immutable snapshot of the selected database structure.

Snapshots allow AskMyData to detect schema evolution over time.

### Main Attributes

- id
- version
- schema_hash
- captured_at
- raw_metadata

### Relationships

A SchemaSnapshot:

- belongs to one KnowledgeCatalog.

### Business Rules

- Snapshots are immutable.
- Every catalog regeneration creates a new snapshot.
- Only one snapshot is considered current.

### Release

MVP

---

## SemanticMetadata

### Definition

Represents business knowledge associated with database objects.

SemanticMetadata is generated automatically from the discovered database structure to enrich technical metadata with business-oriented context.

### Examples

- semantic descriptions;
- business synonyms.

### Main Attributes

- id
- target_type
- target_identifier
- description
- synonyms
- created_at
- updated_at

### Relationships

SemanticMetadata:

- belongs to one KnowledgeCatalog.

### Business Rules

- Semantic metadata supplements technical metadata.
- Semantic metadata is generated automatically.
- It never modifies the source schema.
- Catalog regeneration generates semantic metadata from the current source schema within the existing CatalogScope, using business context when available.

### Release

MVP

---

## Conversation

### Definition

Represents the history of interactions between a user and a Project.

A Conversation provides the contextual information required for follow-up questions.

### Responsibilities

- store exchanged messages;
- preserve conversational context;
- group QuestionRuns.

### Main Attributes

- id
- status
- created_at
- updated_at
- archived_at

### Status Values

- active
- archived

### Relationships

A Conversation:

- belongs to one Project;
- contains zero or more Messages;
- contains zero or more QuestionRuns.

### Business Rules

- A Project may contain multiple Conversations.
- Conversation context is isolated between Conversations within the same Project.
- Previous messages may be used as conversational context.
- Only a limited amount of recent context is sent to the AI engine.
- Archived conversations cannot receive new messages.

### Release

MVP

---

## Message

### Definition

Represents one message exchanged during a Conversation.

Messages are ordered chronologically.

### Main Attributes

- id
- role
- content
- language
- sequence_number
- created_at

### Role Values

- user
- assistant
- system
- tool
- error

### Relationships

A Message:

- belongs to one Conversation;
- may initiate one QuestionRun.

### Business Rules

- Messages are immutable after creation.
- Hidden prompts are never stored as user-visible messages.
- Hidden model reasoning is never exposed.
- Clarification requests are assistant messages.

### Release

MVP

---

## QuestionRun

### Definition

Represents one execution of the AI query pipeline.

A QuestionRun begins when a user submits a question and ends when the application produces a final answer, rejects the request or encounters a failure.

Unlike a Message, a QuestionRun represents processing rather than conversation.

### Responsibilities

- coordinate one question execution;
- track execution status;
- record execution metrics;
- link user input to generated output.

### Main Attributes

- id
- status
- started_at
- completed_at
- latency_ms
- model_name
- prompt_tokens
- completion_tokens
- estimated_cost
- row_count
- error_code
- error_message

### Status Values

- pending
- running
- needs_clarification
- completed
- failed
- rejected
- abandoned

### Relationships

A QuestionRun:

- belongs to one Project;
- may belong to one Conversation in the MVP;
- may start from one user Message in the MVP;
- may produce one assistant Message in the MVP;
- contains zero or more ExecutionTraces.

### Business Rules

- Only ready Projects may execute QuestionRuns.
- Generated SQL must always be validated before execution.
- Only read-only queries may be executed.
- Clarification exchanges remain attached to the same QuestionRun.
- Failed and rejected executions remain traceable.
- Unsupported answers must never be presented as reliable.

### Release

Foundation

---

## ExecutionTrace

### Definition

Represents one technical step executed during a QuestionRun.

Execution traces are intended for traceability, diagnostics and testing.

They are not part of the user conversation.

### Responsibilities

- record pipeline execution;
- measure execution duration;
- store technical diagnostics;
- support debugging.

### Main Attributes

- id
- step
- status
- started_at
- completed_at
- duration_ms
- technical_metadata
- error_code
- error_message

### Example Steps

- intent analysis
- context selection
- query planning
- SQL generation
- SQL validation
- query execution
- result validation
- answer generation

### Relationships

An ExecutionTrace:

- belongs to one QuestionRun.

### Business Rules

- Execution traces are never exposed directly to end users.
- Sensitive information must never be stored.
- Generated SQL and its validation outcome may be stored in the SQL validation trace technical metadata for diagnostics and observability.
- Hidden prompts are never recorded.
- Hidden model reasoning is never recorded.
- Execution traces support traceability and debugging.

### Release

Foundation

---

# 5. Domain Services

The following concepts represent domain behavior rather than persistent entities.

They encapsulate business logic and coordinate interactions between domain entities.

Their technical implementation is described in the application architecture documentation.

---

## Usage Limit Service

### Definition

Enforces account-level resource protection rules in Public Demo mode.

### Responsibilities

- determine whether a user may create another project;
- validate question length;
- reserve daily question usage;
- reserve daily catalog generation and regeneration usage;
- reject operations exceeding configured limits;
- preserve usage accounting independently of project lifecycle.

This service does not execute questions, generate catalogs or
communicate with external LLM providers.

---

## Connector

### Definition

Provides a common interface for interacting with external data sources.

### Responsibilities

- validate database connections;
- discover database schemas;
- execute validated read-only queries.

### Initial Implementation

- PostgreSQL Connector

---

## Knowledge Builder

### Definition

Builds and regenerates the Knowledge Catalog.

### Responsibilities

- discover technical metadata within the CatalogScope;
- generate SchemaSnapshots;
- generate SemanticMetadata automatically;
- build the current KnowledgeCatalog.

---

## Question Orchestrator

### Definition

Coordinates the complete AI query workflow.

It orchestrates the different domain services without implementing all their logic directly.

### Responsibilities

- coordinate QuestionRuns;
- invoke specialized services;
- manage execution flow.

---

## Intent Analyzer

### Definition

Determines the user's intent before query generation.

### Responsibilities

- detect ambiguous questions;
- detect unsupported requests;
- determine whether clarification is required.

---

## Context Builder

### Definition

Builds the contextual information required by the AI engine.

### Responsibilities

- retrieve KnowledgeCatalog information;
- retrieve SemanticMetadata;
- retrieve conversation context;
- prepare the final prompt context.

---

## Query Planner

### Definition

Transforms the user intent into an execution plan.

### Responsibilities

- identify required entities;
- determine the expected query strategy;
- prepare SQL generation.

---

## Query Generator

### Definition

Generates a read-only SQL query from the execution plan.

### Responsibilities

- generate SQL;
- respect catalog boundaries;
- produce source-specific queries.

---

## Query Validator

### Definition

Validates generated SQL before execution.

### Responsibilities

- verify syntax;
- reject forbidden statements;
- enforce read-only execution;
- verify catalog scope.

---

## Query Executor

### Definition

Executes validated SQL through the configured Connector.

### Responsibilities

- execute approved queries;
- retrieve results;
- capture execution metrics.

---

## Result Validator

### Definition

Determines whether the query result is sufficient to answer the user's question.

### Responsibilities

- validate returned data;
- detect empty or inconsistent results;
- prevent unsupported answers.

---

## Answer Generator

### Definition

Produces the final natural language response.

### Responsibilities

- generate the final answer;
- summarize results;
- explain limitations when necessary.

---

# 6. Main Relationships

The relationships and cardinalities between the main domain entities are represented in the domain overview diagram:

- PlantUML source: [`diagrams/src/domain-model.puml`](diagrams/src/domain-model.puml)
- Generated diagram: [`diagrams/generated/AskMyData_Domain_Model.svg`](diagrams/generated/AskMyData_Domain_Model.svg)

The diagram is the reference representation of the domain relationships. Entity definitions and business rules remain documented in this file.

---

# 7. Main Business Rules

## Project

1. A Project is the central exploration workspace.
2. A Project belongs to exactly one User.
3. A Project contains at most one DataSource in the MVP.
4. A Project becomes **Ready** only after successful Knowledge Catalog generation.
5. Archived Projects cannot execute new questions.

---

## Data Exploration

6. PostgreSQL is the only supported connector in the MVP.
7. The external database always remains the source of truth.
8. AskMyData never modifies the external database.
9. Only database objects included in the CatalogScope may be queried.

---

## AI Query Engine

10. Every generated query must be validated before execution.
11. Only read-only queries may be executed.
12. Unsupported or unsafe queries must be rejected.
13. The application must never present unsupported answers as reliable.

---

## Knowledge Catalog

14. Technical metadata is generated automatically.
15. Semantic metadata is generated automatically.
16. Regenerating the catalog creates a new SchemaSnapshot.
17. Catalog regeneration preserves the existing CatalogScope.

---

## Security

18. Users may access only their own Projects.
19. Connection credentials are always encrypted.
20. Secrets must never be exposed.
21. Hidden prompts and hidden model reasoning are never exposed.

---

## Traceability

22. Every QuestionRun remains traceable.
23. Failed executions are preserved.
24. Rejected executions are preserved.
25. Execution traces are separate from user-visible conversations.

---

## Public Demo Resource Protection

26. Usage limits apply exclusively in Public Demo mode.
27. All existing projects count towards the user's project limit.
28. Daily usage is accounted for independently for each user.
29. Catalog generation and regeneration share a daily quota.
30. Failed execution attempts remain counted.
31. Questions exceeding the configured maximum length are rejected
    without consuming the daily question quota.
32. Daily quotas renew at the beginning of each UTC calendar day.
33. Project deletion does not reset daily usage.

---

# 8. Explicitly Deferred Concepts

The following concepts are intentionally excluded from the current domain model.

They may be introduced in future releases without changing the core architecture.

## Collaboration

- shared projects;
- project members;
- organizations;
- advanced permissions.

---

## Data Sources

- multiple data sources per project;
- non-SQL databases;
- file connectors;
- cloud warehouses.

---

## AI Features

- autonomous agents;
- scheduled analyses;
- automatic insights;
- report generation.

---

## Analytics

- dashboards;
- charts;
- exports;
- scheduled reports.

---

## Platform

The following platform concepts remain outside the current portfolio roadmap:

- billing;
- commercial subscription plans and quotas;
- API key management;
- advanced usage accounting.

The Public Demo v1 implements minimal configurable usage limits
required to protect application and AI resources.

Daily usage is persisted through DailyUsage records and enforced
by the Usage Limit Service.

Commercial quotas, subscription management, token-based billing
and advanced cost accounting remain outside the current portfolio
roadmap.

---

## Knowledge Catalog

The following catalog capabilities are deferred beyond the MVP:

- manual semantic metadata editing;
- manual business synonym management;
- schema change conflict resolution;
- advanced schema version comparison.

---

# 9. Domain Model Summary

The domain revolves around a single aggregate root: **Project**.

A Project represents a complete data exploration workspace containing:

- one DataSource;
- one CatalogScope;
- one KnowledgeCatalog;
- multiple Conversations;
- QuestionRuns;
- ExecutionTraces;

The Knowledge Catalog provides semantic understanding of the selected database.

QuestionRuns orchestrate AI-assisted exploration while ExecutionTraces ensure observability and traceability.

DailyUsage records support account-level resource protection
independently of the Project aggregate in Public Demo mode.

This model deliberately separates:

- business concepts;
- technical implementation;
- infrastructure concerns.

This separation enables the application to evolve without coupling the domain model to specific frameworks or AI providers.