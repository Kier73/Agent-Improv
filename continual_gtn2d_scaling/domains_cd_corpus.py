"""Disjoint Domain C and Domain D hard-negative technical retrieval corpora.

Domain C (24 train + 24 held-out test pairs):
  - Contract & Regulatory Law (6 train, 6 test)
  - Macroeconomics & Monetary Policy (6 train, 6 test)
  - Aerospace & Control Systems (6 train, 6 test)
  - Compilers & Type Systems (6 train, 6 test)

Domain D (24 train + 24 held-out test pairs):
  - Immunology & Virology (6 train, 6 test)
  - Astrophysics & Cosmology (6 train, 6 test)
  - Applied Cryptography & Zero-Knowledge Proofs (6 train, 6 test)
  - Structural & Geotechnical Engineering (6 train, 6 test)
"""

from __future__ import annotations

from typing import List, Tuple

DOMAIN_C_TRAIN_PAIRS: List[Tuple[str, str]] = [
    # --- Law (6) ---
    (
        "Why does a liquidated damages clause become unenforceable if set far above anticipated actual loss?",
        "Courts reclassify disproportionate pre-agreed sums as punitive penalties rather than reasonable pre-estimates of difficult-to-quantify breach damages.",
    ),
    (
        "How does promissory estoppel bind a party despite the absence of bargained-for consideration?",
        "Reasonable, foreseeable, and detrimental reliance on a clear promise empowers a court to enforce the commitment to prevent injustice.",
    ),
    (
        "Why does an integration clause restrict parties from introducing prior oral negotiations at trial?",
        "The parol evidence rule bars extrinsic testimony that contradicts or supplements a writing explicitly adopted as the complete final expression of agreement.",
    ),
    (
        "What distinguishes strict product liability from an ordinary negligence claim against a manufacturer?",
        "Strict liability focuses on whether a manufacturing or design defect rendered the item unreasonably dangerous regardless of the producer's level of care.",
    ),
    (
        "Why must a party asserting force majeure prove more than mere financial hardship?",
        "Excusing contractual performance requires an unforeseeable supervening event beyond the obligor's control that renders execution objectively impossible or impracticable.",
    ),
    (
        "How does piercing the corporate veil expose shareholders to personal liability for enterprise debts?",
        "When owners commingle assets or undercapitalize a shell entity to perpetrate fraud, courts disregard limited liability and treat the corporation as an alter ego.",
    ),
    # --- Macroeconomics (6) ---
    (
        "Why does conventional interest-rate easing lose traction once nominal policy rates hit the zero lower bound?",
        "In a liquidity trap, households and banks hoard cash rather than lending or spending, forcing central banks toward quantitative easing and forward guidance.",
    ),
    (
        "How does the Impossible Trinity constrain a central bank maintaining a fixed exchange rate?",
        "With open capital mobility and a pegged currency, domestic interest rates must mirror the anchor country, forfeiting independent monetary policy.",
    ),
    (
        "Why can large fiscal deficits crowd out private capital investment in a full-employment economy?",
        "Heavy sovereign borrowing raises real interest rates, making private corporate debt issuance and equipment financing more expensive.",
    ),
    (
        "What drives stagflation when an economy suffers an adverse energy supply shock?",
        "Higher input costs shift aggregate supply inward, simultaneously raising the general price level while contracting real output and employment.",
    ),
    (
        "Why does Ricardian equivalence predict muted consumption gains from debt-financed tax cuts?",
        "Forward-looking households anticipate higher future tax liabilities to service the debt and save the windfall rather than increasing spending.",
    ),
    (
        "How does the Taylor rule guide systematic short-term policy rate adjustments?",
        "It sets the target nominal rate as a linear response to deviations of realized inflation from target and output from potential GDP.",
    ),
    # --- Control Systems (6) ---
    (
        "Why does excessive integral gain inside a PID controller trigger slow oscillations and overshoot?",
        "Integrator windup accumulates large historical error during actuator saturation, continuing to drive the plant past the setpoint long after error reverses.",
    ),
    (
        "How does the Nyquist stability criterion detect closed-loop instability from open-loop frequency response?",
        "Counting clockwise encirclements of the critical point minus one plus open-loop right-half-plane poles yields the exact count of unstable closed-loop poles.",
    ),
    (
        "Why does a Kalman filter outperform raw sensor differentiation for noisy state estimation?",
        "Recursive Bayesian prediction and covariance-weighted measurement updates minimize mean-squared estimation error under linear Gaussian dynamics.",
    ),
    (
        "What makes a non-minimum-phase aircraft pitch response initially dip in the opposite direction of a command?",
        "Right-half-plane transmission zeros introduce excess phase lag and initial undershoot, fundamentally capping achievable closed-loop bandwidth.",
    ),
    (
        "How does a linear quadratic regulator balance tracking speed against actuator energy consumption?",
        "Solving the algebraic Riccati equation yields state-feedback gains that minimize an infinite-horizon quadratic cost over state error and control effort.",
    ),
    (
        "Why does time delay inside a feedback loop narrow the allowable gain margin?",
        "Pure transport lag adds negative phase proportional to frequency without attenuating magnitude, pushing the phase crossover closer to instability.",
    ),
    # --- Compilers & Type Systems (6) ---
    (
        "Why does converting an intermediate representation into static single assignment form simplify optimization?",
        "Giving every variable exactly one lexical definition makes def-use chains explicit and turns sparse constant propagation into a linear-time pass.",
    ),
    (
        "How does Hindley-Milner type inference deduce principal types without explicit programmer annotations?",
        "Constraint generation followed by Robinson unification solves polymorphic type equations while generalizing free type variables at let-bindings.",
    ),
    (
        "Why can graph-coloring register allocation spill a live variable onto the stack?",
        "When the interference graph cannot be k-colored within the CPU's physical register count, the allocator evicts a low-cost node into memory slots.",
    ),
    (
        "What bug does strict aliasing analysis risk if C code casts pointers across incompatible types?",
        "Assuming pointers of distinct types never reference overlapping memory lets the optimizer reorder loads and stores across type-punned accesses.",
    ),
    (
        "How does escape analysis allow a JVM or Go compiler to allocate short-lived objects on the stack?",
        "Proving that a reference never outlives its creating stack frame eliminates heap allocation overhead and reduces garbage-collector pressure.",
    ),
    (
        "Why do affine and linear type systems prevent use-after-free bugs without runtime garbage collection?",
        "Enforcing that every owned resource handle is consumed at most once tracks deallocation statically at compile time.",
    ),
]

DOMAIN_C_TEST_PAIRS: List[Tuple[str, str]] = [
    # --- Law (6) ---
    (
        "Why does the duty to mitigate bar a non-breaching party from recovering avoidable post-breach losses?",
        "Contract damages exclude losses the injured promisee could have prevented through reasonable substitute transactions without undue risk or burden.",
    ),
    (
        "How does equitable estoppel differ from waiver in preventing a party from asserting a contractual right?",
        "Waiver requires an intentional relinquishment of a known right, whereas estoppel bars inconsistent conduct after another party detrimentally relies on it.",
    ),
    (
        "Why do courts apply the business judgment rule to shield corporate directors from hindsight lawsuits?",
        "Unless plaintiffs show self-dealing, bad faith, or gross negligence, courts presume board decisions were made on an informed basis in the firm's best interest.",
    ),
    (
        "What triggers federal preemption when state regulatory statutes conflict with congressional legislation?",
        "Under the Supremacy Clause, state rules are displaced whenever compliance with both schemes is impossible or the state law obstructs federal objectives.",
    ),
    (
        "Why does an indemnification clause require careful drafting to cover first-party legal fees?",
        "Courts default to interpreting indemnity provisions as covering third-party claims unless explicit language unmistakably shifts inter-party litigation costs.",
    ),
    (
        "How does collateral estoppel prevent relitigation of a factual issue resolved in a prior lawsuit?",
        "Issue preclusion binds parties to a necessary, actually litigated determination from a valid final judgment even when a later suit raises a different claim.",
    ),
    # --- Macroeconomics (6) ---
    (
        "Why does an unexpected inflation surge redistribute real wealth from fixed-rate lenders to borrowers?",
        "Eroding purchasing power lowers the real value of fixed nominal debt repayments below what creditors priced into the original coupon.",
    ),
    (
        "How does the Balassa-Samuelson effect explain higher nontradable service prices in richer countries?",
        "Faster productivity growth in tradable manufacturing lifts economy-wide wages, pushing up labor-intensive domestic service prices and real exchange rates.",
    ),
    (
        "Why can central bank credibility flatten the short-run inflation cost of disinflation?",
        "Well-anchored inflation expectations keep wage and price setters from building past price spikes into forward contracts, reducing required unemployment.",
    ),
    (
        "What causes a balance-of-payments crisis under a depleted foreign-exchange reserve peg?",
        "Speculative attacks accelerate once investors see that reserves cannot cover short-term external liabilities, forcing an abrupt currency devaluation.",
    ),
    (
        "Why does the Phillips curve steepen when labor markets operate far above estimated natural employment?",
        "Scarce idle workers intensify bidding for talent, causing small further drops in unemployment to generate disproportionately faster nominal wage growth.",
    ),
    (
        "How do automatic stabilizers cushion business-cycle downturns without new legislative votes?",
        "Progressive tax receipts fall while unemployment transfers rise automatically as incomes contract, moderating drops in aggregate demand.",
    ),
    # --- Control Systems (6) ---
    (
        "Why does adding derivative action to a feedback loop increase damping while amplifying sensor noise?",
        "Differentiation anticipates error trends by adding phase lead, yet its gain rises linearly with frequency and magnifies high-frequency measurement jitter.",
    ),
    (
        "How does model predictive control handle hard actuator saturation and safety constraints directly?",
        "At each sampling step it solves a finite-horizon constrained optimization over predicted trajectories and applies only the first control move.",
    ),
    (
        "Why can an unobservable internal mode destabilize a plant even when measured outputs stay bounded?",
        "Hidden poles decoupled from the sensor output matrix grow unchecked without appearing in the feedback error signal.",
    ),
    (
        "What makes sliding-mode control robust to bounded matched parameter uncertainties?",
        "Discontinuous high-frequency switching drives the state onto a designed invariant manifold where dynamics depend solely on the surface geometry.",
    ),
    (
        "How does a Luenberger observer reconstruct unmeasured internal states of a deterministic linear plant?",
        "It simulates the plant model in parallel and corrects its state estimate with an output-injection gain proportional to measurement prediction error.",
    ),
    (
        "Why does Bode's sensitivity integral impose a waterbed trade-off on disturbance rejection?",
        "Reducing sensitivity magnitude over one frequency band necessarily forces amplification above unity elsewhere in the spectrum for proper plants.",
    ),
    # --- Compilers & Type Systems (6) ---
    (
        "Why does loop-invariant code motion hoist computations outside inner loops only when proven side-effect free?",
        "Moving an expression that might trap or write memory alters observable program semantics if the loop executes zero times.",
    ),
    (
        "How does defunctionalization eliminate higher-order closures when targeting low-level hardware?",
        "It replaces first-class function values with tagged algebraic data records and dispatches calls through a global apply switch.",
    ),
    (
        "Why does bidirectional type checking reduce annotation burden in languages with higher-rank polymorphism?",
        "Propagating known expected types downward into lambda bodies complements bottom-up synthesis where unannotated terms cannot be inferred.",
    ),
    (
        "What makes tail-call optimization turn unbounded recursion into constant stack space?",
        "When a function returns the direct result of a callee with no pending work, the compiler reuses the caller's stack frame via an unconditional jump.",
    ),
    (
        "How does dominance-frontier computation determine minimal placement of phi nodes during SSA construction?",
        "Phi instructions are inserted strictly at join blocks where distinct reaching definitions from non-dominating predecessors first converge.",
    ),
    (
        "Why can speculative devirtualization speed up polymorphic object-oriented hot loops?",
        "Guarding an inlined monomorphic fast path with a cheap class-tag check unlocks cross-method optimization while falling back safely on rare subclasses.",
    ),
]

DOMAIN_D_TRAIN_PAIRS: List[Tuple[str, str]] = [
    # --- Immunology & Virology (6) ---
    (
        "Why does antigenic drift force seasonal influenza vaccines to be reformulated almost every year?",
        "Error-prone viral RNA polymerase accumulates point mutations in hemagglutinin epitopes that gradually evade preexisting neutralizing antibodies.",
    ),
    (
        "How does somatic hypermutation inside germinal centers raise antibody binding affinity over time?",
        "Activation-induced cytidine deaminase introduces random variable-region mutations in proliferating B cells, followed by competitive antigen selection.",
    ),
    (
        "Why do MHC class I molecules present intracellular viral peptides rather than extracellular bacteria?",
        "Cytosolic proteasome cleavage and TAP transport load endogenous peptides onto class I complexes to alert cytotoxic CD8 T cells.",
    ),
    (
        "What triggers a cytokine storm during severe systemic viral or bacterial infection?",
        "Unchecked positive feedback between innate pattern-recognition signaling and inflammatory macrophages floods tissues with IL-6 and TNF-alpha.",
    ),
    (
        "How do live-attenuated vaccines often induce longer-lasting cellular immunity than inactivated preparations?",
        "Limited intracellular replication engages both MHC class I and II presentation alongside native innate danger signals.",
    ),
    (
        "Why does original antigenic sin bias secondary antibody responses toward the first encountered strain?",
        "Memory B cells reactivate faster than naive clones, skewing recall titers toward conserved epitopes from the initial childhood exposure.",
    ),
    # --- Astrophysics & Cosmology (6) ---
    (
        "Why does a white dwarf collapse into a supernova or neutron star once its mass exceeds the Chandrasekhar limit?",
        "Relativistic electron degeneracy pressure can no longer balance inward gravitational compression above roughly 1.4 solar masses.",
    ),
    (
        "How do Type Ia supernovae serve as standardizable candles for measuring cosmic acceleration?",
        "A tight empirical relation between peak luminosity and light-curve decline rate lets astronomers infer luminosity distances across gigaparsecs.",
    ),
    (
        "Why do flat galactic rotation curves at large radii point toward unseen dark matter halos?",
        "Keplerian orbits around visible baryonic mass alone would decline with radius, requiring an extended non-luminous gravitational potential.",
    ),
    (
        "What produces the acoustic peaks observed in the cosmic microwave background angular power spectrum?",
        "Sound waves oscillating in the coupled photon-baryon plasma froze at recombination, imprinting characteristic harmonic angular scales.",
    ),
    (
        "How does gravitational lensing reveal mass distributions independently of whether matter emits light?",
        "Spacetime curvature deflects background galaxy photons in proportion to total projected gravitational potential along the line of sight.",
    ),
    (
        "Why does Hawking radiation cause smaller black holes to evaporate exponentially faster than massive ones?",
        "Event-horizon temperature scales inversely with mass, so thermal emission power grows sharply as the black hole shrinks.",
    ),
    # --- Cryptography & Zero-Knowledge (6) ---
    (
        "Why must an ECDSA signing nonce never be reused across two different messages under the same private key?",
        "Two signatures sharing an identical ephemeral scalar yield linear equations that directly recover the signer's secret key.",
    ),
    (
        "How does the Fiat-Shamir heuristic turn an interactive public-coin proof into a non-interactive argument?",
        "Replacing the verifier's random challenges with cryptographic hash digests of the transcript prevents a prover from rewinding commitments.",
    ),
    (
        "Why do polynomial commitment schemes like KZG enable constant-size zero-knowledge proofs?",
        "Bilinear pairings verify polynomial evaluations at a challenge point using a single elliptic-curve group element regardless of circuit degree.",
    ),
    (
        "What security property does authenticated encryption with associated data guarantee beyond raw CTR mode?",
        "An integrated message authentication tag detects ciphertext malleability and chosen-ciphertext tampering before any plaintext is released.",
    ),
    (
        "How does lattice-based Learning With Errors resist quantum Shor-algorithm attacks?",
        "Recovering a secret vector from noisy inner products reduces to worst-case shortest-vector problems that lack hidden periodic subgroup structure.",
    ),
    (
        "Why does constant-time modular exponentiation defend cryptographic libraries against cache-timing leaks?",
        "Executing identical instruction sequences and memory access patterns regardless of secret key bits removes branch and cache-line side channels.",
    ),
    # --- Structural & Geotechnical Engineering (6) ---
    (
        "Why does a slender steel column fail by elastic buckling well below its material yield stress?",
        "Lateral geometric instability governs critical axial load inversely with the square of effective slenderness ratio according to Euler's formula.",
    ),
    (
        "How does seismic liquefaction cause saturated loose sandy soils to lose bearing capacity during an earthquake?",
        "Cyclic shear loading builds excess pore-water pressure until effective intergranular stress drops to zero and the deposit behaves like a heavy fluid.",
    ),
    (
        "Why are reinforced concrete beams deliberately under-reinforced rather than over-reinforced?",
        "Ensuring tensile steel yields before concrete crushes provides visible ductile deflection warning instead of sudden brittle compression failure.",
    ),
    (
        "What causes fatigue cracks in welded bridge girders to propagate under stresses far below static strength?",
        "Repeated cyclic tension concentrates stress at microscopic weld-toe flaws, advancing fracture incrementally with every load cycle.",
    ),
    (
        "How does pre-tensioning high-strength tendons extend the crack-free span of concrete deck girders?",
        "Eccentric axial compression counteracts service-load bending tension so the bottom fiber remains compressed under normal traffic.",
    ),
    (
        "Why do tuned mass dampers reduce wind-induced sway in supertall skyscrapers?",
        "A heavy auxiliary pendulum tuned near the building's fundamental modal frequency oscillates out of phase to dissipate resonant kinetic energy.",
    ),
]

DOMAIN_D_TEST_PAIRS: List[Tuple[str, str]] = [
    # --- Immunology & Virology (6) ---
    (
        "Why does antigenic shift create pandemic potential much more abruptly than gradual point mutations?",
        "Segmented viral genomes reassort inside co-infected hosts, swapping entire surface glycoproteins to which human populations lack immunity.",
    ),
    (
        "How do regulatory T cells prevent autoimmune tissue destruction after an infection clears?",
        "FOXP3-positive suppressors secrete inhibitory cytokines and sequester IL-2 to dampen self-reactive effector lymphocyte expansion.",
    ),
    (
        "Why can antibody-dependent enhancement worsen secondary dengue infection with a different serotype?",
        "Sub-neutralizing cross-reactive antibodies opsonize virions and promote Fc-receptor-mediated entry into myeloid target cells.",
    ),
    (
        "What allows retroviruses like HIV to persist indefinitely inside resting memory CD4 T cells?",
        "Reverse-transcribed proviral DNA integrates permanently into host chromosomes and remains transcriptionally silent during latency.",
    ),
    (
        "How does the complement membrane attack complex directly lyse susceptible bacterial pathogens?",
        "Sequential cleavage cascades assemble a transmembrane pore that disrupts osmotic balance and ruptures the target lipid bilayer.",
    ),
    (
        "Why do mucosal IgA dimers protect respiratory surfaces better than circulating monomeric IgG?",
        "Secretory component transport delivers protease-resistant dimers across epithelial barriers to block pathogen adhesion before tissue invasion.",
    ),
    # --- Astrophysics & Cosmology (6) ---
    (
        "Why does the Eddington luminosity set an upper limit on steady spherical accretion onto a black hole?",
        "Outward radiation pressure from Thomson scattering off infalling electrons balances inward gravitational pull at high accretion rates.",
    ),
    (
        "How do pulsar timing arrays search for nanohertz stochastic gravitational wave backgrounds?",
        "Correlated Hellings-Downs arrival-time residuals across widely separated millisecond pulsars reveal spacetime ripples from supermassive binaries.",
    ),
    (
        "Why do red giant stars expand dramatically in radius while their surface temperatures cool?",
        "Core helium contraction accelerates hydrogen-shell fusion, inflating the convective envelope so luminosity radiates over a vastly larger area.",
    ),
    (
        "What causes the Lyman-alpha forest observed in spectra of distant high-redshift quasars?",
        "Neutral hydrogen clouds at intervening redshifts absorb ultraviolet photons along the sightline, imprinting dense narrow absorption troughs.",
    ),
    (
        "How does the Sunyaev-Zel'dovich effect detect distant galaxy clusters independently of redshift dimming?",
        "Hot intracluster electrons inverse-Compton scatter passing CMB photons to higher energies, producing a redshift-independent spectral distortion.",
    ),
    (
        "Why does baryon acoustic oscillation scale act as a standard ruler for cosmic expansion history?",
        "The sound horizon frozen at drag epoch sets a known comoving separation peak in two-point galaxy clustering across cosmic epochs.",
    ),
    # --- Cryptography & Zero-Knowledge (6) ---
    (
        "Why do Merkle inclusion proofs scale logarithmically with the total number of committed leaves?",
        "Verifying membership requires only the sibling hash values along the single root-to-leaf path rather than reading the entire dataset.",
    ),
    (
        "How does a commit-and-prove SNARK verify a statement without revealing the underlying witness?",
        "Hiding commitments bind the prover to witness values while random blinding factors make the proof distribution indistinguishable from a simulator.",
    ),
    (
        "Why does Bleichenbacher's padding oracle attack break legacy PKCS#1 v1.5 RSA decryption endpoints?",
        "Observable error differences revealing valid padding let an adaptive attacker narrow the plaintext interval until full message recovery.",
    ),
    (
        "What advantage do Verifiable Random Functions offer over plain digital signatures in proof-of-stake lotteries?",
        "They produce a unique, publicly verifiable pseudorandom output per seed so validators can prove private election eligibility without grinding.",
    ),
    (
        "How does Shamir secret sharing split a master key so any k-of-n shares reconstruct it cleanly?",
        "Encoding the secret as the constant term of a degree-(k-1) polynomial over a finite field lets Lagrange interpolation recover it from k points.",
    ),
    (
        "Why does forward secrecy protect past recorded TLS traffic if a server's long-term identity key is later stolen?",
        "Ephemeral Diffie-Hellman session keys are discarded immediately after each handshake so compromising static signing keys cannot decrypt old transcripts.",
    ),
    # --- Structural & Geotechnical Engineering (6) ---
    (
        "Why does differential foundation settlement crack masonry walls far more severely than uniform sinking?",
        "Uneven vertical displacement across supports induces angular distortion and diagonal shear stresses that brittle unreinforced panels cannot accommodate.",
    ),
    (
        "How do base-isolation bearings protect hospital structures during strong near-fault ground shaking?",
        "Flexible elastomeric layers lengthen the building's fundamental period and decouple superstructure inertia from high-frequency horizontal accelerations.",
    ),
    (
        "Why do deep clay deposits continue settling for decades after construction finishes?",
        "Low hydraulic permeability slows dissipation of excess pore-water pressure during primary consolidation as voids gradually compress.",
    ),
    (
        "What causes vortex-induced resonance to threaten long suspension bridge decks in steady moderate wind?",
        "Alternating Karman vortex shedding locks onto a structural torsional mode when shedding frequency approaches a natural oscillation frequency.",
    ),
    (
        "How do tieback ground anchors stabilize tall urban excavation walls without interior cross-lot struts?",
        "Post-tensioned steel tendons grouted behind the active soil failure wedge transfer lateral earth pressures into competent deep strata.",
    ),
    (
        "Why does shear-lag reduce the effective flange width of wide box-girder bridges under concentrated loads?",
        "In-plane shear deformation prevents longitudinal normal stresses from distributing uniformly across wide flanges far from the supporting webs.",
    ),
]
