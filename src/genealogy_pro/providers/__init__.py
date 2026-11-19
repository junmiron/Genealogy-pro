"""Provider connectors — the boundary between remote records and the evidence chain.

A connector is deliberately narrow. It may search, fetch, and normalize a provider response;
it may not create a Claim, resolve an identity, or merge a person. Records that arrive here are
candidates that still have to pass through the review queue before they become conclusions.
"""
