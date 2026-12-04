# Shortcuts (Git Bash / WSL / Linux / macOS)
.PHONY: up down test collect ingest eval smoke cluster deploy

up:            ## run everything locally
	docker compose up --build -d
	docker compose run --rm ingestion import /data/snapshot/raw.jsonl.gz
	docker compose exec analyst python -m src.main analyze

down:
	docker compose down

test:          ## all unit / component / behaviour tests
	for s in verdict gateway orchestrator scorer tools scouts kb analyst ideation validators critic agentops; do (cd services/$$s && python -m pytest -q) || exit 1; done
	cd libs/kbcore && python -m pytest -q
	cd services/ui && npm test

collect:       ## collect real data into data/snapshot (needs internet; keys in env)
	python scripts/collect_snapshot.py --sources github hackernews reddit producthunt --limit 800

ingest:        ## load the snapshot into the running KB
	docker compose run --rm ingestion import /data/snapshot/raw.jsonl.gz

eval:          ## retrieval evaluation (needs TEST_KB_DSN)
	python eval/retrieval/run_eval.py

smoke:
	python scripts/smoke_test.py --api http://localhost:8000

cluster:
	./scripts/cluster_up.sh

deploy:
	./scripts/build_images.sh && ./scripts/deploy.sh
