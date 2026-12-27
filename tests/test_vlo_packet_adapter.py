from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from frontier_multimodal.multimodal_stream_observer import (
    run_audio_wav_stream_pipeline,
    run_video_rgb24_stream_pipeline,
)
from agent_improv.vlo_packet_adapter import (
    audio_result_to_training_example,
    video_result_to_training_example,
)


class VLOTrainingAdapterTests(unittest.TestCase):
    def test_audio_pipeline_exports_pretransition_packet_and_separate_verified_label(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_audio_wav_stream_pipeline(
                directory,
                shift_t=65,
                pre_omega_mod8=4,
                post_omega_mod8=3,
            )
            source = Path(directory) / "acoustic_doppler_shift.wav"
            example = audio_result_to_training_example(
                result, source, example_id="audio.shift-65"
            )

        self.assertEqual(example.input_packet.modality, "audio")
        self.assertEqual(example.input_packet.source_sha256, result["wav_sha256"])
        self.assertEqual(example.input_packet.sequence_index, 0)
        self.assertEqual(example.target_text, '{"transition_sample":65}')
        self.assertEqual(example.target_evidence_status, "verified")
        training_bytes = example.to_training_bytes()
        self.assertNotIn(example.input_packet.source_sha256.encode(), training_bytes)
        self.assertNotIn(example.input_packet.packet_id.encode(), training_bytes)
        self.assertIn(b"TARGET_JSON=", training_bytes)
        packet_text = example.input_packet.to_token_bytes().decode("utf-8")
        self.assertNotIn("transition_sample", packet_text)
        self.assertIn("pre_mode_2_omega_mod8", packet_text)
        self.assertNotIn("lifted_post_modes", packet_text)

    def test_video_pipeline_exports_pretransition_packet_and_separate_verified_label(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_video_rgb24_stream_pipeline(
                directory,
                shift_t=17,
                kx=2,
                ky=3,
                omega_pre=1,
                omega_post=5,
                phi0=2,
            )
            source = Path(directory) / "optical_grating_32x32x48.rgb24"
            example = video_result_to_training_example(
                result, source, example_id="video.shift-17"
            )

        self.assertEqual(example.input_packet.modality, "video")
        self.assertEqual(example.input_packet.source_sha256, result["rgb24_sha256"])
        self.assertEqual(example.input_packet.sequence_index, 0)
        self.assertEqual(example.target_text, '{"transition_frame":17}')
        self.assertEqual(example.target_evidence_status, "verified")
        training_bytes = example.to_training_bytes()
        self.assertNotIn(example.input_packet.source_sha256.encode(), training_bytes)
        self.assertNotIn(example.input_packet.packet_id.encode(), training_bytes)
        self.assertIn(b"TARGET_JSON=", training_bytes)
        packet_text = example.input_packet.to_token_bytes().decode("utf-8")
        self.assertIn("kx_mod8", packet_text)
        self.assertIn("omega_pre_mod8", packet_text)
        self.assertNotIn("transition_frame", packet_text)
        self.assertNotIn("omega_post_mod8", packet_text)

    def test_adapter_rejects_failed_observer_or_source_digest_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_audio_wav_stream_pipeline(directory)
            source = Path(directory) / "acoustic_doppler_shift.wav"
            failed = dict(result)
            failed["detection_lag"] = 1
            with self.assertRaises(ValueError):
                audio_result_to_training_example(failed, source, example_id="audio.bad-lag")
            with self.assertRaises(ValueError):
                audio_result_to_training_example(result, Path(directory) / "missing.wav", example_id="audio.bad-source")

    def test_adapter_rejects_unresolved_video_sheaf(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_video_rgb24_stream_pipeline(directory)
            source = Path(directory) / "optical_grating_32x32x48.rgb24"
            failed = dict(result)
            failed["sheaf_h1_after_relift"] = {"status": "OBSTRUCTED"}
            with self.assertRaises(ValueError):
                video_result_to_training_example(failed, source, example_id="video.bad-sheaf")


if __name__ == "__main__":
    unittest.main()
