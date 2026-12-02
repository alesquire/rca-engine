#!/usr/bin/env python3
"""
Split a multi-metric CSV file into separate files per metric.

Each output file contains:
  - Header: time,value
  - Two columns: time (from first column of input) and the metric value

Usage:
  python split_metrics.py <input_csv> [output_dir]

Arguments:
  input_csv   - Path to the input CSV file (first column: time, rest: metrics)
  output_dir  - Optional. Directory to save output files (default: same as input file)
"""

import sys
import os
import csv
from pathlib import Path


def split_metrics(input_path: str, output_dir: str = None) -> None:
    """
    Split a multi-metric CSV file into separate files per metric.

    Args:
        input_path: Path to the input CSV file
        output_dir: Directory to save output files (default: same directory as input)
    """
    input_path = Path(input_path).resolve()

    if not input_path.exists():
        print(f"Error: Input file not found: {input_path}")
        sys.exit(1)

    # Determine output directory
    if output_dir is None:
        output_dir = input_path.parent
    else:
        output_dir = Path(output_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Input file: {input_path}")
    print(f"Output directory: {output_dir}")

    # Read input file
    with open(input_path, 'r', encoding='utf-8', newline='') as infile:
        reader = csv.reader(infile)
        headers = next(reader)  # First row: column names

        if len(headers) < 2:
            print("Error: Input file must have at least 2 columns (time + 1 metric)")
            sys.exit(1)

        time_col = headers[0]
        metric_cols = headers[1:]

        print(f"Time column: {time_col}")
        print(f"Metric columns: {len(metric_cols)}")

        # Create output file handles
        output_files = {}
        output_writers = {}

        try:
            for metric_name in metric_cols:
                output_file = output_dir / f"{metric_name}.csv"
                output_files[metric_name] = open(output_file, 'w', encoding='utf-8', newline='')
                writer = csv.writer(output_files[metric_name])
                writer.writerow(['time', 'value'])
                output_writers[metric_name] = writer
                print(f"  Created: {output_file.name}")

            # Process data rows
            row_count = 0
            for row in reader:
                if len(row) != len(headers):
                    print(f"Warning: Skipping row {row_count + 2} with incorrect column count")
                    continue

                time_value = row[0]
                for i, metric_name in enumerate(metric_cols, start=1):
                    output_writers[metric_name].writerow([time_value, row[i]])

                row_count += 1

            print(f"\nProcessed {row_count} data rows")
            print(f"Created {len(metric_cols)} output files")

        finally:
            # Close all output files
            for f in output_files.values():
                f.close()


def main():
    if len(sys.argv) < 2:
        print("Usage: python split_metrics.py <input_csv> [output_dir]")
        print("\nArguments:")
        print("  input_csv   - Path to the input CSV file")
        print("  output_dir  - Optional. Output directory (default: same as input file)")
        sys.exit(1)

    input_path = sys.argv[1]
    output_dir = sys.argv[2] if len(sys.argv) > 2 else None

    split_metrics(input_path, output_dir)


if __name__ == '__main__':
    main()
