"""Versioned Flows documents, owned by the thread and outside its sandbox.

The private ledger follows native thread deletion. A gateway thread-operation
reservation serializes writes with runs and deletion. SQLite also enforces
unique actions and immutable revisions across worker processes.
"""

import hashlib
import json
import os
import sqlite3
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.gateway.flows_export import render_deck
from deerflow.config.paths import get_paths
from deerflow.uploads.manager import list_files_in_dir
from deerflow.utils.thread_id import ThreadId

Text = Annotated[str, StringConstraints(max_length=8192)]
Id = Annotated[str, StringConstraints(pattern=r"^[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[1-8][a-fA-F0-9]{3}-[89abAB][a-fA-F0-9]{3}-[a-fA-F0-9]{12}$")]
Kind = Literal["review", "commission", "deck"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Section(StrictModel):
    id: Id
    title: Text
    body: Text


class Deck(StrictModel):
    sections: list[Section] = Field(max_length=100)


class Parameter(StrictModel):
    id: Id
    name: Text
    method: Text
    conditions: Text
    standard: Text
    criterion: Text


class Sample(StrictModel):
    id: Id
    name: Text
    category: Text
    quantity: Text
    batch: Text
    parameters: list[Parameter] = Field(max_length=200)


class Commission(StrictModel):
    project: Text
    client: Text
    source: Text
    samples: list[Sample] = Field(max_length=200)


class ReviewFile(StrictModel):
    id: Id
    name: Text
    role: Text
    pages: Text
    relation: Text


class Issue(StrictModel):
    id: Id
    title: Text
    source: Text
    comparison: Text
    basis: Text
    notes: Text


class Review(StrictModel):
    files: list[ReviewFile] = Field(max_length=100)
    notes: Text
    issues: list[Issue] = Field(max_length=500)


class Mutation(StrictModel):
    thread_id: ThreadId
    id: UUID
    request_id: UUID
    base_revision: int = Field(ge=0, le=2**31 - 1, strict=True)
    action: Literal["save", "restore", "generate"]
    kind: Kind
    title: str = Field(min_length=1, max_length=256, pattern=r"\S")
    content: Deck | Commission | Review
    restore_revision: int | None = Field(default=None, ge=1, le=2**31 - 1, strict=True)

    @model_validator(mode="after")
    def check_content(self):
        if not isinstance(self.content, {"deck": Deck, "commission": Commission, "review": Review}[self.kind]):
            raise ValueError("文稿类型与内容不匹配")
        if self.action == "generate" and self.kind != "deck":
            raise ValueError("只有演示文稿支持生成")
        if (self.action == "restore") != (self.restore_revision is not None):
            raise ValueError("恢复操作需要指定版本")
        if len(self.content.model_dump_json().encode()) > 256 * 1024:
            raise ValueError("文稿超过大小限制")
        groups = []
        if isinstance(self.content, Deck):
            groups = [self.content.sections]
        elif isinstance(self.content, Commission):
            groups = [self.content.samples, *(s.parameters for s in self.content.samples)]
        else:
            groups = [self.content.files, self.content.issues]
            if len({f.name for f in self.content.files}) != len(self.content.files):
                raise ValueError("同一文件只能添加一次")
        if any(len({item.id for item in group}) != len(group) for group in groups):
            raise ValueError("同组内条目标识重复")
        return self


_SCHEMA = """
CREATE TABLE IF NOT EXISTS revisions (
    document TEXT NOT NULL,
    revision INTEGER NOT NULL,
    request_id TEXT NOT NULL UNIQUE,
    digest TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    PRIMARY KEY(document, revision)
)
"""


def _safe(directory: Path, root: Path) -> Path:
    if directory.is_symlink() or not directory.resolve().is_relative_to(root.resolve()):
        raise HTTPException(403, "工作区路径不可用")
    return directory


def _publish(directory: Path, name: str, data: bytes, rollback: ExitStack) -> dict:
    """Never overwrite a previous version. Reuse exact bytes after a crash."""
    path = directory / name
    digest = hashlib.sha256(data).hexdigest()
    try:
        with path.open("xb") as out:
            rollback.callback(path.unlink, missing_ok=True)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
    except FileExistsError:
        if path.is_symlink() or not path.is_file() or path.stat().st_size != len(data) or path.read_bytes() != data:
            raise HTTPException(409, "成果文件已存在，请核对现有版本") from None
    return {"name": name, "path": f"/mnt/user-data/outputs/{name}", "size": len(data), "sha256": digest}


class Workspace:
    def __init__(self, thread_id: str, owner: str):
        self.thread_id = thread_id
        paths = get_paths()
        owner_dir = _safe(paths.user_dir(owner), paths.base_dir)
        root = _safe(paths.thread_dir(thread_id, user_id=owner), owner_dir)
        _safe(paths.sandbox_user_data_dir(thread_id, user_id=owner), root)
        self.db = _safe(root / ".flows-ui.sqlite3", root)
        self.outputs = _safe(paths.sandbox_outputs_dir(thread_id, user_id=owner), root)
        self.uploads = _safe(paths.sandbox_uploads_dir(thread_id, user_id=owner), root)

    def _visible(self, snapshot: str) -> dict:
        doc = json.loads(snapshot)
        available = []
        for item in doc["artifacts"]:
            path = self.outputs / item["name"]
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size != item["size"]:
                    continue
                if hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]:
                    available.append({k: item[k] for k in ("name", "size", "path")})
            except OSError:
                continue
        if len(available) != len(doc["artifacts"]):
            doc["status"] = "ready"
        doc["artifacts"] = available
        return doc

    def documents(self, document_id: UUID | None = None) -> list[dict]:
        if not self.db.is_file():
            return []
        with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)) as conn:
            if document_id:
                rows = conn.execute("SELECT snapshot FROM revisions WHERE document=? ORDER BY revision DESC", (str(document_id),))
            else:
                rows = conn.execute("SELECT snapshot FROM revisions JOIN (SELECT document, MAX(revision) revision FROM revisions GROUP BY document) USING(document,revision)")
            return [self._visible(row[0]) for row in rows]

    def save(self, body: Mutation) -> dict:
        self.db.parent.mkdir(parents=True, exist_ok=True)
        with ExitStack() as rollback, closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute(_SCHEMA)
            conn.execute("BEGIN IMMEDIATE")
            request_id = str(body.request_id)
            document = str(body.id)
            digest = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
            hit = conn.execute("SELECT digest,snapshot FROM revisions WHERE request_id=?", (request_id,)).fetchone()
            if hit:
                if hit[0] != digest:
                    raise HTTPException(409, "请求编号与原操作不一致")
                return self._visible(hit[1])
            row = conn.execute("SELECT revision,snapshot FROM revisions WHERE document=? ORDER BY revision DESC LIMIT 1", (document,)).fetchone()
            if (row[0] if row else 0) != body.base_revision or (row and json.loads(row[1])["kind"] != body.kind):
                raise HTTPException(409, "当前版本已变化，请刷新后核对")
            revision = body.base_revision + 1
            artifacts = []
            title, content = body.title, body.content.model_dump(mode="json")
            if body.action == "restore":
                source = conn.execute("SELECT snapshot FROM revisions WHERE document=? AND revision=?", (document, body.restore_revision)).fetchone()
                if not source:
                    raise HTTPException(404, "找不到原版本")
                original = json.loads(source[0])
                title, content, artifacts = original["title"], original["content"], original["artifacts"]
            if body.kind == "review":
                uploads = {item["filename"] for item in list_files_in_dir(self.uploads)["files"]}
                if any(f["name"] not in uploads for f in content["files"]):
                    raise HTTPException(422, "选中的文件不在当前会话中")

            if body.action == "generate":
                if row:
                    previous = json.loads(row[1])
                    if previous["artifacts"] and previous["content"] == content and previous["title"] == title:
                        raise HTTPException(409, "当前版本已有成果，请在版本历史中查看")
                try:
                    pptx, markdown = render_deck(title, content["sections"])
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from None
                self.outputs.mkdir(parents=True, exist_ok=True)
                stem = f"Defly-{body.id.hex}-v{revision}-{body.request_id.hex[:8]}"
                artifacts = [_publish(self.outputs, f"{stem}.pptx", pptx, rollback), _publish(self.outputs, f"{stem}.md", markdown, rollback)]
            snapshot = json.dumps(
                dict(id=document, thread_id=self.thread_id, kind=body.kind, revision=revision, title=title, updated_at=datetime.now(UTC).isoformat(), content=content, artifacts=artifacts, status="delivered" if artifacts else "draft"),
                ensure_ascii=False,
            )
            conn.execute("INSERT INTO revisions VALUES(?,?,?,?,?)", (document, revision, request_id, digest, snapshot))
            result = self._visible(snapshot)
            conn.commit()
            rollback.pop_all()
            return result
