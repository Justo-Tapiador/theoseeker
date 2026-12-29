"""TheoSeeker: AI-assisted discovery of mathematical theorems by reverse engineering of proofs.

TheoSeeker inverts the usual direction of mathematical research. Instead of stating
a conjecture and searching for a proof, it starts from the final steps of known
proofs, walks their logical dependency graphs backwards, detects the nodes where
independent proofs converge, and uses those convergences as seeds for candidate
generalizations — new theorems nobody conjectured yet.

The LLM is a pluggable reasoning engine, never the arbiter of mathematical truth.
"""

__version__ = "0.2.0"

__all__ = ["__version__"]
