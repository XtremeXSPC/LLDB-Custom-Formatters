# Pretty LLDB — developer task runner.
# Run 'just' (or 'just help') to list every recipe. Override a variable inline,
# e.g. 'just js node=/opt/homebrew/bin/node' when node is not on PATH.

# Console ANSI color is enabled only inside the VS Code terminal
# ('should_use_colors'), which makes formatting assertions non-deterministic
# there. Force it off so 'just test' behaves the same locally and in CI.
export NO_COLOR := "1"

python  := "python3"
node    := "node"
root    := "LLDB_Formatters"
plugin  := "Pretty_LLDB_AlgoDataStruct"
static  := "LLDB_Formatters/templates/static"

# Unit-test subpackages (everything under tests/ except the LLDB integration
# suite, which needs a real debugger and runs in its own recipe).
unit_pkgs := "core commands rendering schema plugins algodatastruct"

# Show the recipe list (default).
default:
    @just --list

# Alias for the default listing.
help:
    @just --list

# Run the pure-Python unit suite (no LLDB required).
test:
    #!/usr/bin/env sh
    set -e
    for pkg in {{unit_pkgs}}; do
      {{python}} -m unittest discover -s {{root}}/tests/$pkg -t . -p 'test_*.py'
    done

# Run the LLDB integration suite (needs a working lldb; self-skips otherwise).
test-int:
    {{python}} -m unittest -v {{root}}.tests.integration.test_lldb_integration

# Run the focused LLDB vector ABI parity check.
test-abi:
    {{python}} -m unittest -v {{root}}.tests.integration.test_lldb_integration.TestLLDBIntegration.test_available_vector_abi_variants_report_supported_layouts

# Run every test, integration included (integration self-skips without lldb).
test-all:
    {{python}} -m unittest discover -s {{root}}/tests -t . -p 'test_*.py'

# Byte-compile all Python sources as a fast syntax gate.
compile:
    {{python}} -m compileall {{root}} {{plugin}} benchmarks

# Syntax-check the hand-written webview JavaScript (skips vendored d3/elk).
js:
    #!/usr/bin/env sh
    set -e
    for f in {{static}}/common.js {{static}}/*_controller.js {{static}}/svg_*_renderer.js; do
      {{node}} --check "$f"
    done
    {{node}} {{root}}/tests/js/webview_smoke.test.js

# Lint Python with ruff.
lint:
    ruff check .

# Fast static gate: lint Python, byte-compile sources, and syntax-check webview JS.
check: lint compile js

# Format Python with ruff.
fmt:
    ruff format .

# Verify formatting without rewriting (CI-friendly).
fmt-check:
    ruff format --check .

# Capture the benchmark smoke baseline (mirrors the CI integration lane).
bench:
    PYTHONPATH=. {{python}} benchmarks/benchmark_suite.py \
    --iterations 1 \
    --list-size 2000 \
    --tree-depth 128 \
    --graph-nodes 200 \
    --graph-degree 8 \
    --tree-max-depth 128

# Remove caches and transient test artifacts (leaves tracked files untouched).
clean:
    #!/usr/bin/env sh
    set -e
    find . -type d -name '__pycache__' -prune -exec rm -rf {} +
    rm -rf .pytest_cache .ruff_cache .tmp
    echo "Cleaned caches and transient artifacts."

# The gate the CI unit lane runs: static checks plus the unit suite.
ci: check test
