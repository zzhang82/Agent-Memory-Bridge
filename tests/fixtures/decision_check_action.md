# Project decisions

<!-- Fixture for the decision-check-action CI job: it runs this repository's GitHub Action on its own pull requests without posting a comment. -->

## The GitHub Action installs AMB from its own ref.

- reason: A pinned PyPI version would lag behind the action's code.
- applies_to: action.yml | src/agent_mem_bridge/decision_check.py
