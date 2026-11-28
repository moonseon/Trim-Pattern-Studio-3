"""Command line: python run_cli.py model.stp [output_folder]  (uses the automatic suggestions)."""
import sys
from trimcore import analyze, generate
if __name__ == "__main__":
    step = sys.argv[1]; out = sys.argv[2] if len(sys.argv) > 2 else "output"
    a = analyze(step)
    r = generate(a, out, progress=lambda p, m: print(f"  [{p:3d}%] {m}"))
    print("\nOutput folder:", r["out"])
