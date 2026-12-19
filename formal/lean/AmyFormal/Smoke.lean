theorem residue_cases :
    ∀ r : Fin 24,
      r.val % 2 = 0 ∨ r.val % 3 = 0 ∨ (r.val * r.val) % 24 = 1 := by
  decide
