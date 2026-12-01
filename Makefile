.PHONY: run test docker worker demo
run:      ; ./run.sh
test:     ; python manage.py test documents
worker:   ; DOCLINGO_EXECUTION_MODE=worker python manage.py run_worker
demo:     ; DOCLINGO_EXECUTION_MODE=sync python manage.py seed_demo
docker:   ; docker compose up --build
