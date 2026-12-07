"""Hypothesis profiles. `pytest --hypothesis-profile=gate` is the counted gate run
(VERIFICATION.md): 2,000 examples for each property that leaves max_examples to the profile."""

from hypothesis import settings

settings.register_profile("gate", max_examples=2000)
