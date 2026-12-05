#!/usr/bin/env python3
"""
Process time series data from data.csv into separate metric files.

This script is a wrapper around split_metrics.py that:
- Uses data.csv as the input file
- Outputs to the data/sample-data/timeseries directory

Usage:
  python process_data.py
"""

import sys
from pathlib import Path

if __package__:
    from .split_metrics import split_metrics
else:
    from split_metrics import split_metrics

# Get the directory where this script is located
SCRIPT_DIR: Path = Path(__file__).parent.resolve()
PROJECT_ROOT: Path = SCRIPT_DIR.parents[3]

# Define input and output paths
INPUT_FILE: Path = PROJECT_ROOT / "code" / "rca" / "notebooks" / "data.csv"
OUTPUT_DIR: Path = PROJECT_ROOT / "data" / "sample-data" / "timeseries"


def main() -> None:
    print("=" * 60)
    print("Processing time series data")
    print("=" * 60)
    print(f"Input:  {INPUT_FILE}")
    print(f"Output: {OUTPUT_DIR}")
    print()

    # Check if input file exists
    if not INPUT_FILE.exists():
        print(f"Error: Input file not found: {INPUT_FILE}")
        print("Please ensure data.csv exists in code/rca/notebooks/")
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
