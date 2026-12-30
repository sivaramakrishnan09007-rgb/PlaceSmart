"""Business-logic layer.

Blueprints validate input and render responses; everything that decides
anything (scoring, eligibility, ranking, resume parsing, test marking,
verification) lives in this package so it can be unit-tested without HTTP.
"""
