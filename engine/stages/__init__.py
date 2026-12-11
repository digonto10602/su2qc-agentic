"""Stage modules of the pipeline (plan prompts/002-m2-plan.md section 4).  Standard library only.

``survey`` (stage 0), ``encoding`` (1), ``families`` (2 and 3), ``counts`` (5), ``jobs`` (6).  A module that is not
built yet raises ``NotImplementedError`` from its functions; ``engine.pipeline`` runs a stage only if a handler for it
is registered, so a stub is never called by a request."""
