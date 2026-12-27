import unittest

from frontier_benchmarks.genomic_tensor100 import (
    GenomeTensor, MODEL_BYTES, decode_bases, encode_bases, execute,
)


def sample_genome():
    strand = bytes([1, 1, 1, 1] + [0] * 28)
    tensor = bytes([1] * 64)
    return GenomeTensor(strand, tensor)


class GenomicTensorTests(unittest.TestCase):
    def test_quad_codon_round_trip_and_order(self):
        bases = tuple(range(4)) * 8
        packed = encode_bases(bases)
        self.assertEqual(len(packed), 8)
        self.assertEqual(decode_bases(packed), bases)
        self.assertEqual(packed[0], 0x1B)

    def test_exact_100_byte_round_trip(self):
        genome = sample_genome()
        blob = genome.to_bytes()
        self.assertEqual(len(blob), MODEL_BYTES)
        self.assertEqual(MODEL_BYTES, 100)
        self.assertEqual(GenomeTensor.from_bytes(blob), genome)

    def test_profiles_are_distinct_interpretations_of_same_artifact(self):
        genome = sample_genome()
        x = (1, 2, 3, 4, 5, 6, 7, 8)
        self.assertEqual(execute(genome, x, "classifier"), 0)
        self.assertEqual(execute(genome, x, "sequence_transducer"), (4, 4, 4, 4))
        self.assertEqual(execute(genome, x, "retrieval_policy"), (0, 1, 2, 3))
        self.assertEqual(execute(genome, x, "controller"), (0, 0, 0, 0))

    def test_rejects_bad_framing_and_unknown_opcodes(self):
        with self.assertRaises(ValueError):
            GenomeTensor.from_bytes(b"bad")
        with self.assertRaises(ValueError):
            execute(GenomeTensor(bytes([255]) * 32, bytes(64)), [0] * 8)

    def test_input_contract_is_bounded(self):
        genome = sample_genome()
        with self.assertRaises(ValueError):
            execute(genome, [0] * 7)
        with self.assertRaises(ValueError):
            execute(genome, [128] + [0] * 7)
        with self.assertRaises(ValueError):
            execute(genome, [0] * 8, "unregistered")


if __name__ == "__main__":
    unittest.main()
