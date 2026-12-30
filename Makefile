.DEFAULT_GOAL := help
.PHONY: help setup build run test test-all holdout lint look pictures faults install dist clean start serve tests

start serve: run
tests: test

# e3d takes every core unless told otherwise, and some checks run two at once. Others share this machine.
test test-all holdout faults pictures: export RAYON_NUM_THREADS := 1
E3D := target/release/e3d
ASSETS := $(or $(ENGINE_ASSETS),tmp/assets)

help: ## list the targets
	@grep -hE '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

setup: ## fetch the test models, pinned, into tmp/assets
	@sh check/fetch.sh

build: ## build target/release/e3d
	@cargo build -q --release -j 2

run: build ## run the program: make run ARGS="check a.gltf"
	@$(E3D) $(ARGS)

test: build ## run the checks, or one topic: make test TOPIC=look
	@uv run -q check/run.py $(TOPIC)

holdout: build ## run the checks in holdout/, which nobody reads while building what they check
	@uv run -q holdout/run.py

# test-all is every topic of check/ and every intent of holdout/, those of make holdout and those that its --gpu asks again with the GPU. The
# topics and the intents run JOBS at a time, each with a folder of its own. What measures seconds or pace comes last and alone. What a part
# printed is in tmp/all/PART.log. Not in it:
# - make faults, which judges the checks and not the program: it builds another program and shows that each fault planted in it is noticed
# - make pictures, make look and check/gpu_table.py: they show something to a person, and have no expected answer
JOBS ?= 4
TIMED := budget gpu_speed speed view
TIMED_INTENTS := 10 13 14 G% R%
LONG := light shapes motion live wide
# Both lists come from the programs themselves, which name what there is when they are asked for something that is not.
TOPICS = $(shell uv run -q check/run.py none 2>&1 | sed -n 's/.*there are //p' | tr -d ,)
INTENTS = $(shell uv run -q holdout/run.py --intent 99 2>&1 | sed -n 's/.*choose from //p' | tr -d "',()")
# Written by hand: those that holdout/run.py asks again with --gpu. A new one there has to come in here too.
GPU_INTENTS := 2 3 4 5 6 7 8 9 10 11 12
NEEDS := uv cargo git ffmpeg ffprobe node tmux
PLACES := /Applications/Blender.app /Applications/Godot.app $(HOME)/.local/bin/ph $(ASSETS)/samples $(ASSETS)/validator $(ASSETS)/generated tmp/gltf-validator tmp/validator/package

test-all: build ## every check there is, those of the holdout too, and how many passed: before a merge
	@for tool in $(NEEDS); do command -v $$tool > /dev/null || { echo "make test-all needs $$tool, which is not on this machine"; exit 1; }; done
	@for place in $(PLACES); do test -e $$place || { echo "make test-all needs $$place, see CONTRIBUTING.md"; exit 1; }; done
	@$(MAKE) --no-print-directory all-run TOPICS="$(TOPICS)" INTENTS="$(INTENTS)"

QUICK = $(filter $(LONG),$(TOPICS)) $(filter-out $(LONG) $(TIMED),$(TOPICS))
HOLDOUTS = $(patsubst %,holdout-%,$(filter-out $(TIMED_INTENTS),$(INTENTS))) $(patsubst %,holdout-gpu-%,$(filter-out $(TIMED_INTENTS),$(GPU_INTENTS)))
PARTS = $(QUICK) $(HOLDOUTS) $(TIMED) holdout-timed
all-run:
	@test -n "$(TOPICS)" && test -n "$(INTENTS)" || { echo "make test-all cannot read which checks there are"; exit 1; }
	@mkdir -p tmp/all && for p in $(PARTS); do echo none > tmp/all/$$p.code; : > tmp/all/$$p.log; done
	@$(MAKE) --no-print-directory -k -j $(JOBS) $(QUICK:%=all-%) $(HOLDOUTS:%=all-%) || true
	@$(MAKE) --no-print-directory -k -j 1 $(TIMED:%=all-%) all-holdout-timed || true
	@awk -v bad="$$(cat $(PARTS:%=tmp/all/%.code) | grep -vcx 0)" ' \
	  / checks pass against / { ok += $$2; all += $$4; groups[FILENAME] += $$4 } \
	  /^intent [0-9A-Z]+: / { cases += $$3; there += $$5; groups[FILENAME] += $$5 } \
	  END { for (i = 1; i < ARGC; i++) if (!groups[ARGV[i]]) { empty++; print ARGV[i] ": no check ran" } \
	    printf "test-all: %d of %d groups of checks and %d of %d cases of the holdouts passed, %d of $(words $(PARTS)) parts are red, %d parts had no check\n", ok, all, cases, there, bad, empty; \
	    exit bad != 0 || empty != 0 || ok != all || cases != there || !there }' $(PARTS:%=tmp/all/%.log)

# Those that come alone, one start for each intent. The exit code is 1 if one of them is red.
ASK = red=0; for i in $(1); do uv run -q holdout/run.py --intent $$i --detail || red=1; done; for i in $(2); do uv run -q holdout/run.py --gpu --intent $$i --detail || red=1; done; exit $$red
all-%: RUN = CHECK_TMP="$(if $(filter $(TIMED),$*),,$(CURDIR)/tmp/check/all-$*)" uv run -q check/run.py $*
all-holdout-%: RUN = HOLDOUT_TMP="$(CURDIR)/tmp/holdout/all-$*" uv run -q holdout/run.py --intent $(*:holdout-%=%) --detail
all-holdout-gpu-%: RUN = HOLDOUT_TMP="$(CURDIR)/tmp/holdout/all-$*" uv run -q holdout/run.py --gpu --intent $(*:holdout-gpu-%=%) --detail
all-holdout-timed: RUN = $(call ASK,$(filter $(TIMED_INTENTS),$(INTENTS)),$(filter $(TIMED_INTENTS),$(GPU_INTENTS)))
all-%:
	@begun=$$(date +%s); ($(RUN)) > tmp/all/$*.log 2>&1; code=$$?; echo $$code > tmp/all/$*.code; echo "$*: exit code $$code, $$(($$(date +%s) - begun)) s"; \
	[ $$code = 0 ] || { grep -A3 -E '✕|^Traceback|^  .*: ' tmp/all/$*.log | head -40; false; }

# Where to: make install ROOT=./tmp/x puts it into ./tmp/x/bin. Without a word it is where cargo puts programs.
install: ## put e3d where cargo puts programs, or into FOLDER/bin: make install ROOT=FOLDER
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
	@cp target/dist/build/$(TARGET)/release/e3d README.md LICENSE NOTICE $(DIST)
	@python3 check/notices.py $(TARGET) $(RUST:/lib/rustlib/$(TARGET)/lib=) > $(DIST)/THIRD-PARTY.txt
	@cp examples/*.glb examples/*.scene $(DIST)/examples
	@COPYFILE_DISABLE=1 tar --no-xattrs --numeric-owner -czf $(DIST).tar.gz -C target/dist $(NAME)
	@if command -v sha256sum >/dev/null; then sha256sum < $(DIST).tar.gz; else shasum -a 256 < $(DIST).tar.gz; fi | sed 's/-$$/$(NAME).tar.gz/' > $(DIST).tar.gz.sha256
	@echo $(DIST).tar.gz

clean: ## remove what the build and the checks made; the test models in tmp/assets stay
	@cargo clean -q
	@rm -rf tmp/check tmp/holdout tmp/pictures

# ruff reads the Python of the project, and not holdout/, which somebody else writes.
lint: ## formatting, clippy, ruff, and no forbidden dependency
	@command -v ruff > /dev/null || { echo "make lint needs ruff, which reads the Python"; exit 1; }
	@ruff check --quiet --isolated --no-cache --select F,E9 check docs examples
	@if sed '/^## Allowed/,$$d' FORBIDDEN.md | grep -o '`[a-z0-9_-]*`' | tr -d '`' | sed 's/.*/name = "&"/' | grep -Fxf - Cargo.lock; then echo 'lint: FORBIDDEN.md names this dependency'; exit 1; fi
	@if grep -rl unsafe_code src check/gpu/src | grep -vFx -e src/gpu/metal.rs -e src/show/map.rs; then echo 'lint: only src/gpu/metal.rs and src/show/map.rs may use unsafe code'; exit 1; fi
	@grep -q '^unsafe_code = "deny"' Cargo.toml || { echo 'lint: Cargo.toml has to deny unsafe code'; exit 1; }
	@cargo fmt --check
	@cargo clippy -q -j 2 --all-targets --all-features -- -D warnings
	@cargo fmt --check --manifest-path check/gpu/Cargo.toml
	@cargo clippy -q -j 2 --manifest-path check/gpu/Cargo.toml --target-dir target/judge -- -D warnings

look: build ## show every screen of the program, to judge it by eye
	@sh check/look.sh $(E3D) $(ASSETS)

pictures: build ## ten models beside Blender Cycles: tmp/pictures/index.html
	@uv run -q check/pictures.py

faults: ## plant one fault at a time and show that a check notices, or those of one TOPIC
	@cargo build -q --release -j 2 --features faults --target-dir target/faults
	@uv run -q check/faults.py $(TOPIC)
