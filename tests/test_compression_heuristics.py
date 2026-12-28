import math
import unittest

from compression_heuristics import AdaptiveByteModel


class AdaptiveByteModelTests(unittest.TestCase):
    def test_uniform_prior(self):
        model = AdaptiveByteModel(max_order=4)
        self.assertAlmostEqual(sum(model.predict_proba(i) for i in range(256)), 1.0)
        self.assertAlmostEqual(model.predict_proba(65), 1 / 256)

    def test_component_distributions_normalize(self):
        model = AdaptiveByteModel(max_order=5)
        model.score(b"abracadabra" * 4)
        for depth in range(model.max_order):
            probs = [model.component_probabilities(i)[depth] for i in range(256)]
            self.assertAlmostEqual(math.fsum(probs), 1.0, places=11)

    def test_prediction_is_read_only(self):
        model = AdaptiveByteModel()
        before = (bytes(model.history), list(model.weights))
        self.assertGreater(model.predict_proba(65), 0)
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
