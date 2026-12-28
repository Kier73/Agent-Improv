import math
import unittest

from compression_heuristics import AdaptiveByteModel
from compression_heuristics.arithmetic import _frequencies, compress, decompress
from compression_heuristics import Earn, Nav, universal_features


class AdaptiveByteModelTests(unittest.TestCase):
    def test_core_codec_does_not_require_numpy(self):
        import subprocess
        import sys
        script = """
import sys
class BlockNumpy:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'numpy' or fullname.startswith('numpy.'):
            raise ImportError('NumPy blocked by test')
sys.meta_path.insert(0, BlockNumpy())
from compression_heuristics import AdaptiveByteModel, Nav, compress, decompress
payload = b'pure-python-byte-model' * 3
assert decompress(compress(payload)) == payload
assert AdaptiveByteModel().predict_proba(65) > 0
assert 0 <= Nav(actions=2, seed=1)('state') < 2
"""
        completed = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_uniform_prior(self):
        model = AdaptiveByteModel(max_order=4)
        distribution = model.predict_distribution()
        self.assertEqual(len(distribution), 256)
        self.assertAlmostEqual(math.fsum(distribution), 1.0)
        self.assertTrue(all(abs(p - 1 / 256) < 1e-12 for p in distribution))

    def test_component_distributions_normalize(self):
        model = AdaptiveByteModel(max_order=5)
        model.score(b"abracadabra" * 4)
        for depth in range(model.max_order):
            probs = [model.component_probabilities(i)[depth] for i in range(256)]
            self.assertAlmostEqual(math.fsum(probs), 1.0, places=11)

    def test_prediction_is_read_only(self):
        model = AdaptiveByteModel()
        before = (bytes(model.history), list(model.weights))
        model.predict_distribution()
        self.assertEqual(before, (bytes(model.history), list(model.weights)))

    def test_strict_prequential_scoring(self):
        a, b = AdaptiveByteModel(), AdaptiveByteModel()
        payload = b"ABRACADABRA" * 40
        self.assertEqual(a.score(payload), b.score(payload))
        self.assertEqual(a.history, payload)
        self.assertEqual(a.weights, b.weights)
        self.assertAlmostEqual(AdaptiveByteModel().observe(65), 8.0)

    def test_weight_simplex(self):
        model = AdaptiveByteModel(max_order=8)
        model.score(bytes(range(256)) * 2)
        self.assertAlmostEqual(math.fsum(model.weights), 1.0, places=12)
        self.assertTrue(all(w > 0 for w in model.weights))

    def test_integer_frequency_quantization(self):
        for distribution in ([1 / 256] * 256, [1.0] + [0.0] * 255,
                             [1e-12] * 255 + [1.0]):
            frequencies, cumulative = _frequencies(distribution)
            self.assertEqual(sum(frequencies), 1 << 16)
            self.assertEqual(cumulative[-1], 1 << 16)
            self.assertTrue(all(f > 0 for f in frequencies))

    def test_lossless_round_trips(self):
        cases = [
            b"",
            b"A",
            b"ABRACADABRA" * 30,
            bytes(range(256)),
            bytes(range(256)) * 3,
            bytes((i * 73 + i // 7) % 256 for i in range(4096)),
            bytes((i * 17) % 256 for i in range(2048)),
        ]
        for payload in cases:
            with self.subTest(length=len(payload)):
                encoded = compress(payload)
                self.assertEqual(decompress(encoded), payload)

    def test_randomized_round_trips(self):
        import random
        rng = random.Random(731)
        for length in (2, 3, 7, 31, 255, 256, 257, 1024):
            payload = bytes(rng.randrange(256) for _ in range(length))
            self.assertEqual(decompress(compress(payload)), payload)

    def test_universal_features_shape_and_finiteness(self):
        import numpy as np
        rng = np.random.default_rng(42)
        cases = [
            rng.normal(size=32),
            rng.normal(size=(12, 12)),
            rng.normal(size=(10, 14)),
            rng.normal(size=(5, 6, 7)),
        ]
        for value in cases:
            feature = universal_features(value)
            self.assertEqual(feature.shape, (64,))
            self.assertTrue(np.all(np.isfinite(feature)))
            self.assertTrue(np.allclose(feature, universal_features(value)))

    def test_earn_zero_prior_and_online_updates(self):
        import numpy as np
        learner = Earn(feature_dim=3, classes=2)
        self.assertEqual(learner( [1.0, 0.0, 0.0] ), 0)
        self.assertTrue(np.all(learner.weights == 0))
        for i in range(40):
            x = np.array([1.0 if i % 2 == 0 else -1.0, 0.5, 1.0])
            learner(x, 0 if i % 2 == 0 else 1)
        self.assertTrue(np.all(np.isfinite(learner.weights)))
        self.assertTrue(np.all(np.isfinite(learner.inverse_covariance)))
        learner.reset()
        self.assertTrue(np.all(learner.weights == 0))

    def test_structural_input_validation(self):
        import numpy as np
        for value in ([], [1.0, float("nan")], [1.0]):
            with self.assertRaises(ValueError):
                universal_features(value)
        with self.assertRaises(ValueError):
            universal_features([1.0, 2.0], output_dim=0)
        with self.assertRaises(ValueError):
            Earn(feature_dim=0, classes=2)

    def test_nav_is_deterministic_and_learns_transitions(self):
        a = Nav(actions=3, context_order=2, seed=17)
        b = Nav(actions=3, context_order=2, seed=17)
        observations = ["start", "left", "goal", "start", "right", "goal"] * 4
        actions_a, actions_b = [], []
        for index, observation in enumerate(observations):
            reward = 1.0 if observation == "goal" else 0.0
            actions_a.append(a(observation, reward))
            actions_b.append(b(observation, reward))
        self.assertEqual(actions_a, actions_b)
        self.assertTrue(all(0 <= action < 3 for action in actions_a))
        self.assertTrue(a.transitions)
        self.assertTrue(a.rewards)
        a.reset()
        self.assertFalse(a.transitions)
        self.assertIsNone(a.last_state_action)

    def test_nav_validation(self):
        for kwargs in ({"actions": 0}, {"context_order": 0}, {"discount": 1.0}):
            with self.assertRaises(ValueError):
                Nav(**kwargs)
        agent = Nav()
        with self.assertRaises(TypeError):
            agent({"unhashable": "observation"})
        with self.assertRaises(ValueError):
            agent("state", float("nan"))

    def test_payload_corruption_is_detected(self):
        encoded = compress(b"integrity-check" * 20)
        detected = False
        for position in range(16, min(len(encoded), 20)):
            for mask in (1, 2, 4, 8, 16, 32, 64, 128):
                damaged = bytearray(encoded)
                damaged[position] ^= mask
                try:
                    decompress(damaged)
                except ValueError:
                    detected = True
                    break
            if detected:
                break
        self.assertTrue(detected)

    def test_checksum_field_corruption_is_rejected(self):
        encoded = bytearray(compress(b"checksum-field"))
        encoded[12] ^= 1
        with self.assertRaises(ValueError):
            decompress(encoded)

    def test_header_validation(self):
        for payload in (b"", b"BAD!" + bytes(8), b"HIC2" + bytes(12) + b"x"):
            with self.assertRaises(ValueError):
                decompress(payload)

    def test_validation(self):
        model = AdaptiveByteModel()
        for x in (-1, 256):
            with self.assertRaises(ValueError):
                model.observe(x)
        with self.assertRaises(TypeError):
            model.observe(1.5)
        for kwargs in ({"max_order": 0}, {"beta": 0}, {"share": 1.1}):
            with self.assertRaises(ValueError):
                AdaptiveByteModel(**kwargs)


if __name__ == "__main__":
    unittest.main()
