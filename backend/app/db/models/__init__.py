"""TestSentinel AI domain model.

Importing this package registers every entity on ``Base.metadata``, which is
what Alembic autogenerate and the test fixtures rely on. Import the package,
not individual modules, when you need the full metadata.

The model follows the entity set and relationships in docs/06_DATA_MODEL.md.
Its organising principle is that source data, derived data and human decisions
live in separate rows and are never allowed to overwrite one another:

    TestSuite -> TestCase -> TestExecution -> Failure
                                  |             |
                              TestRun       Evidence
                                            AIAnalysis (versioned)
                                            Recommendation
                                            HumanReview / HumanFeedback
                                            FailureSignature / FailureCluster
                                            JiraDraft -> JiraIssue
"""

from __future__ import annotations

from app.db.models.analysis import AIAnalysis, Recommendation
from app.db.models.enums import (
    AIAnalysisStatus,
    AnalysisStatus,
    ConfidenceLevel,
    EvidenceType,
    ExecutionStatus,
    FailureClassification,
    FailureClusterStatus,
    FailureStatus,
    FailureType,
    FlakinessLevel,
    FlakinessTrend,
    HumanFeedbackType,
    HumanReviewDecision,
    IngestionStatus,
    IntegrationStatus,
    IntegrationType,
    JiraDraftStatus,
    JiraStatusFilter,
    PriorityLevel,
    QuarantineReviewStatus,
    RecommendationStatus,
    RecommendationType,
    ReviewStatusFilter,
    TestRunStatus,
)
from app.db.models.execution import TestExecution, TestRun
from app.db.models.failure import Evidence, Failure
from app.db.models.flakiness import FlakinessResult
from app.db.models.integration import Integration
from app.db.models.jira import JiraDraft, JiraIssue
from app.db.models.organization import Environment, TestCase, TestSuite
from app.db.models.patterns import FailureCluster, FailureSignature
from app.db.models.review import HumanFeedback, HumanReview, QuarantineReview

__all__ = [
    # Entities
    "AIAnalysis",
    "Environment",
    "Evidence",
    "Failure",
    "FailureCluster",
    "FailureSignature",
    "FlakinessResult",
    "HumanFeedback",
    "HumanReview",
    "Integration",
    "JiraDraft",
    "JiraIssue",
    "QuarantineReview",
    "Recommendation",
    "TestCase",
    "TestExecution",
    "TestRun",
    "TestSuite",
    # Controlled values
    "AIAnalysisStatus",
    "AnalysisStatus",
    "ConfidenceLevel",
    "EvidenceType",
    "ExecutionStatus",
    "FailureClassification",
    "FailureClusterStatus",
    "FailureStatus",
    "FailureType",
    "FlakinessLevel",
    "FlakinessTrend",
    "HumanFeedbackType",
    "HumanReviewDecision",
    "IngestionStatus",
    "IntegrationStatus",
    "IntegrationType",
    "JiraDraftStatus",
    "JiraStatusFilter",
    "PriorityLevel",
    "QuarantineReviewStatus",
    "RecommendationStatus",
    "RecommendationType",
    "ReviewStatusFilter",
    "TestRunStatus",
]
