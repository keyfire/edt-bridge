#!/usr/bin/env python3
"""Export PruhaNLP/USER2-1C-code (Apache-2.0) from Hugging Face to int8 ONNX for edt-bridge-mcp.

Produces a self-contained directory ready to publish as a GitHub Release asset on keyfire/edt-bridge:
  - model-int8.onnx
  - tokenizer.json
  - tokenizer_config.json
  - export_manifest.json
  - LICENSE
  - SHA256SUMS.txt

Also verifies cosine similarity between PyTorch fp32 embeddings and quantized ONNX int8 embeddings
using edt_bridge_mcp.semantic_embed.OnnxEmbedder so broken exports fail fast before publishing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_HF_REPO = "PruhaNLP/USER2-1C-code"
DEFAULT_OPSET = 17
DEFAULT_DIMS = 256
MIN_COSINE = 0.95

APACHE_2_ATTRIBUTION = """Model weights derived from PruhaNLP/USER2-1C-code
Source: https://huggingface.co/PruhaNLP/USER2-1C-code
License: Apache License, Version 2.0 (https://www.apache.org/licenses/LICENSE-2.0)

Exported to ONNX and dynamically quantized to int8 by keyfire/edt-bridge
(scripts/export-semantic-model.py) for offline CPU inference in edt-bridge-mcp.
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Export PruhaNLP/USER2-1C-code to int8 ONNX.")
    parser.add_argument("--repo", default=DEFAULT_HF_REPO, help="Hugging Face model repository ID")
    parser.add_argument("--revision", default=None, help="Optional Hugging Face commit/tag revision")
    parser.add_argument("--out", required=True, help="Output directory for release assets")
    parser.add_argument("--opset", type=int, default=DEFAULT_OPSET, help="ONNX opset version")
    args = parser.parse_args()

    import numpy as np
    import onnx
    import torch
    from huggingface_hub import HfApi, hf_hub_download
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from transformers import AutoModel, AutoTokenizer

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_fp32 = out_dir / "_model_fp32.onnx"
    final_int8 = out_dir / "model-int8.onnx"

    api = HfApi()
    info = api.model_info(args.repo, revision=args.revision)
    resolved_sha = info.sha or (args.revision or "main")
    print(f"Source model: {args.repo} @ {resolved_sha}", flush=True)

    tokenizer = AutoTokenizer.from_pretrained(args.repo, revision=resolved_sha)
    model = AutoModel.from_pretrained(args.repo, revision=resolved_sha)
    model.eval()

    # Copy tokenizer files directly from the resolved HF commit
    for tok_name in ("tokenizer.json", "tokenizer_config.json"):
        src = Path(hf_hub_download(repo_id=args.repo, filename=tok_name, revision=resolved_sha))
        shutil.copy2(src, out_dir / tok_name)

    # Determine whether the model accepts token_type_ids
    sample = tokenizer(
        ["search_query: проверка заполнения даты отгрузки заказа"],
        return_tensors="pt",
        padding=True,
        truncation=True,
        max_length=128,
    )
    has_tti = "token_type_ids" in sample and "token_type_ids" in model.forward.__code__.co_varnames
    if has_tti:
        dummy_inputs = (sample["input_ids"], sample["attention_mask"], sample["token_type_ids"])
        input_names = ["input_ids", "attention_mask", "token_type_ids"]
        dynamic_axes = {
            "input_ids": {0: "batch", 1: "sequence"},
            "attention_mask": {0: "batch", 1: "sequence"},
            "token_type_ids": {0: "batch", 1: "sequence"},
            "last_hidden_state": {0: "batch", 1: "sequence"},
        }
    else:
        dummy_inputs = (sample["input_ids"], sample["attention_mask"])
        input_names = ["input_ids", "attention_mask"]
        dynamic_axes = {
            "input_ids": {0: "batch", 1: "sequence"},
            "attention_mask": {0: "batch", 1: "sequence"},
            "last_hidden_state": {0: "batch", 1: "sequence"},
        }

    class Wrapper(torch.nn.Module):
        def __init__(self, inner):
            super().__init__()
            self.inner = inner

        def forward(self, input_ids, attention_mask, token_type_ids=None):
            kwargs = {"input_ids": input_ids, "attention_mask": attention_mask}
            if token_type_ids is not None:
                kwargs["token_type_ids"] = token_type_ids
            out = self.inner(**kwargs)
            return out.last_hidden_state

    wrapper = Wrapper(model)
    print(f"Exporting FP32 ONNX (opset={args.opset}, inputs={input_names})...", flush=True)
    with torch.no_grad():
        torch.onnx.export(
            wrapper,
            dummy_inputs,
            str(tmp_fp32),
            input_names=input_names,
            output_names=["last_hidden_state"],
            dynamic_axes=dynamic_axes,
            opset_version=args.opset,
            do_constant_folding=True,
            dynamo=False,
        )

    onnx.checker.check_model(str(tmp_fp32))

    print("Quantizing to int8 (QInt8 dynamic)...", flush=True)
    quantize_dynamic(
        model_input=str(tmp_fp32),
        model_output=str(final_int8),
        weight_type=QuantType.QInt8,
    )
    tmp_fp32.unlink(missing_ok=True)
    # Remove any external data sidecar if created during export
    for sidecar in out_dir.glob("_model_fp32.onnx*"):
        sidecar.unlink(missing_ok=True)

    # Smoke-verify cosine similarity against PyTorch fp32 using edt_bridge_mcp.semantic_embed
    repo_root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(repo_root / "python" / "src"))
    from edt_bridge_mcp.semantic_embed import OnnxEmbedder, QUERY_PREFIX

    probes = [
        "проверка даты отгрузки заказа покупателя",
        "контроль дубликатов артикулов номенклатуры",
        "получить значение функциональной опции учет валютных операций",
    ]
    embedder = OnnxEmbedder(out_dir, dims=DEFAULT_DIMS)
    cosines: list[float] = []
    with torch.no_grad():
        for text in probes:
            enc = tokenizer(
                [QUERY_PREFIX + text],
                return_tensors="pt",
                padding=True,
                truncation=True,
                max_length=128,
            )
            pt_kwargs = {"input_ids": enc["input_ids"], "attention_mask": enc["attention_mask"]}
            if has_tti and "token_type_ids" in enc:
                pt_kwargs["token_type_ids"] = enc["token_type_ids"]
            hidden = model(**pt_kwargs).last_hidden_state.numpy()
            mask = enc["attention_mask"].numpy()[:, :, None].astype(np.float32)
            pooled = (hidden * mask).sum(axis=1) / np.clip(mask.sum(axis=1), 1e-9, None)
            pooled = pooled[0, :DEFAULT_DIMS]
            pt_vec = pooled / max(float(np.linalg.norm(pooled)), 1e-12)

            onnx_vec = np.array(embedder.encode_query(text), dtype=np.float32)
            onnx_vec = onnx_vec / max(float(np.linalg.norm(onnx_vec)), 1e-12)
            cos = float(np.dot(pt_vec, onnx_vec))
            cosines.append(cos)
            print(f"  cosine({text[:35]!r}) = {cos:.4f}", flush=True)

    min_cos = min(cosines)
    if min_cos < MIN_COSINE or any(math.isnan(c) for c in cosines):
        raise RuntimeError(f"ONNX int8 smoke check failed: min cosine {min_cos:.4f} < {MIN_COSINE}")

    manifest = {
        "source_repo": args.repo,
        "source_revision": resolved_sha,
        "source_license": "Apache-2.0",
        "exported_by": "keyfire/edt-bridge (scripts/export-semantic-model.py)",
        "exported_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "opset": args.opset,
        "quantization": "onnxruntime.quantize_dynamic(QInt8)",
        "dims": DEFAULT_DIMS,
        "max_length": 128,
        "input_names": input_names,
        "output_name": "last_hidden_state",
        "min_smoke_cosine": round(min_cos, 5),
    }
    (out_dir / "export_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (out_dir / "LICENSE").write_text(APACHE_2_ATTRIBUTION, encoding="utf-8", newline="\n")

    asset_names = [
        "model-int8.onnx",
        "tokenizer.json",
        "tokenizer_config.json",
        "export_manifest.json",
        "LICENSE",
    ]
    sums_lines = [f"{sha256_file(out_dir / name)}  {name}" for name in asset_names]
    (out_dir / "SHA256SUMS.txt").write_text("\n".join(sums_lines) + "\n", encoding="utf-8", newline="\n")

    print("\nExported assets and SHA-256:", flush=True)
    for line in sums_lines:
        print(" ", line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
