"""Teacher-Free Zero-Float Self-Improvement & Polyploid Compounding over Remote HTTP-206 GTN1 Models."""

from .q16_self_improve_core import (
    apply_low_rank_q16,
    compute_gate2a_orthogonality_ppm,
    cosine_ppm_q16,
    evaluate_embeddings_retrieval_q16,
    evaluate_gated_polyploid_q16,
    evaluate_patch_retrieval_q16,
    gram_schmidt_q16,
    l2_normalize_q16,
    project_out_mgs2_q16,
    synthesize_adversarial_degrading_skill_q16,
    synthesize_teacher_free_skill_q16,
    top_k_svd_q16,
    train_q16_margin_router,
    verify_and_admit_patch_gate,
)
from .remote_gtn_pipeline import (
    capability_polyploid_zero_forgetting_compose,
    capability_remote_teacher_free_self_improve,
    run_teacher_free_gtn_campaign,
)

__all__ = [
    "apply_low_rank_q16",
    "capability_polyploid_zero_forgetting_compose",
    "capability_remote_teacher_free_self_improve",
    "compute_gate2a_orthogonality_ppm",
    "cosine_ppm_q16",
    "evaluate_embeddings_retrieval_q16",
    "evaluate_gated_polyploid_q16",
    "evaluate_patch_retrieval_q16",
    "gram_schmidt_q16",
    "l2_normalize_q16",
    "project_out_mgs2_q16",
    "run_teacher_free_gtn_campaign",
    "synthesize_adversarial_degrading_skill_q16",
    "synthesize_teacher_free_skill_q16",
    "top_k_svd_q16",
    "train_q16_margin_router",
    "verify_and_admit_patch_gate",
]
