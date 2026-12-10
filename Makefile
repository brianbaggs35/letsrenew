COMPOSE = docker compose
APP_UID ?= $(shell id -u)
APP_GID ?= $(shell id -g)
export APP_UID APP_GID

.PHONY: up init start stop down logs setup-code

# Compose reads the settings in .env itself; the address printed by `up` must match them too.
env_value = $(shell sed -n 's/^$(1)=//p' .env 2>/dev/null | tail -n 1)

init:
	mkdir -p data/certificates data/deploy data/ssh-keys
	@if [ ! -f .env ]; then \
		umask 077; \
		printf 'APP_ENCRYPTION_KEY=%s\n' \
			"$$(python3 -c 'import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())')" \
			> .env; \
		chmod 600 .env; \
		printf 'Created .env with a new encryption key.\n'; \
	fi
	@# Remote connections read their SSH key files from one read-only folder. Offer the user's own
	@# ~/.ssh unless keys are already kept in ./data/ssh-keys, or the folder was chosen in .env.
	@if ! grep -q '^SSH_KEYS_HOST_PATH=' .env && [ -z "$$(ls -A data/ssh-keys 2>/dev/null)" ] \
		&& [ -d "$$HOME/.ssh" ]; then \
		printf 'SSH_KEYS_HOST_PATH=%s/.ssh\n' "$$HOME" >> .env; \
		printf 'The SSH keys in %s/.ssh can be chosen for remote connections (read-only). Change SSH_KEYS_HOST_PATH in .env to use another folder.\n' "$$HOME"; \
	fi

up: init
	$(COMPOSE) up -d --build
	@echo "Let's Renew is starting at https://$(or $(LETSRENEW_SERVER_NAME),$(call env_value,LETSRENEW_SERVER_NAME),localhost):$(or $(LETSRENEW_HTTPS_PORT),$(call env_value,LETSRENEW_HTTPS_PORT),8443)"
	@echo "First time? Open it and enter the setup code from 'make setup-code' to create your account."

# The first-run setup code, printed in the container's log each time it starts without an account.
setup-code:
	@$(COMPOSE) logs --no-color letsrenew | grep 'Setup code' | tail -n 1 \
		|| echo "No setup code yet. Wait for the container to start, or setup is already done."

start:
	$(COMPOSE) start

stop:
	$(COMPOSE) stop

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f
