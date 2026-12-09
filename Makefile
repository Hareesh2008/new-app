.PHONY: install run test cov lint format seed

install:
	python -m pip install -r requirements.txt

run:
	python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

test:
	python -m pytest

cov:
	python -m pytest --cov=app --cov-report=term-missing

lint:
	python -m ruff check app tests

format:
	python -m black app tests

seed:
	python -m app.services.demo_seed
