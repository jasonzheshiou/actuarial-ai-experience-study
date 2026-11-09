"""
pipeline/insights — shared kernel behind the LLM slides.

Three slides consume this package (`slide_05_statistical_screen`,
`slide_06_llm_recommendations`, `slide_07_ask_data`, `slide_08_report_builder`).
It lives here rather than inside any one slide folder because **slides never import
each other** — that is an existing contract of this dashboard, so shared machinery
has to sit outside the slide layer or the contract breaks.

The layering rule, enforced by ``tests/test_insights_isolation.py``:

    pipeline/helpers   <- pipeline/insights      (one way)
    pipeline/transforms  pipeline/slides never import insights internals back

Deleting this whole package costs the four insight slides, which degrade to a setup
notice; the four data slides, the loaders and the transforms are untouched.
"""

from pipeline.insights._config import LLMConfig, load_llm_config  # noqa: F401

__all__ = ["LLMConfig", "load_llm_config"]
