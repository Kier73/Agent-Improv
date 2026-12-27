"""Train and evaluate a CPU byte-LM on certified synthetic multimodal descriptions.

The model learns to verbalize structured observer results. It is not trained to
infer transitions from raw pixels/waveforms and must not be presented as an
open-domain audio/video understanding model.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import tempfile
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tempsynth.byte_ngram import BOS, EOS, ByteNGramModel
from frontier_multimodal.multimodal_stream_observer import (
    run_audio_wav_stream_pipeline,
    run_video_rgb24_stream_pipeline,
)
from agent_improv.packet_bridge import packet_to_observation_context
from agent_improv.cpu_language_adapter import CPUByteLanguageAdapter
from agent_improv.vlo_packet_adapter import (
    audio_result_to_description_example,
    video_result_to_description_example,
)


AUDIO_CASES = {
    "train": ((33, 3, 4), (49, 3, 4), (81, 4, 3), (97, 4, 3)),
    "validation": ((65, 4, 3), (113, 3, 4)),
    "challenge": ((17, 3, 4), (129, 4, 3)),
}
VIDEO_CASES = {
    "train": (
        (9, 1, 2, 1, 3, 0),
        (25, 1, 2, 1, 3, 0),
        (41, 1, 2, 1, 3, 0),
        (33, 2, 3, 1, 5, 2),
    ),
    "validation": (
        (17, 2, 3, 1, 5, 2),
        (29, 2, 3, 1, 5, 2),
    ),
    "challenge": (
        (13, 3, 1, 2, 5, 1),
        (37, 3, 1, 2, 5, 1),
    ),
}


def build_examples() -> dict[str, list]:
    splits: dict[str, list] = {name: [] for name in ("train", "validation", "challenge")}
    for split, cases in AUDIO_CASES.items():
        for index, (shift_t, pre_omega, post_omega) in enumerate(cases):
            example_id = f"audio.{split}.{index:02d}"
            with tempfile.TemporaryDirectory(prefix="vlo-audio-") as directory:
                result = run_audio_wav_stream_pipeline(
                    directory,
                    shift_t=shift_t,
                    pre_omega_mod8=pre_omega,
                    post_omega_mod8=post_omega,
                )
                example = audio_result_to_description_example(
                    result,
                    Path(directory) / "acoustic_doppler_shift.wav",
                    example_id=example_id,
                )
            splits[split].append(example)

    for split, cases in VIDEO_CASES.items():
        for index, (shift_t, kx, ky, omega_pre, omega_post, phi0) in enumerate(cases):
            example_id = f"video.{split}.{index:02d}"
            with tempfile.TemporaryDirectory(prefix="vlo-video-") as directory:
                result = run_video_rgb24_stream_pipeline(
                    directory,
                    shift_t=shift_t,
                    kx=kx,
                    ky=ky,
                    omega_pre=omega_pre,
                    omega_post=omega_post,
                    phi0=phi0,
                )
                example = video_result_to_description_example(
                    result,
                    Path(directory) / "optical_grating_32x32x48.rgb24",
                    example_id=example_id,
                )
            splits[split].append(example)

    all_digests = [
        example.input_packet.source_sha256
        for examples in splits.values()
        for example in examples
    ]
    if len(all_digests) != len(set(all_digests)):
        raise RuntimeError("raw media source digests overlap across examples/splits")
    if any(example.target_evidence_status != "verified" for examples in splits.values() for example in examples):
        raise RuntimeError("unverified targets entered the description dataset")
    return splits


def generate_predictions(model: ByteNGramModel, examples: list) -> tuple[list[dict[str, Any]], float]:
    adapter = CPUByteLanguageAdapter(model, hashlib.sha256(model.to_json_bytes()).hexdigest())
    results = []
    correct = 0
    for example in examples:
        context = packet_to_observation_context(example.input_packet)
        candidate = adapter.generate(context, task=example.task, max_new_tokens=256)
        generated = bytes.fromhex(candidate.output_hex).decode("utf-8", errors="replace")
        try:
            predicted, _ = json.JSONDecoder().raw_decode(generated.lstrip())
        except json.JSONDecodeError:
            predicted = None
        exact_match = predicted == example.target_text
        correct += int(exact_match)
        results.append({
            "example_id": example.example_id,
            "task": example.task,
            "expected": example.target_text,
            "generated": generated,
            "predicted": predicted,
            "exact_match": exact_match,
            "output_sha256": candidate.output_sha256,
        })
    return results, correct / max(len(examples), 1)


def conditional_target_metrics(model: ByteNGramModel, examples: list) -> dict[str, Any]:
    """Score only the target continuation conditioned on its exact model prompt."""
    weighted_loss = 0.0
    token_count = 0
    for example in examples:
        context = packet_to_observation_context(example.input_packet)
        prompt = CPUByteLanguageAdapter.prompt_bytes(context, example.task)
        target_json = json.dumps(
            example.target_text, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        target = target_json + b"\nEND_EXAMPLE\n"
        history = [BOS] * model.order + list(prompt)
        for symbol in (*target, EOS):
            probability = model.probability(history, symbol)
            weighted_loss -= math.log2(probability)
            token_count += 1
            history.append(symbol)
            if len(history) > model.order:
                history = history[-model.order:] if model.order else []
    mean_bits = weighted_loss / max(token_count, 1)
    return {
        "example_count": len(examples),
        "target_token_count_including_eos": token_count,
        "bits_per_token": mean_bits,
        "perplexity": 2.0 ** mean_bits,
    }


def evaluate_model(model: ByteNGramModel, validation: list, challenge: list) -> dict[str, Any]:
    return {
        "order": model.order,
        "validation": conditional_target_metrics(model, validation),
        "challenge": conditional_target_metrics(model, challenge),
        "fingerprint": model.fingerprint,
    }


def run(output_dir: Path) -> dict[str, Any]:
    splits = build_examples()
    train_docs = [example.to_training_bytes() for example in splits["train"]]
    validation = splits["validation"]
    challenge = splits["challenge"]
    validation_docs = [example.to_training_bytes() for example in validation]
    challenge_docs = [example.to_training_bytes() for example in challenge]

    baseline = ByteNGramModel.train(train_docs, order=0)
    baseline_metrics = evaluate_model(baseline, validation, challenge)

    candidates = [
        ByteNGramModel.train(train_docs, order=order)
        for order in range(1, 9)
    ]
    candidate_metrics = [
        evaluate_model(model, validation, challenge)
        for model in candidates
    ]
    selected_index = min(
        range(len(candidate_metrics)),
        key=lambda index: (
            candidate_metrics[index]["validation"]["bits_per_token"],
            candidate_metrics[index]["order"],
        ),
    )
    selected = candidates[selected_index]
    selected_metrics = candidate_metrics[selected_index]

    baseline_validation_predictions, baseline_validation_exact = generate_predictions(
        baseline, validation
    )
    baseline_challenge_predictions, baseline_challenge_exact = generate_predictions(
        baseline, challenge
    )
    selected_validation_predictions, selected_validation_exact = generate_predictions(
        selected, validation
    )
    selected_challenge_predictions, selected_challenge_exact = generate_predictions(
        selected, challenge
    )
    baseline_metrics["validation_exact_match"] = baseline_validation_exact
    baseline_metrics["challenge_exact_match"] = baseline_challenge_exact
    selected_metrics["validation_exact_match"] = selected_validation_exact
    selected_metrics["challenge_exact_match"] = selected_challenge_exact

    baseline_validation = baseline_metrics["validation"]["bits_per_token"]
    baseline_challenge = baseline_metrics["challenge"]["bits_per_token"]
    validation_gain = (
        (baseline_validation - selected_metrics["validation"]["bits_per_token"])
        / baseline_validation
        if baseline_validation > 0
        else 0.0
    )
    challenge_ratio = (
        selected_metrics["challenge"]["bits_per_token"] / baseline_challenge
        if baseline_challenge > 0
        else float("inf")
    )
    exact_generation_gain = (
        selected_validation_exact > baseline_validation_exact
        and selected_challenge_exact > baseline_challenge_exact
    )
    promotion = (
        "ELIGIBLE_CANDIDATE"
        if validation_gain > 0 and challenge_ratio <= 1.0 and exact_generation_gain
        else "REJECTED"
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    model_bytes = selected.to_json_bytes()
    model_path = output_dir / "vlo-description-byte-model.json"
    model_path.write_bytes(model_bytes)
    model_file_sha256 = hashlib.sha256(model_bytes).hexdigest()

    dataset_manifest = {
        split: [
            {
                "example_id": example.example_id,
                "task": example.task,
                "modality": example.input_packet.modality,
                "source_sha256": example.input_packet.source_sha256,
                "packet_fingerprint": example.input_packet.fingerprint,
                "target_sha256": hashlib.sha256(example.target_text.encode("utf-8")).hexdigest(),
                "target_evidence_status": example.target_evidence_status,
            }
            for example in examples
        ]
        for split, examples in splits.items()
    }
    receipt = {
        "schema": "agent-improv.vlo-description-training-receipt.v1",
        "algorithm": "deterministic_cpu_integer_count_byte_ngram",
        "task": "structured_synthetic_audio_video_observation_to_text",
        "training_state": "integer_counts_only",
        "split_sizes": {split: len(examples) for split, examples in splits.items()},
        "dataset": dataset_manifest,
        "baseline": baseline_metrics,
        "baseline_generation": {
            "validation": baseline_validation_predictions,
            "challenge": baseline_challenge_predictions,
        },
        "candidates": candidate_metrics,
        "selected": selected_metrics,
        "selected_generation": {
            "validation": selected_validation_predictions,
            "challenge": selected_challenge_predictions,
        },
        "exact_generation_gain": exact_generation_gain,
        "validation_gain_fraction_vs_unigram": validation_gain,
        "challenge_guard_ratio_vs_unigram": challenge_ratio,
        "promotion": promotion,
        "model_file": model_path.name,
        "model_file_sha256": model_file_sha256,
        "model_fingerprint": selected.fingerprint,
        "limitations": [
            "Synthetic Signal8 audio and optical-grating RGB24 only.",
            "The model verbalizes certified observer features; it does not infer transitions from raw media.",
            "This is a byte n-gram baseline, not a neural multimodal decoder.",
        ],
    }
    receipt_path = output_dir / "training-receipt.json"
    receipt_path.write_text(
        json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/vlo-description-model"))
    args = parser.parse_args()
    receipt = run(args.output_dir)
    print(json.dumps({
        "split_sizes": receipt["split_sizes"],
        "selected_order": receipt["selected"]["order"],
        "validation_gain_fraction_vs_unigram": receipt["validation_gain_fraction_vs_unigram"],
        "challenge_guard_ratio_vs_unigram": receipt["challenge_guard_ratio_vs_unigram"],
        "validation_exact_match": receipt["selected"]["validation_exact_match"],
        "challenge_exact_match": receipt["selected"]["challenge_exact_match"],
        "promotion": receipt["promotion"],
        "model_fingerprint": receipt["model_fingerprint"],
    }, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
