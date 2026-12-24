.DEFAULT_GOAL := help
.PHONY: help setup

help: ## list the targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

setup: ## fetch the test models, pinned, into tmp/assets
	@sh check/fetch.sh
