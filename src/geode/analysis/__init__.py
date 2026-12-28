"""Static checks that run after parsing and before the program runs.

Name resolution and scopes (D13), placement rules, the return-path analysis
(D5.7, D5.9), struct rules and the warnings of D11.1.
"""

from geode.analysis.resolver import Analysis, Binding, BindingKind, analyze, check

__all__ = ["Analysis", "Binding", "BindingKind", "analyze", "check"]
