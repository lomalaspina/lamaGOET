# Guarded CRYSTAL23 restart contracts

These pure-Python contracts are used by `lamagoet_tools.crystal_restart`.
They describe an ordinary input, its effective source geometry and a matched
wavefunction/reducible-density pair. They do not read GRED/KRED, rotate basis
functions, permute binary matrices, or change a refinement target.

Production eligibility is deliberately narrower than the parsers: an exact
Natrolite cell/basis/PBE0/settings fingerprint and known two-rank Linux runtime
are required by the adapter. Identical ordered labels and unchanged site
stabilizers are checked independently. A 0.25 Angstrom maximum input shift is
only an outer tested envelope, not a convergence or correctness certificate.
The larger LM case within that envelope failed CRYSTAL's initial mapping.

Two successive small GUESSYMP updates passed matched energy, charge,
density and precise-factor checks. Each took three SCF iterations versus eleven
for its reference SCF started from scratch. FIXINDEX is not enabled: the larger converged FIXINDEX
test failed the scientific comparison. Retained local scientific evidence is
separate from the portable no-SCF transaction tests in
`Tests/test_guessymp_transactions.py`.

Only the exact pre-SCF PGGP missing-vector refusal permits a fresh SCF from scratch. The
adapter first saves failure evidence and restores the original input; it never
accepts that attempt as converged. Changed inputs, pairs, contexts or unexplained
errors fail closed. No proprietary executable or vendor launcher is distributed.
The known vendor staging typo is adapted only after exact installed-file hashes
match, into a job-local copy, never by editing the installation.
