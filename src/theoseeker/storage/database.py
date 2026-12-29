"""SQLAlchemy models: the mathematical memory of TheoSeeker.

The schema answers the questions the methodology demands:

* provenance — which theorems, shared nodes and generalizations produced a result;
* genealogy — which discovery generation, which experiment, which task;
* honesty — validation status vs. theorem status, refutations preserved;
* history — every experiment run and its partial results survives restarts.

SQLite keeps the first release dependency-free; the models are plain
SQLAlchemy 2.0, so migrating to PostgreSQL later is a URL change.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Columns added after v0.1. A v0.1 database is migrated in place on open
# (SQLite ``ALTER TABLE ... ADD COLUMN``); ``create_all`` alone never alters
# existing tables.
V012_COLUMNS: dict[str, dict[str, str]] = {
    "candidates": {
        "approval_status": "VARCHAR(20) DEFAULT 'not_required'",
        "parent_candidate_id": "VARCHAR(24)",
        "weakening_of": "VARCHAR(24)",
        "direction": "VARCHAR(20) DEFAULT ''",
    },
    "validations": {
        "witnesses_json": "TEXT DEFAULT '[]'",
        "objections_json": "TEXT DEFAULT '[]'",
        "directions_json": "TEXT DEFAULT '{}'",
        "proof_origin": "VARCHAR(20) DEFAULT ''",
    },
}


def migrate_sqlite(engine) -> list[str]:
    """Add any missing v0.2 columns to an existing SQLite database. Returns the applied DDL."""
    from sqlalchemy import text

    applied: list[str] = []
    if not str(engine.url).startswith("sqlite"):
        return applied
    with engine.begin() as conn:
        for table, columns in V012_COLUMNS.items():
            present = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}
            if not present:  # table does not exist yet: create_all will make it current
                continue
            for column, ddl in columns.items():
                if column not in present:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
                    applied.append(f"{table}.{column}")
    return applied


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _dump(data) -> str:
    return json.dumps(data if data is not None else {}, ensure_ascii=False)


def _load(text: str) -> dict:
    try:
        return json.loads(text) if text else {}
    except json.JSONDecodeError:
        return {}


class Base(DeclarativeBase):
    pass


class ProjectORM(Base):
    """A long-running mathematical investigation (e.g. 'Compactness in metric spaces')."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(60), index=True)
    subdomain: Mapped[str] = mapped_column(String(60), default="")
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    input_dir: Mapped[str] = mapped_column(String(500), default="examples/real_analysis")
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    experiments: Mapped[list[ExperimentORM]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    # v0.2: deleting a project removes everything it produced (v0.1 left
    # theorems, candidates and discoveries orphaned because SQLite does not
    # enforce foreign keys by default).
    theorems: Mapped[list[TheoremORM]] = relationship(back_populates="project", cascade="all, delete-orphan")
    candidates: Mapped[list[CandidateORM]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    discoveries: Mapped[list[DiscoveryORM]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class ExperimentORM(Base):
    """One concrete research line inside a project (e.g. 'Generalize Heine-Cantor')."""

    __tablename__ = "experiments"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    max_generations: Mapped[int] = mapped_column(Integer, default=1)
    autonomy_mode: Mapped[str] = mapped_column(String(20), default="supervised")
    guidance_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    project: Mapped[ProjectORM] = relationship(back_populates="experiments")
    tasks: Mapped[list[TaskORM]] = relationship(back_populates="experiment", cascade="all, delete-orphan")


class TaskORM(Base):
    """One execution of an experiment: pausable, resumable, guidable."""

    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="CREATED", index=True)
    current_stage: Mapped[str] = mapped_column(String(60), default="")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    generation: Mapped[int] = mapped_column(Integer, default=0)
    checkpoint_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    experiment: Mapped[ExperimentORM] = relationship(back_populates="tasks")
    events: Mapped[list[EventORM]] = relationship(back_populates="task", cascade="all, delete-orphan")


class EventORM(Base):
    """Activity log: AI activity, math activity, validation, task control."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # ai | math | validation | task
    message: Mapped[str] = mapped_column(Text)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    task: Mapped[TaskORM] = relationship(back_populates="events")


class TheoremORM(Base):
    """Known and discovered theorems, with genealogy."""

    __tablename__ = "theorems"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    name: Mapped[str] = mapped_column(String(300))
    domain: Mapped[str] = mapped_column(String(60), index=True)
    statement: Mapped[str] = mapped_column(Text)
    hypotheses_json: Mapped[str] = mapped_column(Text, default="[]")
    conclusion: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="known", index=True)
    generation: Mapped[int] = mapped_column(Integer, default=0)
    sources_json: Mapped[str] = mapped_column(Text, default="[]")
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), nullable=True, index=True)
    candidate_id: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    project: Mapped[ProjectORM | None] = relationship(back_populates="theorems")
    proofs: Mapped[list[ProofORM]] = relationship(back_populates="theorem", cascade="all, delete-orphan")


class ProofORM(Base):
    """Proofs and their decomposed steps (as JSON)."""

    __tablename__ = "proofs"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    theorem_id: Mapped[str] = mapped_column(ForeignKey("theorems.id"), index=True)
    original_text: Mapped[str] = mapped_column(Text, default="")
    steps_json: Mapped[str] = mapped_column(Text, default="[]")
    missing_justifications_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    theorem: Mapped[TheoremORM] = relationship(back_populates="proofs")


class DependencyORM(Base):
    """Logical relations between theorems (who uses whom)."""

    __tablename__ = "dependencies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("theorems.id"), index=True)
    target_id: Mapped[str] = mapped_column(ForeignKey("theorems.id"), index=True)
    relation: Mapped[str] = mapped_column(String(60), default="used_in_proof")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class CandidateORM(Base):
    """Conjectures proposed by the generalizer, with their validation state."""

    __tablename__ = "candidates"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    statement: Mapped[str] = mapped_column(Text)
    hypotheses_json: Mapped[str] = mapped_column(Text, default="[]")
    shared_structure: Mapped[str] = mapped_column(Text, default="")
    source_theorems_json: Mapped[str] = mapped_column(Text, default="[]")
    shared_nodes_json: Mapped[str] = mapped_column(Text, default="[]")
    generalization_level: Mapped[str] = mapped_column(String(30), default="structure")
    proof_strategy: Mapped[str] = mapped_column(Text, default="")
    generation: Mapped[int] = mapped_column(Integer, default=0)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    # v0.2
    approval_status: Mapped[str] = mapped_column(String(20), default="not_required", index=True)
    parent_candidate_id: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    weakening_of: Mapped[str | None] = mapped_column(String(24), nullable=True)
    direction: Mapped[str] = mapped_column(String(20), default="")

    project: Mapped[ProjectORM | None] = relationship(back_populates="candidates")
    validations: Mapped[list[ValidationORM]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )


class ValidationORM(Base):
    """Outcome of the validation gauntlet for one candidate."""

    __tablename__ = "validations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"), index=True)
    structural_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    symbolic_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    numerical_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="unverified", index=True)
    refuted_by_json: Mapped[str] = mapped_column(Text, default="[]")
    proof_steps_json: Mapped[str] = mapped_column(Text, default="[]")
    proof_complete: Mapped[bool] = mapped_column(Boolean, default=False)
    lean_status: Mapped[str] = mapped_column(String(30), default="")
    notes_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    # v0.2 evidence
    witnesses_json: Mapped[str] = mapped_column(Text, default="[]")
    objections_json: Mapped[str] = mapped_column(Text, default="[]")
    directions_json: Mapped[str] = mapped_column(Text, default="{}")
    proof_origin: Mapped[str] = mapped_column(String(20), default="")

    candidate: Mapped[CandidateORM] = relationship(back_populates="validations")


class DiscoveryORM(Base):
    """The discoveries ledger: every result TheoSeeker produced, refuted or proven."""

    __tablename__ = "discoveries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    generation: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(30))
    # theorem | conjecture | refuted | rejected | shared_node | equivalence
    title: Mapped[str] = mapped_column(String(300))
    detail_json: Mapped[str] = mapped_column(Text, default="{}")
    provenance_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    project: Mapped[ProjectORM | None] = relationship(back_populates="discoveries")
