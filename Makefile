.PHONY: up down logs test sub parking
up:
	docker compose --profile all up --build -d
down:
	docker compose --profile all down
logs:
	docker compose --profile all logs -f --tail=50
test:
	uv run pytest -q
sub:
	mosquitto_sub -h $${MQTT_HOST:-localhost} -t "parking/#" -v
parking:
	uv run python scripts/gen_parking.py
