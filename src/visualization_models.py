"""Structured provider and API contracts for ClearClause Atlas."""

import re
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Language = Literal["English", "Hindi", "Marathi"]
Category = Literal["document", "party", "right", "obligation", "definition", "finance",
                   "restriction", "topic", "exception", "timing", "penalty", "termination"]
Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,32}$")]
Label = Annotated[str, StringConstraints(min_length=1, max_length=100)]
Summary = Annotated[str, StringConstraints(min_length=1, max_length=320)]
Quote = Annotated[str, StringConstraints(min_length=16, max_length=320)]
Evidence = TypeVar("Evidence")
MAX_NODES = 48


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AtlasRequest(Contract):
    document_id: UUID
    conversation_id: UUID
    language: Language = "English"

    @field_validator("language", mode="before")
    @classmethod
    def normalize_language(cls, value):
        return (value.strip().title() or "English") if isinstance(value, str) else value


class ExpandRequest(AtlasRequest):
    node_id: Identifier


class EvidenceReference(Contract):
    id: Annotated[str, StringConstraints(pattern=r"^S[1-9][0-9]*$")]
    quote: Quote


class SourceCitation(Contract):
    id: str
    document_id: UUID
    chunk_id: str
    source: str
    page: int | None = Field(default=None, ge=1)
    source_type: Literal["pdf", "web"]
    source_url: str | None = None
    title: str | None = None
    heading: str | None = None
    excerpt: Quote

    @model_validator(mode="after")
    def check_location(self):
        if self.source_type == "pdf" and self.page is None:
            raise ValueError("PDF evidence must have a page")
        if self.source_type == "web" and not (self.source_url or "").startswith("https://"):
            raise ValueError("Web evidence must have a source URL")
        return self


class Supported(Contract, Generic[Evidence]):
    citations: list[Evidence] = Field(min_length=1, max_length=2)


class TopicDetail(Supported[Evidence]):
    question: Label
    answer: Summary


class DraftNode(Supported[EvidenceReference]):
    id: Identifier
    label: Label
    category: Category
    description: Summary
    takeaway: Summary
    details: list[TopicDetail[EvidenceReference]] = Field(default_factory=list, max_length=2)
    parent_id: Identifier | None
    clause: Label | None
    expandable: bool

    @field_validator("label")
    @classmethod
    def require_topic_label(cls, value):
        if re.fullmatch(
            r"(?:page\s+\d+\s*[-–—·:,]?\s*)?(?:(?:excerpt|passage|chunk|source)\s*\d*|page\s+\d+)",
            value, flags=re.I,
        ):
            raise ValueError("A topic label must identify a document subject")
        return value


class DraftLink(Supported[EvidenceReference]):
    source_id: Identifier
    target_id: Identifier
    relationship: Label


class TimelineEvent(Supported[Evidence]):
    title: Label
    timing_type: Literal["absolute", "relative"]
    timing: Label
    description: Summary


class BranchDraft(Contract):
    nodes: list[DraftNode] = Field(max_length=18)
    links: list[DraftLink] = Field(max_length=8)


class InitialDraft(BranchDraft):
    title: Label
    summary: Summary
    citations: list[EvidenceReference] = Field(min_length=1, max_length=2)
    timeline: list[TimelineEvent[EvidenceReference]] = Field(max_length=5)


class AtlasNode(Supported[SourceCitation]):
    id: Identifier
    label: Label
    category: Category
    description: Summary
    takeaway: Summary | None = None
    details: list[TopicDetail[SourceCitation]] = Field(default_factory=list, max_length=2)
    parent_id: Identifier | None = None
    clause: Label | None = None
    expansion: Literal["available", "complete", "exhausted"] = "complete"


class AtlasEdge(Contract):
    id: Identifier
    source_id: Identifier
    target_id: Identifier
    relationship: Label | None = None
    type: Literal["group", "legal"]
    citations: list[SourceCitation] = Field(default_factory=list, max_length=2)


class Coverage(Contract):
    selected_chunks: int = Field(ge=1)
    total_chunks: int = Field(ge=1)
    selected_pages: int = Field(ge=0)
    total_pages: int = Field(ge=0)


class AtlasGraph(Contract):
    document_id: UUID
    language: Language
    schema_version: int
    root_id: Identifier
    nodes: list[AtlasNode] = Field(min_length=1, max_length=MAX_NODES)
    edges: list[AtlasEdge] = Field(max_length=MAX_NODES + 24)
    timeline: list[TimelineEvent[SourceCitation]] = Field(max_length=5)
    coverage: Coverage
    verification: Literal["full", "partial"] = "full"

    @model_validator(mode="after")
    def check_graph(self):
        nodes = {node.id: node for node in self.nodes}
        root = nodes.get(self.root_id)
        if len(nodes) != len(self.nodes) or root is None or root.parent_id is not None:
            raise ValueError("Invalid graph root or duplicate node IDs")
        expected = set()
        for node in self.nodes:
            if node.id != self.root_id:
                expected.add((node.parent_id, node.id))
            visited = set()
            cursor = node
            while cursor.id != self.root_id:
                if cursor.id in visited or cursor.parent_id not in nodes or len(visited) >= 8:
                    raise ValueError("Invalid or excessively deep hierarchy")
                visited.add(cursor.id)
                cursor = nodes[cursor.parent_id]

        ids = set()
        links = set()
        groups = set()
        for edge in self.edges:
            pair = (edge.source_id, edge.target_id)
            if (edge.id in ids or edge.source_id not in nodes or edge.target_id not in nodes
                    or edge.source_id == edge.target_id or (edge.type, pair) in links):
                raise ValueError("Invalid or duplicate edge")
            ids.add(edge.id)
            links.add((edge.type, pair))
            if edge.type == "group":
                if edge.citations or edge.relationship:
                    raise ValueError("Grouping edges describe hierarchy only")
                groups.add(pair)
            elif not edge.citations or not edge.relationship:
                raise ValueError("A legal link must have a label and evidence")
        if groups != expected:
            raise ValueError("Grouping edges must match the hierarchy")
        details = [detail for node in self.nodes for detail in node.details]
        for item in [*self.nodes, *self.edges, *self.timeline, *details]:
            if any(citation.document_id != self.document_id for citation in item.citations):
                raise ValueError("Evidence belongs to a different document")
        if (self.coverage.selected_chunks > self.coverage.total_chunks
                or self.coverage.selected_pages > self.coverage.total_pages):
            raise ValueError("Invalid coverage")
        return self


class Attempt(Contract):
    provider: Literal["cloudflare"]
    code: str


class AtlasResult(Contract):
    provider_used: Literal["cloudflare"] | None = None
    attempts: list[Attempt] = Field(default_factory=list, max_length=2)
    graph: AtlasGraph
    requests_used: int = Field(ge=0)
    request_limit: int = Field(ge=1)
    cached: bool
