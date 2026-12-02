#!/usr/bin/env python3
"""
Process time series data from data.csv into separate metric files.

This script is a wrapper around split_metrics.py that:
- Uses data.csv as the input file
- Outputs to the sample-data/timeseries directory

Usage:
  python process_data.py
"""

import sys
import os
from pathlib import Path

# Get the directory where this script is located
SCRIPT_DIR = Path(__file__).parent.resolve()
PROJECT_ROOT = SCRIPT_DIR.parent

# Define input and output paths
INPUT_FILE = SCRIPT_DIR / "notebooks" / "data.csv"
OUTPUT_DIR = PROJECT_ROOT / "sample-data" / "timeseries"

# Import and run split_metrics
sys.path.insert(0, str(SCRIPT_DIR))
from split_metrics import split_metrics


def main():
    print("=" * 60)
    print("Processing time series data")
    print("=" * 60)
    print(f"Input:  {INPUT_FILE}")
    print(f"Output: {OUTPUT_DIR}")
    print()

    # Check if input file exists
    if not INPUT_FILE.exists():
        print(f"Error: Input file not found: {INPUT_FILE}")
        print("Please ensure data.csv exists in code/notebooks/")
        sys.exit(1)

    # Create output directory if it doesn't exist
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Run the split_metrics function
    split_metrics(str(INPUT_FILE), str(OUTPUT_DIR))

    print()
    print("=" * 60)
    print("Processing complete!")
    print("=" * 60)


if __name__ == '__main__':
    main()
