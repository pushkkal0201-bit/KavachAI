# Model-agnostic gateway Implementation Plan

> For agentic workers: Use superpowers:executing-plans and test-driven-development.

**Goal:** A limited text chat-completion gateway with input/output screening.

**Architecture:** FastAPI route delegates to Gateway; reuse TextClassifier. Fixed upstream with HTTPX and explicit enforce/observe modes.

**Tech Stack:** Python, FastAPI, HTTPX, Pydantic, pytest.

**Spec:** docs/superpowers/specs/2026-12-15-model-agnostic-gateway-design.md

- [x] Write route-level regression tests; verify missing route fails in isolated local harness.
- [x] Implement gateway, authenticate, validate request, screen inputs, buffer and screen outputs, return minimal completion.
- [x] Run ten gateway tests locally using test doubles and HTTPX mock transport.
- [x] Document configuration and limitations; include gateway in existing Docker image.
- [ ] Run complete GitHub CI on final proposed branch.
- [ ] Exercise with actual pretrained weights and a real configured LLM in a trusted environment.
- [ ] Independently validate and calibrate before enforcement permits ALLOW.
