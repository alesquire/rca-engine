#!/usr/bin/env python3
"""
Download data.csv for RCAEval notebooks.
Uses the system trust store. Set SSL_CERT_FILE to a corporate CA bundle when needed.

Usage:
    python download_data.py [output_path]
    
Default output_path: ./data.csv
"""

import sys
import ssl
import urllib.request
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory

DATA_URL = "https://github.com/phamquiluan/baro/releases/download/0.0.4/simple_data.csv"

def download_with_progress(url: str, dest: Path) -> bool:
    """Download file with progress indicator."""
    print(f"Downloading from: {url}")
    print(f"Destination: {dest}")
    try:
        context: ssl.SSLContext = ssl.create_default_context()
        request: urllib.request.Request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with TemporaryDirectory(dir=dest.parent) as temp_dir:
            partial: Path = Path(temp_dir) / dest.name
            with urllib.request.urlopen(request, context=context, timeout=30) as response, partial.open("wb") as output:
                total_size: int = int(response.getheader("Content-Length", 0))
                downloaded: int = 0
                while buffer := response.read(8192):
                    output.write(buffer)
                    downloaded += len(buffer)
                    if total_size > 0:
                        progress: float = (downloaded / total_size) * 100
                        print(f"\rProgress: {progress:5.1f}%", end="")
            if total_size > 0 and downloaded != total_size:
                raise OSError(f"Incomplete download ({downloaded} of {total_size} bytes)")
            partial.replace(dest)
    except (HTTPException, OSError, ValueError) as e:
        print(f"Error downloading: {e}")
        print(f"Download manually from {url}, or configure the trusted CA via SSL_CERT_FILE.")
        return False

    print("\rProgress: 100.0%")
    print(f"Downloaded {downloaded} bytes")
    return True

def main() -> int:
    output_path: Path = Path(sys.argv[1] if len(sys.argv) > 1 else "data.csv")
    
    if output_path.exists():
        print(f"File already exists: {output_path}")
        print("Remove it first if you want to re-download:")
        print(f"  rm {output_path}")
        return 0
    
    # Create parent directories if needed
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    success: bool = download_with_progress(DATA_URL, output_path)
    
    if success:
        print(f"\n[OK] Data downloaded to: {output_path.absolute()}")
        print("\nYou can now run the notebooks.")
        return 0
    else:
        return 1

if __name__ == "__main__":
    sys.exit(main())
