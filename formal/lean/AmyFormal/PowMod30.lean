import Mathlib.Data.Nat.ModEq
import Mathlib.Tactic.IntervalCases
import Mathlib.Tactic.NormNum

/-- Every natural number has fifth power congruent to itself modulo 30. -/
theorem pow_five_mod_thirty (n : ℕ) : n ^ 5 % 30 = n % 30 := by
  have hrlt : n % 30 < 30 := Nat.mod_lt n (by norm_num)
  have hmod := (Nat.mod_modEq n 30).pow 5
  interval_cases h : n % 30 <;>
    norm_num [Nat.ModEq] at hmod ⊢ <;>
    exact hmod.symm
