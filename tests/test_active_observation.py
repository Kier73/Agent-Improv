import unittest

from frontier_benchmarks.active_observation import evaluate, make_episode, observe, train_policy
from frontier_benchmarks.genomic_tensor100 import MODEL_BYTES, rank_candidates


class ActiveObservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.genome = train_policy(count=768, epochs=8)

    def test_learned_policy_artifact_and_ranking(self):
        self.assertEqual(len(self.genome.to_bytes()), MODEL_BYTES)
        self.assertEqual(len(self.genome.to_bytes()), 100)
        episode = make_episode(12345)
        order = rank_candidates(self.genome, episode.candidates)
        self.assertEqual(sorted(order), [0, 1, 2, 3])
        self.assertEqual(order[0], episode.target_index)

    def test_budgeted_reads_stop_on_target_and_receipt_replays(self):
        episode = make_episode(54321)
        result = observe(episode, self.genome, budget=2, episode_id=7)
        replay = observe(episode, self.genome, budget=2, episode_id=7)
        self.assertTrue(result.found)
        self.assertLessEqual(result.reads, 2)
        self.assertEqual(result.receipt_root, replay.receipt_root)
        self.assertEqual(result.bytes_read, 32 + 64 * result.reads)
        self.assertGreater(result.checkpoint_bytes, 0)


    def test_one_genome_composes_two_task_specific_policy_slots(self):
        from frontier_benchmarks.active_observation import make_episode
        from frontier_benchmarks.genomic_tensor100 import GenomeTensor

        first = train_policy(count=768, epochs=8, task=0, slot=0)
        composed = train_policy(
            count=768, epochs=8, task=1, slot=1, base_genome=first,
        )
        self.assertEqual(len(composed.to_bytes()), 100)
        self.assertNotEqual(composed.tensor[:8], composed.tensor[8:16])
        self.assertEqual(composed.tensor[16:], bytes(48))
        for task, seed in ((0, 12345), (1, 12345)):
            episode = make_episode(seed, task=task)
            order = rank_candidates(composed, episode.candidates, slot=task)
            self.assertEqual(order[0], episode.target_index)
        self.assertEqual(GenomeTensor.from_bytes(composed.to_bytes()), composed)

    def test_learned_policy_beats_random_on_base_and_shifted_holdouts(self):
        base = evaluate(self.genome, episodes=128, budget=2)
        shifted = evaluate(self.genome, episodes=128, budget=2, shifted=True)
        for report in (base, shifted):
            policies = report["policies"]
            self.assertGreater(policies["genome"]["success_rate"], 0.95)
            self.assertGreater(
                policies["genome"]["success_rate"],
                policies["random"]["success_rate"],
            )
            self.assertTrue(policies["genome"]["receipt_roots_reproducible"])
        self.assertEqual(base["learned_artifact_bytes"], 100)
        self.assertEqual(shifted["learned_artifact_bytes"], 100)


if __name__ == "__main__":
    unittest.main()
