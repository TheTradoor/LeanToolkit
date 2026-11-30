#!/usr/bin/env python3
"""Run the focused scratch allocation regression in an existing upstream checkout."""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkout', required=True, type=Path)
    args = parser.parse_args()
    test = ROOT / 'contributions/scratch-reservation-tests/ScratchReservation.lean'
    subprocess.run(['lake', 'build', 'LeanSVM'], cwd=args.checkout, check=True)
    subprocess.run(['lake', 'env', 'lean', '--run', str(test)], cwd=args.checkout, check=True)
