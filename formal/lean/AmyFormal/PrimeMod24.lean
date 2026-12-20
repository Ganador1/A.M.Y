import Mathlib.Data.Nat.ModEq
import Mathlib.Data.Nat.Prime.Basic
import Mathlib.Tactic.NormNum
import Lean.Elab.Tactic.Omega

/-- Every natural prime greater than three has square congruent to one modulo 24. -/
theorem prime_sq_mod_twenty_four (p : ℕ) (hp : p.Prime) (hgt : 3 < p) :
    p * p % 24 = 1 := by
  have h2 : p % 2 = 1 := (hp.mod_two_eq_one_iff_ne_two).2 (by omega)
  have h3dvd : ¬3 ∣ p := by
    rw [hp.dvd_iff_eq (by norm_num)]
    omega
  have h3 : p % 3 ≠ 0 := by
    simpa [Nat.dvd_iff_mod_eq_zero] using h3dvd
  have hrlt : p % 24 < 24 := Nat.mod_lt p (by norm_num)
  have hr :
      p % 24 = 1 ∨ p % 24 = 5 ∨ p % 24 = 7 ∨ p % 24 = 11 ∨
      p % 24 = 13 ∨ p % 24 = 17 ∨ p % 24 = 19 ∨ p % 24 = 23 := by
    omega
  have hmod := (Nat.mod_modEq p 24).mul (Nat.mod_modEq p 24)
  rcases hr with h | h | h | h | h | h | h | h <;>
    rw [h] at hmod <;>
    norm_num [Nat.ModEq] at hmod <;>
    exact hmod.symm
