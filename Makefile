.DEFAULT_GOAL := help
.PHONY: help setup build run test lint count look pictures holdout faults install dist

# e3d takes every core unless told otherwise, and some checks run two at once. Others share this machine.
test faults holdout pictures: export RAYON_NUM_THREADS := 1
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

# Where to: make install ROOT=./tmp/x puts it into ./tmp/x/bin. Without a word it is where cargo puts programs.
install: ## install the program: make install ROOT=FOLDER
	@cargo install -q --locked -j 2 --path . $(if $(ROOT),--root "$(ROOT)")

# One system at a time: make dist TARGET=x86_64-unknown-linux-musl. Without a word it is this one.
TARGET = $(shell rustc -vV | sed -n 's/^host: //p')
# The first Rust that has the libraries for it: the usual one, else any that rustup has.
RUST = $(firstword $(wildcard $(addsuffix /lib/rustlib/$(TARGET)/lib,$(shell rustc --print sysroot) $(HOME)/.rustup/toolchains/*)))
NAME = e3d-$(shell sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml)-$(TARGET)
DIST = target/dist/$(NAME)

dist: export CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER := rust-lld
dist: export CARGO_TARGET_AARCH64_UNKNOWN_LINUX_MUSL_LINKER := rust-lld
dist: ## pack the program with its examples, for this system or TARGET=...
	@test -n "$(RUST)" || { echo 'dist: no Rust here has $(TARGET); rustup target add $(TARGET) gets it'; exit 1; }
	@RUSTC=$(RUST:/lib/rustlib/$(TARGET)/lib=/bin/rustc) RUSTFLAGS='--remap-path-prefix=$(HOME)=/home' \
		cargo build -q --release --locked -j 2 --target $(TARGET) --target-dir target/dist/build
	@rm -rf $(DIST) && mkdir -p $(DIST)/examples
	@cp target/dist/build/$(TARGET)/release/e3d README.md LICENSE $(DIST)
	@python3 check/notices.py $(TARGET) $(RUST:/lib/rustlib/$(TARGET)/lib=) > $(DIST)/THIRD-PARTY.txt
	@ln -s e3d $(DIST)/gltfpane
	@cp examples/*.glb examples/*.scene $(DIST)/examples
	@COPYFILE_DISABLE=1 tar --no-xattrs --numeric-owner -czf $(DIST).tar.gz -C target/dist $(NAME)
	@if command -v sha256sum >/dev/null; then sha256sum < $(DIST).tar.gz; else shasum -a 256 < $(DIST).tar.gz; fi | sed 's/-$$/$(NAME).tar.gz/' > $(DIST).tar.gz.sha256
	@echo $(DIST).tar.gz

lint: ## formatting, clippy, and no forbidden dependency
	@if sed '/^## Allowed/,$$d' FORBIDDEN.md | grep -o '`[a-z0-9_-]*`' | tr -d '`' | sed 's/.*/name = "&"/' | grep -Fxf - Cargo.lock; then echo 'lint: FORBIDDEN.md names this dependency'; exit 1; fi
	@if grep -rl unsafe_code src check/gpu/src | grep -vFx src/gpu/metal.rs; then echo 'lint: only src/gpu/metal.rs may use unsafe code'; exit 1; fi
	@grep -q '^unsafe_code = "deny"' Cargo.toml || { echo 'lint: Cargo.toml has to deny unsafe code'; exit 1; }
	@cargo fmt --check
	@cargo clippy -q -j 2 --all-targets --all-features -- -D warnings
	@cargo fmt --check --manifest-path check/gpu/Cargo.toml
	@cargo clippy -q -j 2 --manifest-path check/gpu/Cargo.toml --target-dir target/judge -- -D warnings

count: ## commits since the first one: product, checks, records
	@git log --no-merges --format=tformat:@ --name-only $$(git rev-list --max-parents=0 HEAD | tail -1)..HEAD | awk ' \
		function done() { if (kind) n[kind]++; kind = "" } \
		/^@$$/ { done(); kind = "records"; next } \
		/^(src\/|Cargo)/ { kind = "product" } \
		/^(check|holdout)\// && kind != "product" { kind = "checks" } \
		END { done(); printf "product %d\nchecks %d\nrecords %d\n", n["product"], n["checks"], n["records"] }'

look: build ## show every screen of the program, for the owner to judge
	@sh check/look.sh $(E3D) $(ASSETS)

pictures: build ## ten models beside Blender Cycles: tmp/pictures/index.html
	@uv run -q check/pictures.py

holdout: build ## run the checks that no builder reads
	@uv run -q holdout/run.py

faults: ## plant one fault at a time and show that a check notices, or those of one TOPIC
	@cargo build -q --release -j 2 --features faults --target-dir target/faults
	@uv run -q check/faults.py $(TOPIC)
