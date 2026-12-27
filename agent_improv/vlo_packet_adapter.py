"""Convert certified VLO synthetic streams into leakage-safe TEMP examples.

Only pre-transition observations enter the input packet. Ground-truth transition
positions remain in the separate TrainingExample target and label digest.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from tempsynth.multimodal import Feature, ModalityPacket, Relation, TrainingExample


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _capsule_value(result: dict[str, Any], key: str) -> Any:
    capsule = result.get("capsule")
    if isinstance(capsule, dict):
        return capsule[key]
    return getattr(capsule, key)


def _require_certified_result(
    result: dict[str, Any],
    source_path: Path,
    *,
    digest_key: str,
) -> str:
    if not Path(source_path).is_file():
        raise ValueError("VLO source media file does not exist")
    source_digest = _sha256(source_path)
    if result.get(digest_key) != source_digest:
        raise ValueError("VLO result source digest does not match the supplied media file")
    if result.get("detection_lag") != 0:
        raise ValueError("VLO transition detection must match generator ground truth")
    if _capsule_value(result, "parity_lsb_drift") != 0:
        raise ValueError("VLO native twin must have zero LSB parity drift")
    if result.get("sheaf_h1_after_relift", {}).get("status") != "RESOLVED":
        raise ValueError("VLO post-relift sheaf consistency must be resolved")
    return source_digest


def _target_digest(source_sha256: str, target: dict[str, int]) -> str:
    receipt = {
        "generator": "Kier73/Virtual-Layer-Observer",
        "source_sha256": source_sha256,
        "target": target,
        "target_evidence_status": "verified",
    }
    payload = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def audio_result_to_description_example(
    result: dict[str, Any],
    source_path: Path,
    *,
    example_id: str,
) -> TrainingExample:
    """Create a structured audio-observation-to-language example from certified results."""
    source_sha256 = _require_certified_result(result, source_path, digest_key="wav_sha256")
    detected = result.get("detected_shift_t")
    ground_truth = result.get("ground_truth_shift_t")
    pre_modes = result.get("lifted_pre_modes")
    post_modes = result.get("lifted_post_modes")
    if type(detected) is not int or detected != ground_truth:
        raise ValueError("audio detected transition must equal generator ground truth")
    if not isinstance(pre_modes, list) or len(pre_modes) != 3:
        raise ValueError("audio pre-transition lift must contain exactly three modes")
    if not isinstance(post_modes, list) or len(post_modes) != 3:
        raise ValueError("audio post-transition lift must contain exactly three modes")

    parity = int(_capsule_value(result, "parity_lsb_drift"))
    sheaf_status = str(result["sheaf_h1_after_relift"]["status"])
    pre_omega = int(pre_modes[2]["omega_mod8"])
    post_omega = int(post_modes[2]["omega_mod8"])
    features = [
        Feature("sample_rate_hz", int(result["sample_rate_hz"]), "Hz", "observed"),
        Feature("num_samples", int(result["num_samples"]), "samples", "observed"),
        Feature("transition_sample_detected", detected, "sample", "observed"),
        Feature("detection_lag", int(result["detection_lag"]), "samples", "verified"),
        Feature("pre_mode_2_omega_mod8", pre_omega, "mod8", "observed"),
        Feature("post_mode_2_omega_mod8", post_omega, "mod8", "observed"),
        Feature("parity_lsb_drift", parity, "bits", "verified"),
        Feature("sheaf_h1_status", sheaf_status, "state", "verified"),
    ]
    packet = ModalityPacket(
        packet_id=example_id,
        modality="audio",
        source_sha256=source_sha256,
        sequence_index=detected,
        features=tuple(features),
        relations=(
            Relation("pre_mode_2_omega_mod8", "changes_to", "post_mode_2_omega_mod8", "verified"),
            Relation("transition_sample_detected", "marks_change_between", "pre_mode_2_omega_mod8", "derived"),
        ),
        evidence_status="verified",
        uncertainty_ppm=0,
    )
    target_text = (
        f"Audio transition observed at sample {detected}: harmonic mode 2 changes "
        f"from {pre_omega} to {post_omega} modulo 8; parity LSB drift is {parity}; "
        f"sheaf H1 is {sheaf_status.lower()}."
    )
    return TrainingExample(
        example_id=example_id,
        task="describe_audio_transition",
        input_packet=packet,
        target_text=target_text,
        target_source_sha256=_target_digest(source_sha256, {"description": target_text}),
        target_evidence_status="verified",
    )


def video_result_to_description_example(
    result: dict[str, Any],
    source_path: Path,
    *,
    example_id: str,
) -> TrainingExample:
    """Create a structured video-observation-to-language example from certified results."""
    source_sha256 = _require_certified_result(result, source_path, digest_key="rgb24_sha256")
    detected = result.get("detected_shift_t")
    ground_truth = result.get("ground_truth_shift_t")
    law = result.get("lifted_dispersion_law")
    if type(detected) is not int or detected != ground_truth:
        raise ValueError("video detected transition must equal generator ground truth")
    if not isinstance(law, dict):
        raise ValueError("video lifted dispersion law is missing")
    k3_defects = int(result.get("k3_spatial_defects", -1))
    if k3_defects != 0:
        raise ValueError("video spatial K3 guard must be defect-free")

    parity = int(_capsule_value(result, "parity_lsb_drift"))
    sheaf_status = str(result["sheaf_h1_after_relift"]["status"])
    kx, ky = int(law["kx"]), int(law["ky"])
    omega_pre, omega_post = int(law["omega_pre"]), int(law["omega_post"])
    probe_fraction = int(result["probe_fraction_ppm"])
    features = (
        Feature("frame_count", int(result["frames"]), "frames", "observed"),
        Feature("frame_height", int(result["height"]), "pixels", "observed"),
        Feature("frame_width", int(result["width"]), "pixels", "observed"),
        Feature("channel_count", int(result["channels"]), "channels", "observed"),
        Feature("transition_frame_detected", detected, "frame", "observed"),
        Feature("kx_mod8", kx, "mod8", "observed"),
        Feature("ky_mod8", ky, "mod8", "observed"),
        Feature("omega_pre_mod8", omega_pre, "mod8", "observed"),
        Feature("omega_post_mod8", omega_post, "mod8", "observed"),
        Feature("phi0_pre_mod8", int(law["phi0_pre"]), "mod8", "observed"),
        Feature("probe_fraction_ppm", probe_fraction, "ppm", "verified"),
        Feature("parity_lsb_drift", parity, "bits", "verified"),
        Feature("sheaf_h1_status", sheaf_status, "state", "verified"),
        Feature("k3_spatial_defects", k3_defects, "count", "verified"),
    )
    packet = ModalityPacket(
        packet_id=example_id,
        modality="video",
        source_sha256=source_sha256,
        sequence_index=detected,
        features=features,
        relations=(
            Relation("kx_mod8", "spatial_axis_x", "ky_mod8", "derived"),
            Relation("omega_pre_mod8", "changes_to", "omega_post_mod8", "verified"),
        ),
        evidence_status="verified",
        uncertainty_ppm=0,
    )
    target_text = (
        f"Video transition observed at frame {detected}: spatial law kx={kx} and ky={ky}; "
        f"temporal frequency changes from {omega_pre} to {omega_post} modulo 8; "
        f"sparse probe fraction is {probe_fraction} ppm; parity LSB drift is {parity}; "
        f"sheaf H1 is {sheaf_status.lower()}."
    )
    return TrainingExample(
        example_id=example_id,
        task="describe_video_transition",
        input_packet=packet,
        target_text=target_text,
        target_source_sha256=_target_digest(source_sha256, {"description": target_text}),
        target_evidence_status="verified",
    )


def audio_result_to_training_example(
    result: dict[str, Any],
    source_path: Path,
    *,
    example_id: str,
) -> TrainingExample:
    """Build a packet from only pre-transition audio observations and isolate its label."""
    source_sha256 = _require_certified_result(result, source_path, digest_key="wav_sha256")
    ground_truth = result.get("ground_truth_shift_t")
    modes = result.get("lifted_pre_modes")
    if type(ground_truth) is not int or ground_truth < 0:
        raise ValueError("audio ground-truth transition sample is invalid")
    if not isinstance(modes, list) or len(modes) != 3:
        raise ValueError("audio pre-transition lift must contain exactly three modes")

    features = [
        Feature("sample_rate_hz", int(result["sample_rate_hz"]), "Hz", "observed"),
        Feature("num_samples", int(result["num_samples"]), "samples", "observed"),
        Feature("pre_observation_window_samples", 16, "samples", "observed"),
        Feature(
            "pre_lifter_reframing_mismatches",
            int(result["pre_lifter_reframing_mismatches"]),
            "count",
            "observed",
        ),
        Feature("pre_lifter_k3_defects", int(result["pre_lifter_k3_defects"]), "count", "observed"),
    ]
    for index, mode in enumerate(modes):
        features.extend((
            Feature(f"pre_mode_{index}_omega_mod8", int(mode["omega_mod8"]), "mod8", "observed"),
            Feature(f"pre_mode_{index}_phi0_mod8", int(mode["phi0_mod8"]), "mod8", "observed"),
            Feature(f"pre_mode_{index}_amplitude_q12", int(mode["amplitude_q12"]), "Q12", "observed"),
        ))

    packet = ModalityPacket(
        packet_id=example_id,
        modality="audio",
        source_sha256=source_sha256,
        sequence_index=0,
        features=tuple(features),
        relations=(
            Relation("pre_mode_0_omega_mod8", "co_observed_with", "pre_mode_1_omega_mod8", "derived"),
            Relation("pre_mode_1_omega_mod8", "co_observed_with", "pre_mode_2_omega_mod8", "derived"),
        ),
        evidence_status="observed",
    )
    target = {"transition_sample": ground_truth}
    return TrainingExample(
        example_id=example_id,
        task="predict_audio_transition_sample",
        input_packet=packet,
        target_text=json.dumps(target, sort_keys=True, separators=(",", ":")),
        target_source_sha256=_target_digest(source_sha256, target),
        target_evidence_status="verified",
    )


def video_result_to_training_example(
    result: dict[str, Any],
    source_path: Path,
    *,
    example_id: str,
) -> TrainingExample:
    """Build a packet from pre-transition video law and isolate its frame label."""
    source_sha256 = _require_certified_result(result, source_path, digest_key="rgb24_sha256")
    ground_truth = result.get("ground_truth_shift_t")
    law = result.get("lifted_dispersion_law")
    if type(ground_truth) is not int or ground_truth < 0:
        raise ValueError("video ground-truth transition frame is invalid")
    if not isinstance(law, dict):
        raise ValueError("video pre-transition dispersion law is missing")
    if int(result.get("k3_spatial_defects", -1)) != 0:
        raise ValueError("video spatial K3 guard must be defect-free")

    features = (
        Feature("frame_count", int(result["frames"]), "frames", "observed"),
        Feature("frame_height", int(result["height"]), "pixels", "observed"),
        Feature("frame_width", int(result["width"]), "pixels", "observed"),
        Feature("channel_count", int(result["channels"]), "channels", "observed"),
        Feature("pre_observation_frames", 2, "frames", "observed"),
        Feature("kx_mod8", int(law["kx"]), "mod8", "observed"),
        Feature("ky_mod8", int(law["ky"]), "mod8", "observed"),
        Feature("omega_pre_mod8", int(law["omega_pre"]), "mod8", "observed"),
        Feature("phi0_pre_mod8", int(law["phi0_pre"]), "mod8", "observed"),
        Feature("k3_spatial_defects", 0, "count", "verified"),
    )
    packet = ModalityPacket(
        packet_id=example_id,
        modality="video",
        source_sha256=source_sha256,
        sequence_index=0,
        features=features,
        relations=(
            Relation("kx_mod8", "spatial_axis_x", "ky_mod8", "derived"),
            Relation("omega_pre_mod8", "temporal_law_for", "phi0_pre_mod8", "derived"),
        ),
        evidence_status="observed",
    )
    target = {"transition_frame": ground_truth}
    return TrainingExample(
        example_id=example_id,
        task="predict_video_transition_frame",
        input_packet=packet,
        target_text=json.dumps(target, sort_keys=True, separators=(",", ":")),
        target_source_sha256=_target_digest(source_sha256, target),
        target_evidence_status="verified",
    )
