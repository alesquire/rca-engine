#!/usr/bin/env python3
"""
Download data.csv for RCAEval notebooks.
Handles corporate SSL proxy environments.

Usage:
    python download_data.py [output_path]
    
Default output_path: ./data.csv
"""

import sys
import ssl
import urllib.request
from pathlib import Path

# Disable SSL verification for corporate networks
ssl_context = ssl.create_default_context()
ssl_context.check_hostname = False
ssl_context.verify_mode = ssl.CERT_NONE

DATA_URL = "https://github.com/phamquiluan/baro/releases/download/0.0.4/simple_data.csv"

def download_with_progress(url, dest):
    """Download file with progress indicator."""
    print(f"Downloading from: {url}")
    print(f"Destination: {dest}")
    
    try:
        # Try with custom SSL context first
        request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(request, context=ssl_context) as response:
            total_size = int(response.getheader('Content-Length', 0))
            block_size = 8192
            downloaded = 0
            
            with open(dest, 'wb') as f:
                while True:
                    buffer = response.read(block_size)
                    if not buffer:
                        break
                    f.write(buffer)
                    downloaded += len(buffer)
                    
                    if total_size > 0:
                        progress = (downloaded / total_size) * 100
                        print(f"\rProgress: {progress:5.1f}%", end='')
            
            print(f"\rProgress: 100.0%")
            print(f"Downloaded {downloaded} bytes")
            
    except Exception as e:
        print(f"Error downloading: {e}")
        print("\nAlternative: Download manually from:")
        print(f"  {url}")
        print("\nOr try with pip:")
        print("  pip install requests urllib3")
        print("  python -c \"import requests; r=requests.get('" + url + "', verify=False); open('data.csv','wb').write(r.content)\"")
        return False
    
    return True

def main():
    output_path = sys.argv[1] if len(sys.argv) > 1 else "data.csv"
    output_path = Path(output_path)
    
    if output_path.exists():
        print(f"File already exists: {output_path}")
        print("Remove it first if you want to re-download:")
        print(f"  rm {output_path}")
        return 0
    
    # Create parent directories if needed
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    success = download_with_progress(DATA_URL, output_path)
    
    if success:
        print(f"\n[OK] Data downloaded to: {output_path.absolute()}")
        print("\nYou can now run the notebooks.")
        return 0
    else:
        return 1

if __name__ == "__main__":
    sys.exit(main())
