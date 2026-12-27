"""CPU end-to-end bridge: VLO raw media -> VLD Q16.16 -> Gemma text -> joint vector.

The audio and vision ribosomes are deterministic algorithmic transforms, not
claimed to be trained general-purpose modality encoders. Text uses the verified
EmbeddingGemma 2 bidirectional encoder. The joint vector is a fixed fusion
operator, not a learned cross-modal alignment.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import time
import wave

import torch

ROOT = Path(__file__).resolve().parents[1]
VLD_ROOT = Path(os.environ["VLD_ROOT"]).resolve()
VLO_ROOT = Path(os.environ["VLO_ROOT"]).resolve()
for path in (ROOT, VLD_ROOT / "src", VLO_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from gtn_activation_repair.gemma2_text_runner import (
    forward_embeddinggemma2_text,
    load_lm_weights_from_gtn2c,
    load_tokenizer,
    tokenize_batch,
)
from vld_genomic_algebra.vld_audio_ribosome import (
    audio_12l_conformer_forward_q16,
    fuse_trimodal_768_q16,
)
from vld_genomic_algebra.vld_vision_ribosome import (
    sha256_i32_vec,
    vision_16l_forward_q16,
)
from frontier_multimodal.multimodal_stream_observer import (
    run_audio_wav_stream_pipeline,
    run_video_rgb24_stream_pipeline,
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pcm_to_q16_frames(path: Path, *, frame_count: int = 8, dim: int = 768) -> list[list[int]]:
    with wave.open(str(path), "rb") as wav:
        channels = wav.getnchannels()
        sample_width = wav.getsampwidth()
        if channels != 1 or sample_width != 2:
            raise ValueError("CPU bridge expects mono 16-bit PCM WAV")
        raw = wav.readframes(wav.getnframes())
    sample_count = len(raw) // 2
    if sample_count < frame_count:
        raise ValueError("audio source is too short for requested frame count")
    samples = struct.unpack("<" + "h" * sample_count, raw)
    frames = []
    for frame_index in range(frame_count):
        frame_start = frame_index * sample_count // frame_count
        frame_end = (frame_index + 1) * sample_count // frame_count
        segment_len = frame_end - frame_start
        vector = []
        for feature_index in range(dim):
            left = frame_start + feature_index * segment_len // dim
            right = frame_start + (feature_index + 1) * segment_len // dim
            if right <= left:
                right = min(frame_end, left + 1)
            if right <= left:
                value = samples[min(left, sample_count - 1)]
            else:
                value = sum(samples[left:right]) // (right - left)
            vector.append(max(-2147483648, min(2147483647, value * 2)))
        frames.append(vector)
    return frames


def rgb24_frame_to_q16_patches(
    path: Path,
    *,
    width: int,
    height: int,
    frame_count: int,
    frame_index: int,
) -> list[list[int]]:
    if width != 32 or height != 32:
        raise ValueError("initial CPU bridge expects the VLO 32x32 RGB24 fixture")
    frame_bytes = width * height * 3
    raw = path.read_bytes()
    if len(raw) != frame_bytes * frame_count:
        raise ValueError("RGB24 file length does not match declared frame geometry")
    if not 0 <= frame_index < frame_count:
        raise ValueError("frame_index is outside the video sequence")
    frame = raw[frame_index * frame_bytes : (frame_index + 1) * frame_bytes]
    patches = []
    for patch_row in range(4):
        for patch_col in range(4):
            vector = []
            # Nearest-neighbour 2x upsample: each 8x8 RGB patch becomes 16x16x3=768.
            for local_y in range(16):
                source_y = patch_row * 8 + local_y // 2
                for local_x in range(16):
                    source_x = patch_col * 8 + local_x // 2
                    offset = (source_y * width + source_x) * 3
                    for channel in range(3):
                        vector.append((int(frame[offset + channel]) - 128) * 512)
            if len(vector) != 768:
                raise RuntimeError("vision patch encoder emitted an invalid dimension")
            patches.append(vector)
    return patches


def main() -> None:
    torch.set_num_threads(2)
    torch.set_grad_enabled(False)
    if torch.cuda.is_available():
        raise RuntimeError("multimodal bridge smoke test must run on CPU")
    torch.manual_seed(20261227)

    tokenizer_path = Path(os.environ["AGENT_IMPROV_TOKENIZER_PATH"])
    tokenizer_sha256 = sha256_file(tokenizer_path)
    expected_tokenizer_sha256 = "4d777ef5bdc1aa36227abdfb77c3e49e7b9c892d16e1b6bda41c393504828be4"
    if tokenizer_sha256 != expected_tokenizer_sha256:
        raise RuntimeError("tokenizer digest differs from the pinned EmbeddingGemma 2 revision")

    tokenizer = load_tokenizer()
    caption = (
        "A synthetic audio signal and RGB video show a measured temporal "
        "transition in harmonic mode and spatial optical phase."
    )
    input_ids, attention_mask = tokenize_batch(tokenizer, [caption], max_len=64)

    load_start = time.perf_counter()
    weights, load_receipt = load_lm_weights_from_gtn2c(verify_seals=True)
    load_seconds = time.perf_counter() - load_start
    if load_receipt["lm_chunks_loaded"] != load_receipt["lm_chunks_seal_verified"]:
        raise RuntimeError("not all loaded Gemma text chunks passed seal verification")
    if load_receipt["lm_tensors_decoded"] != 413:
        raise RuntimeError("unexpected Gemma text-tower tensor count")

    text_start = time.perf_counter()
    with torch.inference_mode():
        text_embeddings, _ = forward_embeddinggemma2_text(
            weights, input_ids, attention_mask, capture_activations=False
        )
        text_embeddings_repeat, _ = forward_embeddinggemma2_text(
            weights, input_ids, attention_mask, capture_activations=False
        )
    text_seconds = time.perf_counter() - text_start
    if tuple(text_embeddings.shape) != (1, 768):
        raise RuntimeError(f"unexpected text embedding shape: {tuple(text_embeddings.shape)}")
    text_q16 = [
        int(round(float(value) * 65536.0))
        for value in text_embeddings[0].detach().cpu().tolist()
    ]
    if len(text_q16) != 768:
        raise RuntimeError("text embedding quantization changed vector dimension")
    text_repeat_q16 = [
        int(round(float(value) * 65536.0))
        for value in text_embeddings_repeat[0].detach().cpu().tolist()
    ]
    if sha256_i32_vec(text_q16) != sha256_i32_vec(text_repeat_q16):
        raise RuntimeError("Gemma text encoder is not deterministic on repeated CPU inference")

    with tempfile.TemporaryDirectory(prefix="agent-improv-trimodal-") as directory:
        root = Path(directory)
        audio_result = run_audio_wav_stream_pipeline(
            str(root),
            shift_t=65,
            pre_omega_mod8=4,
            post_omega_mod8=3,
        )
        video_result = run_video_rgb24_stream_pipeline(
            str(root),
            shift_t=13,
            kx=3,
            ky=1,
            omega_pre=2,
            omega_post=5,
            phi0=1,
        )
        audio_path = root / "acoustic_doppler_shift.wav"
        video_path = root / "optical_grating_32x32x48.rgb24"

        audio_frames = pcm_to_q16_frames(audio_path)
        audio_start = time.perf_counter()
        audio_q16 = audio_12l_conformer_forward_q16(
            audio_frames, dim=768, layers=12
        )
        audio_repeat_q16 = audio_12l_conformer_forward_q16(
            audio_frames, dim=768, layers=12
        )
        audio_seconds = time.perf_counter() - audio_start
        if sha256_i32_vec(audio_q16) != sha256_i32_vec(audio_repeat_q16):
            raise RuntimeError("VLD audio ribosome is not deterministic on repeated input")

        video_meta = {
            "width": video_result["width"],
            "height": video_result["height"],
            "frames": video_result["frames"],
        }
        frame_index = min(max(int(video_result["detected_shift_t"]), 0), video_meta["frames"] - 1)
        patches = rgb24_frame_to_q16_patches(
            video_path,
            width=video_meta["width"],
            height=video_meta["height"],
            frame_count=video_meta["frames"],
            frame_index=frame_index,
        )
        vision_start = time.perf_counter()
        vision_q16 = vision_16l_forward_q16(
            patches, grid_h=4, grid_w=4, dim=768, layers=16
        )
        vision_repeat_q16 = vision_16l_forward_q16(
            patches, grid_h=4, grid_w=4, dim=768, layers=16
        )
        vision_seconds = time.perf_counter() - vision_start
        if sha256_i32_vec(vision_q16) != sha256_i32_vec(vision_repeat_q16):
            raise RuntimeError("VLD vision ribosome is not deterministic on repeated input")

        fusion_start = time.perf_counter()
        joint = fuse_trimodal_768_q16(text_q16, vision_q16, audio_q16)
        joint_repeat = fuse_trimodal_768_q16(text_q16, vision_q16, audio_q16)
        if joint["raw_sha256"] != joint_repeat["raw_sha256"]:
            raise RuntimeError("trimodal fusion is not deterministic on repeated input")
        fusion_seconds = time.perf_counter() - fusion_start

        if not all(len(vector) == 768 for vector in (text_q16, audio_q16, vision_q16, joint["raw_768"])):
            raise RuntimeError("one or more modality vectors are not 768-dimensional")
        if set(joint["mrl_slices"]) != {128, 256, 512, 768}:
            raise RuntimeError("joint MRL slices are incomplete")

        receipt = {
            "schema": "agent-improv.trimodal-cpu-bridge.v1",
            "execution_device": "cpu",
            "representation_status": "deterministic_fusion_not_learned_cross_modal_alignment",
            "text_encoder": {
                "model": "google/embeddinggemma-2",
                "role": "bidirectional_text_embedding_encoder",
                "tokenizer_revision": "75c274c824f336ceab700681334ea7f15c71edb5",
                "tokenizer_sha256": tokenizer_sha256,
                "embedding_dimensions": 768,
                "embedding_sha256_q16": sha256_i32_vec(text_q16),
                "weight_receipt": load_receipt,
                "load_seconds": load_seconds,
                "forward_seconds": text_seconds,
            },
            "audio": {
                "source_sha256": sha256_file(audio_path),
                "source_bytes": audio_path.stat().st_size,
                "observer_detected_shift_t": audio_result["detected_shift_t"],
                "observer_detection_lag": audio_result["detection_lag"],
                "feature_shape": [len(audio_frames), 768],
                "ribosome": "vld_audio_12l_conformer_q16",
                "embedding_sha256": sha256_i32_vec(audio_q16),
                "forward_seconds": audio_seconds,
            },
            "vision": {
                "source_sha256": sha256_file(video_path),
                "source_bytes": video_path.stat().st_size,
                "observer_detected_shift_t": video_result["detected_shift_t"],
                "observer_detection_lag": video_result["detection_lag"],
                "frame_geometry": video_meta,
                "selected_frame_index": frame_index,
                "feature_shape": [len(patches), 768],
                "ribosome": "vld_vision_16l_axial_rope_q16",
                "embedding_sha256": sha256_i32_vec(vision_q16),
                "forward_seconds": vision_seconds,
            },
            "determinism_checks": {
                "text_encoder_repeat_match": True,
                "audio_ribosome_repeat_match": True,
                "vision_ribosome_repeat_match": True,
                "joint_fusion_repeat_match": True,
            },
            "joint": {
                "dimensions": 768,
                "fusion": "fixed_q16_text_1_2_vision_1_4_audio_1_4",
                "raw_sha256": joint["raw_sha256"],
                "mrl_sha256": joint["mrl_sha256"],
                "fusion_seconds": fusion_seconds,
            },
            "limitations": [
                "Audio and vision features are deterministic Q16.16 transforms over synthetic VLO fixtures.",
                "The fixed fusion weights do not establish learned semantic alignment.",
                "The text tower is a bidirectional embedding encoder, not the causal byte decoder.",
                "This smoke test verifies a CPU representation bridge, not open-domain multimodal understanding.",
            ],
        }
        output = Path(os.environ.get("TRIMODAL_BRIDGE_RECEIPT", "trimodal-cpu-bridge-receipt.json"))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
