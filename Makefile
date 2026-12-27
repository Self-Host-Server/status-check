
.PHONY: node conda tox-config

# Load .env file
ifneq (,$(wildcard .env))
    include .env
    export $(shell sed 's/=.*//' .env)
endif

conda_name ?= status

run:=conda run -n $(conda_name) 

node:
	$(run) nodeenv -p
	$(run) npm install
	$(run) npm update

conda:
	conda env create -f environment.yml -n $(conda_name)
	$(run) nodeenv -p

# Run once for an environment made before environment.yml set this, then reactivate it
tox-config:
	conda env config vars set TOX_CONFIG_FILE=tooling/tox.toml -n $(conda_name)
