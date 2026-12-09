"""pathwaylib - source-bound biological pathway compiler.

Pipeline: spec (agent-authored JSON) -> layout (deterministic) -> emit (SVG/PDF/PNG)
          -> verify (semantic + geometric + export checks) -> result.json

No third-party import happens at package import time; matplotlib is only imported by
the mpl emitter, so a dependency-free SVG path always remains available.
"""

__version__ = "1.0.0"
