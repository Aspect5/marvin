"""Concept extraction for knowledge graphs.

This module provides functions for extracting granular, technical academic concepts
from text content, designed to build high-fidelity knowledge graphs.
"""

from dataclasses import dataclass, field
from typing import Any, TypeVar

import marvin
from marvin.agents.agent import Agent
from marvin.handlers.handlers import AsyncHandler, Handler
from marvin.memory.memory import Memory
from marvin.thread import Thread
from marvin.utilities.asyncio import run_sync
from marvin.utilities.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T")


# Default forbidden terms that should never be extracted
DEFAULT_FORBIDDEN_TERMS: frozenset[str] = frozenset(
    {
        "introduction",
        "overview",
        "general concepts",
        "summary",
        "conclusion",
        "chapter",
        "section",
        "part",
        "unit",
        "module",
        "lesson",
        "lecture",
        "review",
        "recap",
        "basics",
        "fundamentals",
        "background",
        "prerequisites",
        "objectives",
        "learning outcomes",
        "key points",
        "takeaways",
        "exercises",
        "problems",
        "solutions",
        "answers",
        "appendix",
        "references",
        "bibliography",
        "index",
        "glossary",
        "table of contents",
    }
)


@dataclass
class Concept:
    """A knowledge graph concept extracted from text.

    Attributes:
        name: The exact, case-sensitive name of the concept.
        description: A dense, one-sentence technical definition based on the text.
        category: The specific sub-domain (e.g., 'Linear Algebra', not just 'Math').
    """

    name: str
    description: str
    category: str

    def __post_init__(self):
        self.name = self.name.strip()
        self.description = self.description.strip()
        self.category = self.category.strip()


@dataclass
class ConceptExtractionConfig:
    """Configuration for concept extraction.

    Attributes:
        domain: The domain or course context (e.g., 'Machine Learning', 'Organic Chemistry').
        min_concepts: Minimum number of concepts to extract. Defaults to 3.
        max_concepts: Maximum number of concepts to extract. Defaults to 10.
        forbidden_terms: Set of terms to never extract. Uses defaults if not provided.
        existing_concepts: List of existing concept names to consider for reuse.
        strict_validation: If True, raise errors on forbidden terms. If False, filter them out.
    """

    domain: str = "General Academic"
    min_concepts: int = 3
    max_concepts: int = 10
    forbidden_terms: frozenset[str] = field(default_factory=lambda: DEFAULT_FORBIDDEN_TERMS)
    existing_concepts: list[str] = field(default_factory=list)
    strict_validation: bool = False


def _build_extraction_prompt(
    content_name: str,
    config: ConceptExtractionConfig,
) -> str:
    """Build the concept extraction prompt with dynamic context injection."""
    existing_concepts_str = (
        "\n".join(f"- {c}" for c in config.existing_concepts)
        if config.existing_concepts
        else "(No existing concepts provided - create new concepts as needed)"
    )

    forbidden_terms_str = ", ".join(f'"{t}"' for t in sorted(config.forbidden_terms)[:15])
    if len(config.forbidden_terms) > 15:
        forbidden_terms_str += ", ..."

    return f"""
# Role
You are the **Senior Knowledge Graph Architect** for {config.domain}.
Your goal is to extract **granular, technical academic concepts** from the provided text to build a high-fidelity knowledge graph.

# Input Content
Content Name/Title: {content_name}

# Existing Knowledge Base Context
The following concepts already exist in the database and are semantically related to this content:
{existing_concepts_str}

# Extraction Rules

## 1. Granularity & Specificity
- **Avoid Broad Terms**: Do not extract "Math" or "Physics". Extract "Eigenvalue Decomposition" or "Hamiltonian Mechanics".
- **Granular is Better**: If the text explains specific theorems, extract the theorems themselves, not just the chapter title.
- **Forbidden Terms**: NEVER extract generics like: {forbidden_terms_str}

## 2. Reusing vs. Creating Concepts (CRITICAL)
You must reconcile the new content with the Existing Knowledge Base:
- **REUSE**: If an existing concept in the list is a **STRONG, PRECISE** technical match for a topic in the text, use that existing name exactly (case-sensitive).
- **CREATE**: If the text covers a specific topic that is NOT in the existing list, or if the existing match is too broad/generic, **YOU MUST CREATE A NEW CONCEPT**.
- **PRIORITY**: Accuracy and granularity always trump reusing existing nodes. Do not force a match if it degrades the quality of the graph.

## 3. Concept Requirements
Each concept must have:
- **name**: Exact, case-sensitive technical term
- **description**: Dense, one-sentence technical definition based on the source text
- **category**: Specific sub-domain (e.g., 'Linear Algebra', 'Organic Chemistry', not just 'Math' or 'Chemistry')

# Task
Extract {config.min_concepts}-{config.max_concepts} distinct concepts from the content.
Focus on the most important and granular technical concepts.
"""


def _validate_concept(concept: Concept, config: ConceptExtractionConfig) -> Concept | None:
    """Validate a concept against extraction rules.

    Returns the concept if valid, None if it should be filtered out.
    Raises ValueError if strict_validation is True and concept is invalid.
    """
    name_lower = concept.name.lower().strip()

    # Check forbidden terms
    if name_lower in config.forbidden_terms:
        if config.strict_validation:
            raise ValueError(f"Concept name '{concept.name}' is a forbidden term")
        logger.warning(f"Filtering out forbidden concept: {concept.name}")
        return None

    # Check for overly short names (likely too generic)
    if len(concept.name) < 3:
        if config.strict_validation:
            raise ValueError(f"Concept name '{concept.name}' is too short (min 3 chars)")
        logger.warning(f"Filtering out too-short concept: {concept.name}")
        return None

    # Check for missing description
    if not concept.description or len(concept.description) < 10:
        if config.strict_validation:
            raise ValueError(f"Concept '{concept.name}' has insufficient description")
        logger.warning(f"Filtering concept with poor description: {concept.name}")
        return None

    return concept


def _validate_concepts(
    concepts: list[Concept],
    config: ConceptExtractionConfig,
) -> list[Concept]:
    """Validate and filter a list of concepts."""
    validated = []
    for concept in concepts:
        result = _validate_concept(concept, config)
        if result is not None:
            validated.append(result)
    return validated


async def extract_concepts_async(
    data: Any,
    content_name: str | None = None,
    config: ConceptExtractionConfig | None = None,
    agent: Agent | None = None,
    memory: Memory | None = None,
    thread: Thread | str | None = None,
    context: dict[str, Any] | None = None,
    handlers: list[Handler | AsyncHandler] | None = None,
) -> list[Concept]:
    """Extract concepts from text for knowledge graph construction.

    This function uses a language model to identify and extract granular,
    technical academic concepts from the input data. It implements "Loose
    Constraint" logic to balance reusing existing concepts with creating
    necessary new ones.

    Args:
        data: The input text to extract concepts from.
        content_name: Optional name/title of the content being processed.
            If not provided, a generic name will be used.
        config: Configuration for extraction behavior. If not provided,
            defaults will be used.
        agent: Optional custom agent to use for extraction.
        memory: Optional memory module to auto-query for existing concepts.
            If provided and config.existing_concepts is empty, will search
            the memory for semantically similar concepts.
        thread: Optional thread for maintaining conversation context.
        context: Optional dictionary of additional context to include.
        handlers: Optional list of handlers for event processing.

    Returns:
        A list of extracted and validated Concept objects.

    Example:
        ```python
        import marvin

        config = marvin.fns.concepts.ConceptExtractionConfig(
            domain="Machine Learning",
            min_concepts=5,
            max_concepts=15,
        )

        concepts = marvin.extract_concepts(
            data="The gradient descent algorithm iteratively adjusts weights...",
            content_name="Neural Network Training",
            config=config,
        )
        ```
    """
    config = config or ConceptExtractionConfig()
    content_name = content_name or "Untitled Content"

    # If memory is provided and no existing concepts, search for related concepts
    if memory is not None and not config.existing_concepts:
        try:
            # Search memory for semantically similar concepts
            query = str(data)[:500]  # Use first 500 chars as query
            search_results = await memory.search(query, n=20)
            if search_results:
                config = ConceptExtractionConfig(
                    domain=config.domain,
                    min_concepts=config.min_concepts,
                    max_concepts=config.max_concepts,
                    forbidden_terms=config.forbidden_terms,
                    existing_concepts=list(search_results.values()),
                    strict_validation=config.strict_validation,
                )
                logger.info(f"Found {len(search_results)} existing concepts from memory")
        except Exception as e:
            logger.warning(f"Failed to search memory for existing concepts: {e}")

    # Build the extraction prompt
    prompt = _build_extraction_prompt(content_name, config)

    # Build task context
    task_context = context or {}
    task_context["Content to analyze"] = data

    # Create and run the extraction task
    task = marvin.Task[list[Concept]](
        name="Concept Extraction",
        instructions=prompt,
        context=task_context,
        result_type=list[Concept],
        agents=[agent] if agent else None,
    )

    raw_concepts = await task.run_async(thread=thread, handlers=handlers)

    # Validate and filter concepts
    validated_concepts = _validate_concepts(raw_concepts, config)

    logger.info(
        f"Extracted {len(validated_concepts)} valid concepts "
        f"(filtered {len(raw_concepts) - len(validated_concepts)})"
    )

    return validated_concepts


def extract_concepts(
    data: Any,
    content_name: str | None = None,
    config: ConceptExtractionConfig | None = None,
    agent: Agent | None = None,
    memory: Memory | None = None,
    thread: Thread | str | None = None,
    context: dict[str, Any] | None = None,
    handlers: list[Handler | AsyncHandler] | None = None,
) -> list[Concept]:
    """Extract concepts from text for knowledge graph construction.

    This function uses a language model to identify and extract granular,
    technical academic concepts from the input data. It implements "Loose
    Constraint" logic to balance reusing existing concepts with creating
    necessary new ones.

    Args:
        data: The input text to extract concepts from.
        content_name: Optional name/title of the content being processed.
            If not provided, a generic name will be used.
        config: Configuration for extraction behavior. If not provided,
            defaults will be used.
        agent: Optional custom agent to use for extraction.
        memory: Optional memory module to auto-query for existing concepts.
            If provided and config.existing_concepts is empty, will search
            the memory for semantically similar concepts.
        thread: Optional thread for maintaining conversation context.
        context: Optional dictionary of additional context to include.
        handlers: Optional list of handlers for event processing.

    Returns:
        A list of extracted and validated Concept objects.

    Example:
        ```python
        import marvin

        config = marvin.fns.concepts.ConceptExtractionConfig(
            domain="Machine Learning",
            min_concepts=5,
            max_concepts=15,
        )

        concepts = marvin.extract_concepts(
            data="The gradient descent algorithm iteratively adjusts weights...",
            content_name="Neural Network Training",
            config=config,
        )
        ```
    """
    return run_sync(
        extract_concepts_async(
            data=data,
            content_name=content_name,
            config=config,
            agent=agent,
            memory=memory,
            thread=thread,
            context=context,
            handlers=handlers,
        ),
    )
