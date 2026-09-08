.PHONY: build build-container deploy test lint

# Requires python3.14 on PATH (matches Lambda Runtime)
build:
	sam build

# Needs Docker Desktop running
build-container:
	sam build --use-container

deploy:
	sam deploy

test:
	PYTHONPATH=. pytest tests/ -v

lint:
	black --check .
	flake8 .
