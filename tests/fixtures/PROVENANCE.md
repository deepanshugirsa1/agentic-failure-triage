# Fixture provenance

Both JSON files are truncated excerpts of public rows, kept short enough for CI. They are not the full trajectories.

- `nebius_excerpt.json` — first cached row of `nebius/SWE-agent-trajectories`, instance `AnalogJ__lexicon-336`, model `swe-agent-llama-70b`, `target=false`, exit status `submitted (exit_context)`. Step text is cut to the opening lines. Dataset license: CC BY 4.0. Also respect the license of the underlying repository and the Llama 3.1 license for model outputs. Source: https://huggingface.co/datasets/nebius/SWE-agent-trajectories
- `nvidia_excerpt.json` — first cached row of `nvidia/Open-SWE-Traces` config `v2.0` split `sweagent`, trajectory `1661f9e1-b48d-4d5a-96f8-d1ff49877928`, instance `app-sre_qontract-reconcile_pr716`, `resolved=1`, teacher `Qwen3.8-Flash-Next`. The tool observation is cut to one path. Dataset license: CC BY 4.0. Source: https://huggingface.co/datasets/nvidia/Open-SWE-Traces

The local SWE-agent example used in `tests/test_ingest.py` is a format fixture written for the parser. It is not a recorded agent execution and is not counted in the measured ingest report.
