include Makefile
.PHONY: count holdout


holdout: export RAYON_NUM_THREADS := 1
holdout: build ## run the checks that no builder reads
	@uv run -q holdout/run.py

count: ## commits since the first one: product, checks, records
	@git log --no-merges --format=tformat:@ --name-only $$(git rev-list --max-parents=0 HEAD | tail -1)..HEAD | awk ' \
		function done() { if (kind) n[kind]++; kind = "" } \
		/^@$$/ { done(); kind = "records"; next } \
		/^(src\/|Cargo)/ { kind = "product" } \
		/^(check|holdout)\// && kind != "product" { kind = "checks" } \
		END { done(); printf "product %d\nchecks %d\nrecords %d\n", n["product"], n["checks"], n["records"] }'
