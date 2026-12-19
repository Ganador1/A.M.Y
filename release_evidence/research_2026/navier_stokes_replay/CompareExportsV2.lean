/-
Direct data-only adapter to the pinned Comparator library.
Kernel replay and quotient post-check follow Comparator/Main.lean,
Copyright (c) 2025 Lean FRO, LLC., Apache 2.0, Henrik Böving.
This adapter does not provide Landrun isolation or rebuild the solution.
-/
import Lean
import Comparator
import Export.Parse

structure CheckConfig where
  theorem_names : Array String
  permitted_axioms : Array String
  primitive_targets : Array String
  deriving Lean.FromJson

def readExport (path : System.FilePath) : IO Export.ExportedEnv := do
  let handle ← IO.FS.Handle.mk path .read
  Export.parseStream (IO.FS.Stream.ofHandle handle)

def main (args : List String) : IO Unit := do
  let [configPath, challengePath, solutionPath] := args
    | throw <| IO.userError "Expected config, challenge export, solution export"
  let json ← IO.ofExcept <| Lean.Json.parse (← IO.FS.readFile configPath)
  let config : CheckConfig ← IO.ofExcept <| Lean.fromJson? json
  if config.theorem_names.isEmpty then
    throw <| IO.userError "Empty theorem selection is not a verification"
  let theorems := config.theorem_names.map String.toName
  let axioms := config.permitted_axioms.map String.toName
  let primitive := config.primitive_targets.map String.toName
  IO.println "Reading retained exports"
  (← IO.getStdout).flush
  let challenge ← readExport challengePath
  let solution ← readExport solutionPath
  IO.ofExcept <| Comparator.compareAt challenge solution (theorems ++ axioms) #[] primitive
  IO.println "Comparator: target statements and referenced definitions match"
  (← IO.getStdout).flush
  IO.ofExcept <| Comparator.checkAxioms solution theorems #[] axioms
  IO.println "Comparator: theorem axiom dependencies permitted"
  (← IO.getStdout).flush
  let env ← Lean.mkEmptyEnvironment
  let origConstMap := solution.constMap
  let quotientParts := [`Quot.mk, `Quot.lift, `Quot.ind]
  let kernelConstMap := quotientParts.foldl (init := origConstMap) (·.erase ·)
  let kernelEnv ← env.toKernelEnv.replay kernelConstMap
  for name in `Quot :: quotientParts do
    if let some original := origConstMap[name]? then
      let some checked := kernelEnv.find? name
        | throw <| IO.userError s!"Missing quotient constant: {name}"
      if original != checked then
        throw <| IO.userError s!"Quotient constant mismatch: {name}"
  IO.println "Lean kernel: exported declarations replayed; quotient post-check passed"
  IO.println <| Lean.Json.compress <| Lean.toJson
    ("verified", config.theorem_names, config.permitted_axioms)
