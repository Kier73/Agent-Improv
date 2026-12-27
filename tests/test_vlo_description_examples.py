from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from frontier_multimodal.multimodal_stream_observer import (
    run_audio_wav_stream_pipeline,
    run_video_rgb24_stream_pipeline,
)
from agent_improv.vlo_packet_adapter import (
    audio_result_to_description_example,
    video_result_to_description_example,
)


class VLODescriptionExampleTests(unittest.TestCase):
    def test_audio_description_example_contains_observed_facts_not_source_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_audio_wav_stream_pipeline(
                directory,
                shift_t=65,
                pre_omega_mod8=4,
                post_omega_mod8=3,
            )
            example = audio_result_to_description_example(
                result,
                Path(directory) / "acoustic_doppler_shift.wav",
                example_id="audio.caption-65",
            )
        packet = example.input_packet
        self.assertEqual(packet.modality, "audio")
        self.assertEqual(packet.evidence_status, "verified")
        self.assertIn("sample 65", example.target_text)
        self.assertIn("from 4 to 3 modulo 8", example.target_text)
        model_input = packet.to_model_bytes()
        self.assertIn(b"transition_sample_detected", model_input)
        self.assertIn(b"post_mode_2_omega_mod8", model_input)
        self.assertNotIn(packet.source_sha256.encode(), model_input)
        self.assertNotIn(example.target_text.encode(), model_input)
        training = example.to_training_bytes()
        self.assertNotIn(packet.source_sha256.encode(), training)
        self.assertIn(example.target_text.encode(), training)

    def test_video_description_example_contains_spatiotemporal_observation(self):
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
            example = video_result_to_description_example(
                result,
                Path(directory) / "optical_grating_32x32x48.rgb24",
                example_id="video.caption-17",
            )
        packet = example.input_packet
        self.assertEqual(packet.modality, "video")
        self.assertEqual(packet.evidence_status, "verified")
        self.assertIn("frame 17", example.target_text)
        self.assertIn("kx=2 and ky=3", example.target_text)
        self.assertIn("from 1 to 5 modulo 8", example.target_text)
        model_input = packet.to_model_bytes()
        self.assertIn(b"transition_frame_detected", model_input)
        self.assertIn(b"probe_fraction_ppm", model_input)
        self.assertNotIn(packet.source_sha256.encode(), model_input)
        self.assertNotIn(example.target_text.encode(), model_input)

    def test_description_adapter_refuses_nonmatching_detection(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_audio_wav_stream_pipeline(directory)
            source = Path(directory) / "acoustic_doppler_shift.wav"
            failed = dict(result)
            failed["detected_shift_t"] = failed["ground_truth_shift_t"] + 1
            with self.assertRaises(ValueError):
                audio_result_to_description_example(
                    failed, source, example_id="audio.bad-detection"
                )


if __name__ == "__main__":
    unittest.main()
