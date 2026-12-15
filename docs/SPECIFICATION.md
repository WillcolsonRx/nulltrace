# NullTrace Formal Specification (v0.1)

## 1. Epistemic Value Space

For a base domain $D$, NullTrace evaluates values in:

$$\mathcal{E}(D) = \text{Known}(D) \;\sqcup\; \text{Neg}(\mathcal{M}, \Sigma, \Gamma)$$

- $\text{Known}(v)$ holds a concrete, non-`None`, non-`NaN` value $v \in D$.
- $\text{Neg}(\mu, \sigma, \gamma)$ represents structured absence with modality $\mu \in \mathcal{M}$, constraint domain $\sigma \in \Sigma$, and causal provenance DAG $\gamma \in \Gamma$.

## 2. Six-Bit Modality Join-Semilattice

Atomic modalities are represented as bitflags $\mathcal{M}_0$:

| Bit | Name | Class | Semantics |
| :--- | :--- | :--- | :--- |
| `0x01` | `INAPPLICABLE` | Non-existent | Structurally undefined in this entity/context. |
| `0x02` | `CONFIRMED_ABSENT` | Non-existent | Checked within valid scope and verified absent. |
| `0x04` | `UNOBSERVED` | Existent-opaque | Never observed / outside horizon / blind spot. |
| `0x08` | `WITHHELD` | Existent-opaque | Exists upstream, suppressed by policy/redaction/ACL. |
| `0x10` | `LOST` | Existent-opaque | Emitted or expected, dropped/corrupted/expired. |
| `0x20` | `CONFLICTED` | Existent-opaque | Contradictory observations or disjoint constraints. |

Compound modalities combine via bitwise OR ($\mu_1 \sqcup \mu_2 = \mu_1 \mid \mu_2$), forming a commutative, associative, idempotent join-semilattice.

- **Existent-Opaque Predicate:** $\text{opaque}(\mu) \iff \mu \neq 0 \land (\mu \subseteq \{\text{UNOBSERVED}, \text{WITHHELD}, \text{LOST}, \text{CONFLICTED}\})$.

## 3. Sound Supervaluation & Interval Collapse

Let $\llbracket e \rrbracket \subseteq D$ denote the set of possible-world values admitted by an operand's domain (`Interval`, `BoolDomain`, `ChoiceSet`, or `UNCONSTRAINED`).

- When **all** operands are `Known` or existent-opaque `Neg`:
  - Binary operator $\oplus$ computes the exact sound enclosure $\sigma = \sigma_a \oplus \sigma_b$ over all pairs $(x, y) \in \llbracket a \rrbracket \times \llbracket b \rrbracket$.
  - **Singleton Collapse:** If $\sigma$ reduces to a single concrete value $v$ (e.g., `0 * [10, 50] = [0, 0]`, `min(5, [10, 50]) = [5, 5]`, `True | x = {True}`, `[65, 90] >= 18 = {True}`), the expression resolves to `Known(v)`.
  - **Division Guard:** If $0 \in \llbracket b \rrbracket$ during $a / b$, possible-worlds division cannot collapse to `Known(0)` even if $a = 0$; the result remains `Neg` annotated with `possible_zero_division`.
- When **any** operand has a non-existent modality (`INAPPLICABLE` or `CONFIRMED_ABSENT`):
  - No domain realization is assumed; arithmetic and logic propagate `Neg(combined_mod, UNCONSTRAINED, trace)` unless explicitly coalesced via `.coalesce(default, on=...)`.

## 4. Reconciliation (`reconcile`)

Given observations $\{x_1, \dots, x_k\}$ for the same epistemic slot:
1. `UNOBSERVED` acts as the uninformative bottom element when any stronger observation exists.
2. Agreeing `Known(v)` values satisfy and refine existent-opaque `Neg`s iff $v \in \sigma_i$ for all $i$.
3. Disagreeing `Known` values, `Known` vs non-existent (`CONFIRMED_ABSENT` / `INAPPLICABLE`), or `Neg`s with empty domain intersection ($\bigcap \sigma_i = \emptyset$) elevate to `Modality.CONFLICTED` with the convex hull of conflicting values/bounds.
4. Consistent existent-opaque `Neg`s intersect their constraint domains ($\bigcap \sigma_i$), collapsing to `Known(v)` if the intersection becomes a singleton.

## 5. Streaming Aggregations & Bias Detection

For numeric aggregations (`n_sum`, `n_mean`, `n_min`, `n_max`):
- `INAPPLICABLE` and (by default) `CONFIRMED_ABSENT` are excluded from `eligible_count` and reported explicitly.
- Over $k$ observed `Known` values and $m$ existent-opaque `Neg`s with bounds $[l_j, u_j]$ ($N = k + m$):
  - `n_mean` bounds: $\left[\frac{S_{\text{obs}} + \sum l_j}{N}, \frac{S_{\text{obs}} + \sum u_j}{N}\right]$.
  - `bias_detected` is `True` iff the naive null-dropping estimator `observed_value` lies strictly outside `[lo, hi]`.

## 6. IEEE-754 Quiet NaN 51-Bit Storage Layout

`pack_nan(modality, tag)` encodes a 64-bit little-endian quiet NaN:
- Bit `63`: `0` (sign)
- Bits `62..52`: `0x7FF` (NaN exponent)
- Bit `51`: `1` (quiet NaN bit)
- Bits `50..43`: `0x4E` (8-bit magic marker distinguishing NullTrace NaNs from CPU `0/0` NaNs)
- Bits `42..37`: 6-bit `Modality` mask (`1..63`)
- Bits `36..0`: 37-bit unsigned integer tag (`0..137,438,953,471`)
