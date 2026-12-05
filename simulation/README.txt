Recovery Verification Testing (VRT) - simulation files for Phase 2

recovery_test.py  The test runner (needs Linux, Python 3 and rsync).
                  Writes generated datasets and backups under --workdir and writes
                  the CSV to the path supplied with --out (default: results.csv).
results.csv       The 120 runs used in the Phase 2 document (Tables 6 and 7, Figures 7 and 8).
new_results.csv   The 16 runs from the separate small-dataset verification experiment.
run_log.txt       The console output of that run.
analyze.py        Builds the summary numbers and Figures 7 and 8 from results.csv
                  (reads results.csv next to analyze.py; writes summary.json and both figures there).

To reproduce on your own VM:  sudo apt install rsync python3-matplotlib

Run from the simulation directory:
  python3 recovery_test.py --workdir ./rrt_work --sizes small --runs 2 --out ./rrt_work/verification_results.csv
  python3 analyze.py
The analysis uses the original results.csv; new_results.csv is a separate verification run.
Do not commit rrt_work/ (generated datasets and backups).
