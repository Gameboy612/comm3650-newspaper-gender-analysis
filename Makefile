PY ?= python

.PHONY: help fetch extract segment screen code figures report reddit test clean

help:
	@echo "make fetch     download the 77 newspaper issues from archive.org (needs network)"
	@echo "make extract   pdftotext + OCR -> corpus/work/pages.jsonl"
	@echo "make segment   column bands -> regions.jsonl"
	@echo "make screen    rule pre-screen -> screened.jsonl"
	@echo "make pages     vision coding, two-pass (the expensive stage)"
	@echo "make report    corpus summary"
	@echo "make figures   rebuild every figure from page_ads_v2.jsonl"
	@echo "make reddit    collect + code the reception corpus"
	@echo "make test      import every module"

fetch:
	$(PY) -m pipeline.collect fetch --frame corpus/frame.csv

extract:
	$(PY) -m pipeline.run extract

segment:
	$(PY) -m pipeline.run segment

screen:
	$(PY) -m pipeline.run screen

pages:
	$(PY) -m pipeline.run pages --two-pass --workers 10

report:
	$(PY) -m pipeline.run report

figures:
	$(PY) scripts/make_figures.py

reddit:
	$(PY) -m pipeline.reddit collect --per-query 100 --pages 2
	$(PY) -m pipeline.reddit sample --per-sub 220
	$(PY) -m pipeline.reddit code --batch 30 --all
	$(PY) -m pipeline.reddit compare

test:
	$(PY) -c "import pipeline.config, pipeline.client, pipeline.extract, pipeline.segment, \
	pipeline.screen, pipeline.pagecode, pipeline.layout, pipeline.taxonomy, pipeline.labels, \
	pipeline.reddit, pipeline.collect, pipeline.run; print('all modules import')"

clean:
	rm -rf __pycache__ pipeline/__pycache__ scripts/__pycache__
