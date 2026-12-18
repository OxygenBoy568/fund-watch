PY=.venv-eval/bin/python

.PHONY: install build compute serve test acceptance
install:
	cd frontend && npm ci --cache ../work/npm-cache
	$(MAKE) build

build:
	cd frontend && npm run build

compute:
	bash evaluation/setup.sh

serve:
	python3 server.py --open

test:
	$(PY) -m unittest discover -s tests
	cd frontend && npm test && npm run build

acceptance:
	bash scripts/acceptance.sh --experiments
