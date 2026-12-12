# Tools

The scripts used to build the dataset. The ones in this folder are standalone
and run on a local Windows or Linux machine; `pipeline/` is the build pipeline
as it was run, and still has the working paths of the original build in it.

## Standalone

| Script | What it does |
|---|---|
| `cce_fetch.py` | Downloads the renewal-section page images for each catalog volume listed in `data/sources.csv`. |
| `cce_transcribe.py` | Splits each page into columns and runs an OCR model over them: `--model lighton`, `glm`, `mineru` (MinerU2.5, batched on one GPU, `--batch 15`) or `paddle` (PaddleOCR PP-OCRv5). Needs a CUDA GPU; tested on 16 GB. |
| `cce_ia_ocr.py` | Fetches the Internet Archive's own OCR text for the same pages, as a third reading. |
| `cce_compare.py` | Aligns two or more readings of a page and lists the renewal numbers, registration numbers and dates on which they disagree, voting by model family. |
| `cce_pull_pages.py` | Copies the page images listed in `data/pages_to_review.csv` out of the image folders for checking by eye. |
| `cce_problem_pages.py` | Picks the pages with the most open disagreements for re-reading. |
| `cce_local_parse.py` | Fills incomplete entries with a local model through Ollama (`qwen3:14b` was used); `--bench` scores it against a hand-checked set. |
| `cce_vision_parse.py` | The same with a vision model reading the column image (tested, not used). |
| `cce_co_renewals.py` | Converts the Copyright Office's 1978– renewal data into flat tables and links them to this dataset. See `docs/linking-copyright-office-data.md`. |
| `cce_co_merge_tabular.py` | Adds titles and claimants (with their codes) from the Office's tabular renewal export to the output of `cce_co_renewals.py`, joining on the renewal number. |

## pipeline/

Run in this order after OCR: `load.py`, `seq4.py`, `resolve4.py` (settle OCR
disagreements), `build_parsed.py` (parse with `parse_entries.py`), `fill_bare.py`
and `alt_parse.py` (use the MinerU/PaddleOCR readings for incomplete entries),
`merge_llm.py` (accept model answers that pass `validate_llm.py`), `export.py`,
then `repo_split.py` to write `data/`. `runall.py` chains the first steps. Finally `merge_stanford.py` adds the Stanford book renewals and strips section headings from titles; it works directly on `data/`. `merge_gutenberg.py` (with `gutenberg_renewals.py`) checks a section against a Project Gutenberg transcription, e.g. `merge_gutenberg.py . art 54152=54152-0.txt 54299=54299-0.txt 70611=70611-0.txt`. `merge_nypl.py . <cce-renewals>/data` merges NYPL's Part 1 data. `merge_hathi_pages.py` adds renewals from a HathiTrust PDF of pages missing in our scans; `apply_manual.py` applies pages read by eye.
Intermediate files are Python pickles under `/tmp` and are not included; the
OCR readings are large and are available on request.

`parse_entries.py` is the part most worth reusing: it encodes the entry
conventions described in `docs/entry-format.md`.
