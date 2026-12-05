"""Shared data model. Every source turns its raw data into Document objects,
so the later steps (detection, resolution, scoring) never care where data came from."""

from pydantic import BaseModel, Field


class Document(BaseModel):
    doc_id: str                      # unique, e.g. "adzuna:12345"
    source: str                      # greenhouse | lever | adzuna | sec_edgar
    source_type: str                 # job_posting | sec_filing
    company_name: str                # name as written in the source (resolved later)
    company_domain: str | None = None
    title: str
    url: str
    published_at: str | None = None  # YYYY-MM-DD
    location: str | None = None
    country: str | None = None
    text: str                        # clean text; evidence quotes must come from here
    extra: dict = Field(default_factory=dict)


class Match(BaseModel):
    """One signal found in one document. Every match carries an exact quote."""
    doc_id: str
    company_name: str
    company_domain: str | None = None
    signal_id: str
    signal_name: str
    strength: str
    match_type: str                  # direct | indirect
    evidence_quote: str              # word for word from the source
    confidence: float                # 0-1
    reason: str
    detector: str                    # keyword | llm | pattern
    source: str
    source_type: str
    source_url: str
    published_at: str | None = None
    location: str | None = None
    stockly_alignment: list[str] = Field(default_factory=list)
    company_id: str | None = None    # filled by Step 3 (company resolution)


class Company(BaseModel):
    """One record per real company, after merging name variants (Step 3)."""
    company_id: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    domain: str | None = None
    domain_source: str | None = None
    location: str | None = None
    country: str | None = None
    employees: int | None = None
    employees_source: str | None = None
    is_manufacturing: bool = False
    industry_evidence: list[str] = Field(default_factory=list)
    in_icp: bool = False
    icp_reasons: list[str] = Field(default_factory=list)
    doc_ids: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
