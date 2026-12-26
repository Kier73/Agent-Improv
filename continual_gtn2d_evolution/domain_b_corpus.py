"""Disjoint Domain B hard-negative technical retrieval corpus (Biology, Physics, Finance, Distributed DBs).

24 training pairs (48 texts) and 24 strictly held-out test pairs (48 texts) across 4 domains
completely disjoint from Domain A (SAT/tensor/quantization/systems) and General HELD_OUT_PAIRS.
"""

from __future__ import annotations

from typing import List, Tuple

DOMAIN_B_TRAIN_PAIRS: List[Tuple[str, str]] = [
    # --- Cluster 1: Molecular Biology & Pharmacology (6 train pairs) ---
    (
        "Why does an allosteric inhibitor still reduce enzyme velocity even at saturating substrate concentration?",
        "Non-competitive binding at a distal regulatory pocket lowers catalytic turnover Vmax without altering the apparent substrate affinity Km.",
    ),
    (
        "How do cells prevent misfolded secretory proteins from exiting the endoplasmic reticulum?",
        "Chaperone quality-control cycles retain exposed hydrophobic patches and route persistently aberrant polypeptides to ubiquitin-proteasome degradation.",
    ),
    (
        "Why does a prodrug require hepatic first-pass metabolism before producing therapeutic activity?",
        "Cytochrome P450 monooxygenases cleave or oxidize the inactive carrier moiety to release the pharmacologically active metabolite into systemic circulation.",
    ),
    (
        "What stops eukaryotic DNA polymerases from losing terminal coding sequence at every division?",
        "Telomerase uses an internal RNA template to append repetitive hexanucleotide overhangs onto linear chromosome ends.",
    ),
    (
        "Why can a single point mutation in a splice donor site truncate an entire protein product?",
        "Disrupting the conserved GU dinucleotide causes intron retention or exon skipping, introducing a premature stop codon that triggers nonsense-mediated decay.",
    ),
    (
        "How do lipid nanoparticles release encapsulated mRNA into the cytosol after cellular uptake?",
        "Ionizable cationic lipids become protonated as endosomes acidify, disrupting the endosomal membrane through non-bilayer hexagonal phase transitions.",
    ),
    # --- Cluster 2: Condensed Matter & Thermodynamics (6 train pairs) ---
    (
        "Why does electrical resistance drop abruptly to zero below a superconductor's critical temperature?",
        "Phonon-mediated attraction binds electrons near the Fermi surface into bosonic Cooper pairs that condense into a phase-coherent macroscopic state with an energy gap.",
    ),
    (
        "What prevents an ideal Carnot heat engine from achieving unity thermal efficiency?",
        "Entropy conservation requires rejecting waste heat to a cold reservoir at nonzero absolute temperature, bounding efficiency by one minus the reservoir temperature ratio.",
    ),
    (
        "Why do ferromagnetic domains lose spontaneous magnetization above the Curie point?",
        "Thermal agitation overcomes short-range Heisenberg exchange coupling, restoring isotropic spin disorder through a continuous second-order phase transition.",
    ),
    (
        "How does doping silicon with pentavalent phosphorus increase room-temperature conductivity?",
        "Each donor atom introduces a loosely bound fifth valence electron just below the conduction band edge, raising free carrier density without creating holes.",
    ),
    (
        "Why does a crystal lattice exhibit lower thermal conductivity at high temperature despite more phonons?",
        "Umklapp scattering transfers crystal momentum to the reciprocal lattice, shortening phonon mean free paths as population density rises.",
    ),
    (
        "What causes quantized Hall plateaus to remain insensitive to moderate sample disorder?",
        "Topological edge states carry chiral current without backscattering, locking transverse conductance to integer multiples of e squared over h.",
    ),
    # --- Cluster 3: Quantitative Finance & Risk Modeling (6 train pairs) ---
    (
        "Why does a delta-hedged short option position still lose money during a sudden price gap?",
        "Negative gamma makes portfolio sensitivity shift unfavorably across large discrete moves, causing realized convexity losses to exceed collected time decay.",
    ),
    (
        "How does expected shortfall fix the tail-blindness of standard Value-at-Risk thresholds?",
        "Conditional tail expectation averages all losses beyond the quantile cutoff, preserving subadditivity so diversification cannot increase measured portfolio risk.",
    ),
    (
        "Why do implied volatilities across strike prices form a pronounced skew in equity index options?",
        "Crash-risk aversion and leverage effects make left-tail return distributions heavier than lognormal assumptions, bidding up out-of-the-money put prices.",
    ),
    (
        "What creates duration mismatch risk for a bank funding long-term fixed mortgages with demand deposits?",
        "Parallel upward shifts in the yield curve depress long-duration asset present values faster than short-maturity liabilities reprice.",
    ),
    (
        "Why can sample covariance matrices produce unstable extreme weights in Markowitz portfolio optimization?",
        "Estimation noise in small return histories inflates small eigenvalues whose inversion concentrates leverage onto spurious low-variance asset combinations.",
    ),
    (
        "How does a credit default swap isolate issuer solvency risk from benchmark interest-rate moves?",
        "The protection buyer pays a periodic spread in exchange for par-minus-recovery settlement strictly contingent on a defined default credit event.",
    ),
    # --- Cluster 4: Distributed Databases & Consensus (6 train pairs) ---
    (
        "Why does Raft require a candidate's log to be at least as up-to-date as a quorum before winning election?",
        "Log completeness guarantees that every previously committed entry is already present on any newly elected leader without needing reverse log transfer.",
    ),
    (
        "How does write-ahead logging preserve transaction durability across an unexpected power loss?",
        "Appending redo records to sequential nonvolatile storage before modifying in-memory buffer pages lets crash recovery replay committed updates.",
    ),
    (
        "Why can snapshot isolation still admit write-skew anomalies between two concurrent transactions?",
        "Each transaction reads a consistent point-in-time version and updates disjoint keys, bypassing row-level write-write conflict detection.",
    ),
    (
        "What limits throughput in two-phase commit when a coordinator crashes after participants vote yes?",
        "Uncertain cohorts must hold exclusive locks on prepared records until the coordinator recovers or a consensus-backed log resolves the outcome.",
    ),
    (
        "How do log-structured merge trees convert random key-value inserts into fast sequential disk writes?",
        "Incoming mutations buffer in a sorted memtable and flush into immutable SSTables that background compaction merges in sorted runs.",
    ),
    (
        "Why do quorum-replicated stores still need anti-entropy repair even when read and write quorums overlap?",
        "Sloppy quorums or transient node failures can leave stale replicas diverging until Merkle-tree synchronization reconciles missing key ranges.",
    ),
]

DOMAIN_B_TEST_PAIRS: List[Tuple[str, str]] = [
    # --- Cluster 1: Molecular Biology & Pharmacology (6 held-out test pairs) ---
    (
        "Why does a competitive antagonist shift a dose-response curve rightward without lowering maximal efficacy?",
        "Reversible occupancy of the orthosteric binding site can be overcome by higher agonist concentrations, increasing apparent EC50 while preserving full Emax.",
    ),
    (
        "How does the mitochondrial inner membrane drive ATP synthesis from electron transport?",
        "Proton pumping establishes an electrochemical chemiosmotic gradient whose downhill return through the F0F1 rotor mechanically phosphorylates ADP.",
    ),
    (
        "Why do monoclonal antibodies exhibit week-long plasma half-lives compared to small-molecule drugs?",
        "Neonatal Fc receptor recycling rescues internalized IgG from lysosomal degradation and returns intact antibodies back to the bloodstream.",
    ),
    (
        "What allows CRISPR-Cas9 ribonucleoproteins to distinguish target DNA from identical spacer sequences in the host?",
        "Target cleavage requires an adjacent protospacer motif immediately downstream of the complementary DNA strand before R-loop unwinding proceeds.",
    ),
    (
        "Why does feedback inhibition typically target the first committed step of a metabolic pathway?",
        "Binding of the final end product to the initial irreversible enzyme halts unnecessary intermediate accumulation and conserves cellular energy.",
    ),
    (
        "How do histone acetyltransferases make tightly packed chromatin accessible to transcription machinery?",
        "Neutralizing positive lysine charges on histone tails weakens electrostatic attraction to DNA, loosening nucleosome spacing for polymerase recruitment.",
    ),
    # --- Cluster 2: Condensed Matter & Thermodynamics (6 held-out test pairs) ---
    (
        "Why does a magnetic field get expelled from the interior of a Type-I superconductor?",
        "Surface screening currents generate an opposing magnetization that cancels internal flux, realizing the Meissner effect as a thermodynamic equilibrium state.",
    ),
    (
        "How does band-gap width separate electrical insulators from intrinsic semiconductors?",
        "Insulators have wide forbidden energy gaps that prevent thermal excitation of valence electrons, whereas narrower gaps allow exponential carrier promotion.",
    ),
    (
        "Why does the heat capacity of a crystalline solid vanish as temperature approaches absolute zero?",
        "Quantized vibrational modes freeze out when thermal energy falls below the lowest acoustic phonon excitation energies, following the Debye T-cubed law.",
    ),
    (
        "What causes an adiabatic free expansion of an ideal gas to produce zero temperature change?",
        "With no heat exchange and zero external mechanical work against vacuum, internal energy remains constant and ideal-gas temperature depends solely on internal energy.",
    ),
    (
        "Why do Josephson junctions sustain a steady supercurrent across an insulating barrier with zero applied voltage?",
        "Quantum tunneling couples the macroscopic wavefunctions of both superconductors so current scales with the sine of their phase difference.",
    ),
    (
        "How does Bragg diffraction determine interplanar spacing inside a crystalline sample?",
        "Constructive X-ray interference occurs only when path-length differences between parallel atomic planes equal an integer multiple of the incident wavelength.",
    ),
    # --- Cluster 3: Quantitative Finance & Risk Modeling (6 held-out test pairs) ---
    (
        "Why does dynamic hedging cost rise sharply when realized volatility exceeds implied volatility?",
        "Frequent re-hedging across wider price swings locks in buy-high sell-low slippage that outstrips the option premium priced at the lower implied variance.",
    ),
    (
        "How does a variance swap provide pure volatility exposure without directional equity sensitivity?",
        "Replicating a log-contract payoff via a continuum of inverse-strike-squared options neutralizes spot delta so settlement tracks realized squared returns.",
    ),
    (
        "Why can an inverted yield curve compress net interest margins for traditional commercial lenders?",
        "Short-term wholesale funding costs climb above yields earned on newly originated long-term fixed-rate loans, squeezing intermediation spreads.",
    ),
    (
        "What distinguishes liquidity risk from insolvency risk during a sudden market fire sale?",
        "A solvent institution holds positive net equity at fundamental value yet cannot convert illiquid assets into immediate cash to meet margin calls.",
    ),
    (
        "How does convexity benefit a bondholder when interest rates move sharply in either direction?",
        "Positive second-order price curvature makes bond prices rise more when yields fall than they drop when yields increase by the same basis points.",
    ),
    (
        "Why do factor models shrink cross-asset correlation noise compared to unconstrained covariance matrices?",
        "Decomposing asset returns into a small set of systematic macro factors plus idiosyncratic residuals dramatically cuts the number of free parameters estimated.",
    ),
    # --- Cluster 4: Distributed Databases & Consensus (6 held-out test pairs) ---
    (
        "Why does Paxos require proposers to adopt the highest-numbered accepted value returned by a prepare quorum?",
        "Carrying forward the latest previously accepted value ensures that once a value achieves majority consensus, no subsequent ballot can overwrite it.",
    ),
    (
        "How does multi-version concurrency control let long analytical queries run without blocking writers?",
        "Retaining timestamped tuple versions lets readers observe a consistent historical snapshot while concurrent updates append fresh row versions.",
    ),
    (
        "Why do Bloom filters accelerate point lookups inside LSM-tree storage engines?",
        "Compact probabilistic bit arrays immediately rule out SSTable files that do not contain a requested key, avoiding unnecessary disk seeks.",
    ),
    (
        "What problem do vector clocks solve that scalar Lamport timestamps cannot distinguish?",
        "Tracking per-replica logical counters identifies causally concurrent conflicting writes rather than imposing an arbitrary total order.",
    ),
    (
        "Why does consistent hashing minimize key movement when a cluster adds or removes a storage shard?",
        "Mapping nodes and keys onto a shared ring confines rebalancing strictly to keys adjacent to the departing or joining virtual node tokens.",
    ),
    (
        "How does linearizability differ from sequential consistency in a replicated key-value store?",
        "Linearizability enforces real-time recency so every read reflects the latest globally completed write, whereas sequential consistency only requires a single logical order.",
    ),
]
