import pytest

from frontier_benchmarks.genomic_tensor100 import (
    GenomeTensor, MODEL_BYTES, decode_bases, encode_bases, execute,
)


def sample_genome():
    # Repeated DOT opcodes followed by deterministic no-ops.
    strand = bytes([1, 1, 1, 1] + [0] * 28)
    tensor = bytes([1] * 64)
    return GenomeTensor(strand, tensor)


def test_quad_codon_round_trip_and_order():
    bases = tuple(range(4)) * 8
    packed = encode_bases(bases)
    assert len(packed) == 8
    assert decode_bases(packed) == bases
    assert packed[0] == 0x1B


def test_exact_100_byte_round_trip():
    genome = sample_genome()
    blob = genome.to_bytes()
    assert len(blob) == MODEL_BYTES == 100
    assert GenomeTensor.from_bytes(blob) == genome


def test_profiles_are_distinct_interpretations_of_same_artifact():
    genome = sample_genome()
    x = (1, 2, 3, 4, 5, 6, 7, 8)
    assert execute(genome, x, "classifier") == 0
    assert execute(genome, x, "sequence_transducer") == (4, 4, 4, 4)
    assert execute(genome, x, "retrieval_policy") == (0, 1, 2, 3)
    assert execute(genome, x, "controller") == (0, 0, 0, 0)


def test_rejects_bad_framing_and_unknown_opcodes():
    with pytest.raises(ValueError):
        GenomeTensor.from_bytes(b"bad")
    with pytest.raises(ValueError):
        GenomeTensor(bytes([255]) * 32, bytes(64)).to_bytes() and execute(
            GenomeTensor(bytes([255]) * 32, bytes(64)), [0] * 8
        )


def test_input_contract_is_bounded():
    genome = sample_genome()
    with pytest.raises(ValueError):
        execute(genome, [0] * 7)
    with pytest.raises(ValueError):
        execute(genome, [128] + [0] * 7)
    with pytest.raises(ValueError):
        execute(genome, [0] * 8, "unregistered")
