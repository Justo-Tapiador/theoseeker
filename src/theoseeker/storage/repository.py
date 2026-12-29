"""Repository layer: persistence facade used by the engine and the web app.

Keeps every persistence concern in one place, so the discovery engine and
the routes stay pure-logic. All JSON columns are marshalled here; callers
only ever see Pydantic models and plain dicts.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, delete, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from theoseeker.core.models import (
    DiscoveryEvent,
    GeneralizationCandidate,
    GuidanceInstruction,
    Hypothesis,
    Proof,
    ProofStep,
    Theorem,
    TheoremStatus,
    ValidationResult,
    ValidationStatus,
)
from theoseeker.storage.database import (
    Base,
    CandidateORM,
    DependencyORM,
    DiscoveryORM,
    EventORM,
    ExperimentORM,
    ProjectORM,
    ProofORM,
    TaskORM,
    TheoremORM,
    ValidationORM,
    migrate_sqlite,
)

_TEXT_STATUS = {s.value for s in TheoremStatus}
_VALID_STATUS = {s.value for s in ValidationStatus}


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def _dump(data) -> str:
    return json.dumps(data if data is not None else {}, ensure_ascii=False)


def _loads(text: str, default: Any) -> Any:
    try:
        return json.loads(text) if text else default
    except json.JSONDecodeError:
        return default


class Repository:
    """All persistence operations of TheoSeeker."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        if database_url.startswith("sqlite:///"):
            db_path = Path(database_url.removeprefix("sqlite:///"))
            db_path.parent.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine = create_engine(database_url, future=True, connect_args=connect_args)
        self.SessionLocal = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)
        Base.metadata.create_all(self.engine)
        self.migrations_applied: list[str] = migrate_sqlite(self.engine)

    # --- generic session ----------------------------------------------------

    def session(self) -> Session:
        return self.SessionLocal()

    # --- projects -----------------------------------------------------------

    def create_project(
        self,
        *,
        name: str,
        domain: str,
        description: str = "",
        subdomain: str = "",
        input_dir: str = "examples/real_analysis",
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        project_id = _uid("PRJ")
        with self.session() as db:
            db.add(
                ProjectORM(
                    id=project_id,
                    name=name,
                    description=description,
                    domain=domain,
                    subdomain=subdomain,
                    input_dir=input_dir,
                    config_json=_dump(config or {}),
                )
            )
            db.commit()
        return self.get_project(project_id)

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        with self.session() as db:
            row = db.get(ProjectORM, project_id)
            if row is None:
                return None
            return {
                "id": row.id,
                "name": row.name,
                "description": row.description,
                "domain": row.domain,
                "subdomain": row.subdomain,
                "input_dir": row.input_dir,
                "config": _loads(row.config_json, {}),
                "status": row.status,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }

    def list_projects(self) -> list[dict[str, Any]]:
        with self.session() as db:
            rows = db.execute(select(ProjectORM).order_by(ProjectORM.created_at)).scalars()
            return [
                {
                    "id": r.id,
                    "name": r.name,
                    "domain": r.domain,
                    "subdomain": r.subdomain,
                    "status": r.status,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ]

    def update_project(self, project_id: str, **fields) -> bool:
        with self.session() as db:
            row = db.get(ProjectORM, project_id)
            if row is None:
                return False
            for key, value in fields.items():
                if key == "config":
                    row.config_json = _dump(value)
                elif hasattr(row, key):
                    setattr(row, key, value)
            db.commit()
            return True

    def delete_project(self, project_id: str) -> bool:
        """Delete a project and everything it owns: experiments, tasks, events,
        theorems (with their proofs), candidates (with validations), discoveries
        and the dependency edges between its theorems."""
        with self.session() as db:
            row = db.get(ProjectORM, project_id)
            if row is None:
                return False
            theorem_ids = list(
                db.execute(select(TheoremORM.id).where(TheoremORM.project_id == project_id)).scalars()
            )
            if theorem_ids:
                db.execute(
                    delete(DependencyORM).where(
                        or_(
                            DependencyORM.source_id.in_(theorem_ids),
                            DependencyORM.target_id.in_(theorem_ids),
                        )
                    )
                )
            db.delete(row)  # ORM cascades cover the rest
            db.commit()
            return True

    # --- experiments --------------------------------------------------------

    def create_experiment(
        self,
        *,
        project_id: str,
        name: str,
        description: str = "",
        max_generations: int = 1,
        autonomy_mode: str = "supervised",
    ) -> dict[str, Any]:
        experiment_id = _uid("EXP")
        with self.session() as db:
            db.add(
                ExperimentORM(
                    id=experiment_id,
                    project_id=project_id,
                    name=name,
                    description=description,
                    max_generations=max_generations,
                    autonomy_mode=autonomy_mode,
                )
            )
            db.commit()
        return self.get_experiment(experiment_id)

    def get_experiment(self, experiment_id: str) -> dict[str, Any] | None:
        with self.session() as db:
            row = db.get(ExperimentORM, experiment_id)
            if row is None:
                return None
            return {
                "id": row.id,
                "project_id": row.project_id,
                "name": row.name,
                "description": row.description,
                "max_generations": row.max_generations,
                "autonomy_mode": row.autonomy_mode,
                "guidance": [GuidanceInstruction(**g) for g in _loads(row.guidance_json, [])],
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }

    def list_experiments(self, project_id: str) -> list[dict[str, Any]]:
        with self.session() as db:
            rows = db.execute(select(ExperimentORM).where(ExperimentORM.project_id == project_id)).scalars()
            return [
                {
                    "id": r.id,
                    "project_id": r.project_id,
                    "name": r.name,
                    "max_generations": r.max_generations,
                    "autonomy_mode": r.autonomy_mode,
                }
                for r in rows
            ]

    def add_guidance(self, experiment_id: str, text: str) -> None:
        with self.session() as db:
            row = db.get(ExperimentORM, experiment_id)
            if row is None:
                return
            items = _loads(row.guidance_json, [])
            items.append(GuidanceInstruction(text=text).model_dump())
            row.guidance_json = _dump(items)
            db.commit()

    def pending_guidance(self, experiment_id: str) -> list[GuidanceInstruction]:
        experiment = self.get_experiment(experiment_id)
        if not experiment:
            return []
        return [g for g in experiment["guidance"] if not g.applied]

    def mark_guidance_applied(self, experiment_id: str, text: str) -> None:
        with self.session() as db:
            row = db.get(ExperimentORM, experiment_id)
            if row is None:
                return
            items = _loads(row.guidance_json, [])
            for item in items:
                if item.get("text") == text:
                    item["applied"] = True
            row.guidance_json = _dump(items)
            db.commit()

    # --- tasks ---------------------------------------------------------------

    def create_task(self, *, experiment_id: str) -> dict[str, Any]:
        task_id = _uid("TASK")
        with self.session() as db:
            db.add(TaskORM(id=task_id, experiment_id=experiment_id, status="CREATED"))
            db.commit()
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self.session() as db:
            row = db.get(TaskORM, task_id)
            if row is None:
                return None
            return {
                "id": row.id,
                "experiment_id": row.experiment_id,
                "status": row.status,
                "current_stage": row.current_stage,
                "progress": row.progress,
                "generation": row.generation,
                "checkpoint": _loads(row.checkpoint_json, {}),
                "error": row.error,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            }

    def list_tasks(self, experiment_id: str) -> list[dict[str, Any]]:
        with self.session() as db:
            rows = db.execute(select(TaskORM).where(TaskORM.experiment_id == experiment_id)).scalars()
            return [
                {
                    "id": r.id,
                    "experiment_id": r.experiment_id,
                    "status": r.status,
                    "progress": r.progress,
                    "generation": r.generation,
                    "current_stage": r.current_stage,
                }
                for r in rows
            ]

    def set_task_status(self, task_id: str, status: str) -> None:
        with self.session() as db:
            row = db.get(TaskORM, task_id)
            if row is not None:
                row.status = status
                db.commit()

    def update_task(
        self,
        task_id: str,
        *,
        status: str | None = None,
        current_stage: str | None = None,
        progress: float | None = None,
        generation: int | None = None,
        checkpoint: dict | None = None,
        error: str | None = None,
    ) -> None:
        with self.session() as db:
            row = db.get(TaskORM, task_id)
            if row is None:
                return
            if status is not None:
                row.status = status
            if current_stage is not None:
                row.current_stage = current_stage
            if progress is not None:
                row.progress = progress
            if generation is not None:
                row.generation = generation
            if checkpoint is not None:
                row.checkpoint_json = _dump(checkpoint)
            if error is not None:
                row.error = error
            db.commit()

    def save_task_checkpoint(self, task_id: str, checkpoint: dict) -> None:
        self.update_task(task_id, checkpoint=checkpoint)

    # --- events --------------------------------------------------------------

    def add_event(self, task_id: str, event: DiscoveryEvent) -> None:
        with self.session() as db:
            db.add(
                EventORM(
                    task_id=task_id,
                    kind=event.kind,
                    message=event.message,
                    payload_json=_dump(event.payload),
                )
            )
            db.commit()

    def recent_events(self, *, limit: int = 8) -> list[dict[str, Any]]:
        """Most recent events across all tasks, with project names, in one round trip."""
        with self.session() as db:
            rows = db.execute(
                select(EventORM, TaskORM.experiment_id, ExperimentORM.project_id, ProjectORM.name)
                .join(TaskORM, EventORM.task_id == TaskORM.id)
                .join(ExperimentORM, TaskORM.experiment_id == ExperimentORM.id)
                .join(ProjectORM, ExperimentORM.project_id == ProjectORM.id)
                .order_by(EventORM.id.desc())
                .limit(limit)
            ).all()
            return [
                {
                    "kind": ev.kind,
                    "message": ev.message,
                    "payload": _loads(ev.payload_json, {}),
                    "created_at": ev.created_at.isoformat() if ev.created_at else None,
                    "task_id": ev.task_id,
                    "project_name": project_name,
                }
                for ev, _exp_id, _proj_id, project_name in reversed(rows)
            ]

    def list_events(self, task_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
        with self.session() as db:
            rows = db.execute(
                select(EventORM).where(EventORM.task_id == task_id).order_by(EventORM.id.desc()).limit(limit)
            ).scalars()
            return [
                {
                    "kind": r.kind,
                    "message": r.message,
                    "payload": _loads(r.payload_json, {}),
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in reversed(list(rows))
            ]

    # --- theorems & proofs ---------------------------------------------------

    def save_theorem(
        self, theorem: Theorem, *, project_id: str | None = None, candidate_id: str | None = None
    ) -> str:
        # Hypotheses are stored with their necessity flag (v0.1 stored bare strings).
        hypotheses = [h.model_dump() for h in theorem.hypotheses]
        with self.session() as db:
            db.merge(
                TheoremORM(
                    id=theorem.theorem_id,
                    name=theorem.name,
                    domain=theorem.domain,
                    statement=theorem.statement,
                    hypotheses_json=_dump(hypotheses),
                    conclusion=theorem.conclusion,
                    status=theorem.status.value,
                    generation=theorem.generation,
                    sources_json=_dump(theorem.sources),
                    project_id=project_id,
                    candidate_id=candidate_id,
                )
            )
            db.commit()
        return theorem.theorem_id

    def apply_necessity(self, candidate_id: str, necessity: list[dict[str, Any]]) -> None:
        """Store what hypothesis weakening learned on the theorem a candidate became.

        Hypotheses shown ``redundant`` get ``necessary = False``; those shown
        ``necessary`` keep ``necessary = True``. Unknown/possibly-redundant
        leaves the provisional flag untouched.
        """
        with self.session() as db:
            row = (
                db.execute(select(TheoremORM).where(TheoremORM.candidate_id == candidate_id))
                .scalars()
                .first()
            )
            if row is None:
                return
            items = _loads(row.hypotheses_json, [])
            changed = False
            for record in necessity:
                status = record.get("status")
                if status not in {"necessary", "redundant"}:
                    continue
                for dropped in record.get("dropped", "").split("; "):
                    for item in items:
                        if isinstance(item, dict) and item.get("text") == dropped:
                            if item.get("necessary") != (status == "necessary"):
                                item["necessary"] = status == "necessary"
                                changed = True
            if changed:
                row.hypotheses_json = _dump(items)
                db.commit()

    def theorem_id_for_candidate(self, candidate_id: str) -> str | None:
        """The theorem a validated candidate became, if any."""
        with self.session() as db:
            row = (
                db.execute(select(TheoremORM.id).where(TheoremORM.candidate_id == candidate_id))
                .scalars()
                .first()
            )
            return row

    def fertility_of_many(self, theorem_ids: list[str]) -> dict[str, int]:
        """Fertility (outgoing dependency count) for several theorems in one query."""
        if not theorem_ids:
            return {}
        with self.session() as db:
            rows = db.execute(
                select(DependencyORM.source_id, func.count(DependencyORM.id))
                .where(DependencyORM.source_id.in_(theorem_ids))
                .group_by(DependencyORM.source_id)
            ).all()
            counts = dict(rows)
        return {tid: int(counts.get(tid, 0)) for tid in theorem_ids}

    def save_proof(self, proof: Proof) -> str:
        with self.session() as db:
            db.merge(
                ProofORM(
                    id=proof.proof_id,
                    theorem_id=proof.theorem_id,
                    original_text=proof.original_text,
                    steps_json=_dump([s.model_dump() for s in proof.steps]),
                    missing_justifications_json=_dump(proof.missing_justifications),
                )
            )
            db.commit()
        return proof.proof_id

    def get_proof(self, theorem_id: str) -> Proof | None:
        with self.session() as db:
            row = db.execute(select(ProofORM).where(ProofORM.theorem_id == theorem_id)).scalars().first()
            if row is None:
                return None
            return Proof(
                proof_id=row.id,
                theorem_id=row.theorem_id,
                original_text=row.original_text,
                steps=[ProofStep(**s) for s in _loads(row.steps_json, [])],
                missing_justifications=_loads(row.missing_justifications_json, []),
            )

    def list_proofs(self) -> list[Proof]:
        """Every stored proof with at least one decomposed step, newest first."""
        with self.session() as db:
            rows = db.execute(select(ProofORM).order_by(ProofORM.created_at.desc())).scalars()
            proofs = []
            for row in rows:
                steps = _loads(row.steps_json, [])
                if not steps:
                    continue
                proofs.append(
                    Proof(
                        proof_id=row.id,
                        theorem_id=row.theorem_id,
                        original_text=row.original_text,
                        steps=[ProofStep(**s) for s in steps],
                        missing_justifications=_loads(row.missing_justifications_json, []),
                    )
                )
            return proofs

    def get_theorem(self, theorem_id: str) -> Theorem | None:
        with self.session() as db:
            row = db.get(TheoremORM, theorem_id)
            if row is None:
                return None
            return self._theorem_from_row(row)

    @staticmethod
    def _theorem_from_row(row: TheoremORM) -> Theorem:
        return Theorem(
            theorem_id=row.id,
            name=row.name,
            domain=row.domain,
            statement=row.statement,
            hypotheses=[
                Hypothesis(**h) if isinstance(h, dict) else Hypothesis(text=h)
                for h in _loads(row.hypotheses_json, [])
            ],
            conclusion=row.conclusion,
            status=TheoremStatus(row.status),
            generation=row.generation,
            sources=_loads(row.sources_json, []),
            project_id=row.project_id,
        )

    def list_theorems(self, *, project_id: str | None = None, status: str | None = None) -> list[Theorem]:
        with self.session() as db:
            stmt = select(TheoremORM).order_by(TheoremORM.created_at)
            if project_id is not None:
                stmt = stmt.where(TheoremORM.project_id == project_id)
            if status is not None:
                stmt = stmt.where(TheoremORM.status == status)
            rows = db.execute(stmt).scalars()
            return [self._theorem_from_row(r) for r in rows]

    def save_dependency(self, source_id: str, target_id: str, relation: str = "used_in_proof") -> None:
        with self.session() as db:
            db.add(DependencyORM(source_id=source_id, target_id=target_id, relation=relation))
            db.commit()

    def fertility_of(self, theorem_id: str) -> int:
        """Mathematical fertility: how many discovered results cite this theorem."""
        with self.session() as db:
            rows = db.execute(select(DependencyORM).where(DependencyORM.source_id == theorem_id)).scalars()
            return len(list(rows))

    # --- candidates & validations --------------------------------------------

    def save_candidate(self, candidate: GeneralizationCandidate, *, project_id: str | None = None) -> str:
        with self.session() as db:
            db.merge(
                CandidateORM(
                    id=candidate.candidate_id,
                    statement=candidate.statement,
                    hypotheses_json=_dump(candidate.hypotheses),
                    shared_structure=candidate.shared_structure,
                    source_theorems_json=_dump(candidate.source_theorems),
                    shared_nodes_json=_dump(candidate.shared_nodes),
                    generalization_level=candidate.generalization_level,
                    proof_strategy=candidate.proof_strategy,
                    generation=candidate.discovery_generation,
                    project_id=project_id,
                    approval_status=candidate.approval_status,
                    parent_candidate_id=candidate.parent_candidate_id,
                    weakening_of=candidate.weakening_of,
                    direction=candidate.direction,
                )
            )
            db.commit()
        return candidate.candidate_id

    def set_candidate_approval(self, candidate_id: str, status: str) -> bool:
        """Record a human decision (approved | rejected) on a pending candidate."""
        if status not in {"approved", "rejected"}:
            raise ValueError("approval status must be 'approved' or 'rejected'")
        with self.session() as db:
            row = db.get(CandidateORM, candidate_id)
            if row is None:
                return False
            row.approval_status = status
            db.commit()
            return True

    def supersede_pending_candidates(self, project_id: str) -> int:
        """Candidates left pending by an earlier (interrupted) run are superseded."""
        with self.session() as db:
            rows = (
                db.execute(
                    select(CandidateORM).where(
                        CandidateORM.project_id == project_id, CandidateORM.approval_status == "pending"
                    )
                )
                .scalars()
                .all()
            )
            for row in rows:
                row.approval_status = "superseded"
            db.commit()
            return len(rows)

    def candidate_approval_status(self, candidate_id: str) -> str:
        with self.session() as db:
            row = db.get(CandidateORM, candidate_id)
            return row.approval_status if row else ""

    def save_validation(self, result: ValidationResult) -> None:
        with self.session() as db:
            db.add(
                ValidationORM(
                    candidate_id=result.candidate_id,
                    structural_ok=result.structural_ok,
                    symbolic_ok=result.symbolic_ok,
                    numerical_ok=result.numerical_ok,
                    status=result.status.value,
                    refuted_by_json=_dump(result.refuted_by),
                    proof_steps_json=_dump([s.model_dump() for s in result.proof_steps]),
                    proof_complete=result.proof_complete,
                    lean_status=result.lean_status or "",
                    notes_json=_dump(result.notes),
                    witnesses_json=_dump(result.witnesses),
                    objections_json=_dump(result.objections),
                    directions_json=_dump(result.directions),
                    proof_origin=result.proof_origin,
                )
            )
            db.commit()

    def latest_validations(self, candidate_ids: list[str]) -> dict[str, dict[str, Any]]:
        """Latest validation per candidate in one query (no per-row sessions)."""
        if not candidate_ids:
            return {}
        with self.session() as db:
            rows = db.execute(
                select(ValidationORM)
                .where(ValidationORM.candidate_id.in_(candidate_ids))
                .order_by(ValidationORM.id)
            ).scalars()
            latest: dict[str, ValidationORM] = {}
            for row in rows:
                latest[row.candidate_id] = row  # ascending id: last wins
            return {
                cid: {
                    "status": row.status,
                    "refuted_by": _loads(row.refuted_by_json, []),
                    "witnesses": _loads(row.witnesses_json, []),
                    "objections": _loads(row.objections_json, []),
                    "directions": _loads(row.directions_json, {}),
                    "proof_origin": row.proof_origin or "",
                    "proof_complete": row.proof_complete,
                    "notes": _loads(row.notes_json, []),
                }
                for cid, row in latest.items()
            }

    def candidate_validation_status(self, candidate_id: str) -> str:
        with self.session() as db:
            rows = db.execute(
                select(ValidationORM)
                .where(ValidationORM.candidate_id == candidate_id)
                .order_by(ValidationORM.id.desc())
            ).scalars()
            for row in rows:
                return row.status
        return "unverified"

    def list_candidates(
        self, *, project_id: str | None = None, approval_status: str | None = None
    ) -> list[dict[str, Any]]:
        with self.session() as db:
            stmt = select(CandidateORM).order_by(CandidateORM.created_at)
            if project_id is not None:
                stmt = stmt.where(CandidateORM.project_id == project_id)
            if approval_status is not None:
                stmt = stmt.where(CandidateORM.approval_status == approval_status)
            rows = list(db.execute(stmt).scalars())
            validations = self.latest_validations([r.id for r in rows])
            out = []
            for r in rows:
                validation = validations.get(r.id, {})
                out.append(
                    {
                        "id": r.id,
                        "statement": r.statement,
                        "hypotheses": _loads(r.hypotheses_json, []),
                        "shared_structure": r.shared_structure,
                        "source_theorems": _loads(r.source_theorems_json, []),
                        "generalization_level": r.generalization_level,
                        "generation": r.generation,
                        "proof_strategy": r.proof_strategy,
                        "approval_status": r.approval_status,
                        "parent_candidate_id": r.parent_candidate_id,
                        "weakening_of": r.weakening_of,
                        "direction": r.direction,
                        "validation_status": validation.get("status", "unverified"),
                        "refuted_by": validation.get("refuted_by", []),
                        "witnesses": validation.get("witnesses", []),
                        "objections": validation.get("objections", []),
                        "proof_origin": validation.get("proof_origin", ""),
                    }
                )
            return out

    # --- discoveries ledger ---------------------------------------------------

    def record_discovery(
        self,
        *,
        project_id: str,
        generation: int,
        kind: str,
        title: str,
        detail: dict[str, Any] | None = None,
        provenance: dict[str, Any] | None = None,
    ) -> None:
        with self.session() as db:
            db.add(
                DiscoveryORM(
                    project_id=project_id,
                    generation=generation,
                    kind=kind,
                    title=title,
                    detail_json=_dump(detail),
                    provenance_json=_dump(provenance),
                )
            )
            db.commit()

    def list_discoveries(self, project_id: str) -> list[dict[str, Any]]:
        with self.session() as db:
            rows = db.execute(
                select(DiscoveryORM)
                .where(DiscoveryORM.project_id == project_id)
                .order_by(DiscoveryORM.id.desc())
            ).scalars()
            return [
                {
                    "id": r.id,
                    "generation": r.generation,
                    "kind": r.kind,
                    "title": r.title,
                    "detail": _loads(r.detail_json, {}),
                    "provenance": _loads(r.provenance_json, {}),
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ]

    # --- dashboard stats -------------------------------------------------------

    def stats(self) -> dict[str, Any]:
        with self.session() as db:
            projects = len(db.execute(select(ProjectORM.id)).scalars().all())
            experiments = len(db.execute(select(ExperimentORM.id)).scalars().all())
            tasks_rows = db.execute(select(TaskORM.status)).scalars().all()
            theorems_rows = db.execute(select(TheoremORM.status)).scalars().all()
            candidates_rows = db.execute(select(CandidateORM.id)).scalars().all()
            discoveries = len(db.execute(select(DiscoveryORM.id)).scalars().all())
        running = sum(1 for s in tasks_rows if s == "RUNNING")
        queued = sum(1 for s in tasks_rows if s in {"CREATED", "QUEUED"})
        completed = sum(1 for s in tasks_rows if s == "COMPLETED")
        discovered = sum(1 for s in theorems_rows if s == TheoremStatus.DISCOVERED.value)
        return {
            "projects": projects,
            "experiments": experiments,
            "tasks_running": running,
            "tasks_queued": queued,
            "tasks_completed": completed,
            "theorems_known": len(theorems_rows),
            "theorems_discovered": discovered,
            "candidates": len(candidates_rows),
            "discoveries": discoveries,
        }
