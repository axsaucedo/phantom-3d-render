.DEFAULT_GOAL := help
.PHONY: help setup build run test lint count look holdout faults
E3D := target/release/e3d
ASSETS := $(or $(ENGINE_ASSETS),tmp/assets)

help: ## list the targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

setup: ## fetch the test models, pinned, into tmp/assets
	@sh check/fetch.sh

build: ## build target/release/e3d
	@cargo build -q --release -j 2

run: build ## run the program: make run ARGS="check a.gltf"
	@$(E3D) $(ARGS)

test: build ## run the checks, or one topic: make test TOPIC=look
	@uv run -q check/run.py $(TOPIC)

lint: ## formatting, clippy, and no forbidden dependency
	@if sed '/^## Allowed/,$$d' FORBIDDEN.md | grep -o '`[a-z0-9_-]*`' | tr -d '`' | sed 's/.*/name = "&"/' | grep -Fxf - Cargo.lock; then echo 'lint: FORBIDDEN.md names this dependency'; exit 1; fi
	@cargo fmt --check
	@cargo clippy -q -j 2 --all-targets --all-features -- -D warnings

count: ## commits since the first one: product, checks, records
	@git log --no-merges --format=tformat:@ --name-only $$(git rev-list --max-parents=0 HEAD | tail -1)..HEAD | awk ' \
		function done() { if (kind) n[kind]++; kind = "" } \
		/^@$$/ { done(); kind = "records"; next } \
		/^(src\/|Cargo)/ { kind = "product" } \
		/^(check|holdout)\// && kind != "product" { kind = "checks" } \
		END { done(); printf "product %d\nchecks %d\nrecords %d\n", n["product"], n["checks"], n["records"] }'

look: build ## show every screen of the program, for the owner to judge
	@$(E3D); echo
	@$(E3D) check $(ASSETS)/samples/Models/Duck/glTF/Duck.gltf $(ASSETS)/samples/Models/SheenTestGrid/glTF/SheenTestGrid.gltf $(ASSETS)/validator/test/base/data/glb/two_empty_json_chunks.glb $(ASSETS)/validator/test/base/data/buffer/not_found.gltf; echo
	@$(E3D) tree $(ASSETS)/samples/Models/CesiumMilkTruck/glTF/CesiumMilkTruck.gltf; echo
	@$(E3D) at $(ASSETS)/samples/Models/CesiumMilkTruck/glTF/CesiumMilkTruck.gltf 320 200; echo
	@mkdir -p tmp/look
	@$(E3D) draw $(ASSETS)/samples/Models/CesiumMilkTruck/glTF/CesiumMilkTruck.gltf -o tmp/look/truck.png
	@$(E3D) draw $(ASSETS)/samples/Models/CesiumMan/glTF/CesiumMan.gltf -o tmp/look/walk.png --play 0 --time 0.6
	@$(E3D) draw $(ASSETS)/samples/Models/LightsPunctualLamp/glTF/LightsPunctualLamp.gltf -o tmp/look/lamp.png; echo
	@sed 's|\.\./tmp/assets|$(abspath $(ASSETS))|' scenes/street.scene > tmp/look/street.scene
	@$(E3D) tree tmp/look/street.scene; echo
	@$(E3D) draw tmp/look/street.scene -o tmp/look/street.png; echo
	@$(E3D) check; true

pictures: build ## ten models beside Blender Cycles: tmp/pictures/index.html
	@uv run -q check/pictures.py

holdout: build ## run the checks that no builder reads
	@uv run -q holdout/run.py

faults: ## plant one fault at a time and show that a check notices, or those of one TOPIC
	@cargo build -q --release -j 2 --features faults --target-dir target/faults
	@uv run -q check/faults.py $(TOPIC)
