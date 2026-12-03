"""Manual loopback client. No Google credentials or automatic submission retries."""
import argparse
import time
from pathlib import Path
from uuid import UUID

import httpx2

from .limits import MAX_PHOTO
from .photos import prepare_photo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", type=UUID, required=True)
    parser.add_argument("--photo", type=Path)
    parser.add_argument("--product")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--resume", action="store_true", help="GET only")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output file")
    endpoint = "/api/ai/tryon"
    job = f"{endpoint}/{args.id}"
    with httpx2.Client(base_url="http://127.0.0.1:8000", trust_env=False, timeout=20) as client:
        if not args.resume:
            if not args.product or not args.photo or args.photo.stat().st_size > MAX_PHOTO:
                parser.error("Specify --product and --photo (JPEG/PNG/WebP <= 2 MiB, <= 1600 px)")
            photo = prepare_photo(args.photo.read_bytes())
            print(f"ID {args.id}. One paid 1K generation. Image alone $0.0336; input and thinking extra.")
            if input("Type PAY ONCE to submit: ").strip() != "PAY ONCE":
                return
            response = client.post(endpoint, data={"request_id":str(args.id),"product_id":args.product},
                                   files={"photo":("photo.jpg",photo,"image/jpeg")})
            if response.status_code not in (200,202):
                raise SystemExit(f"{response.status_code}: {response.json().get('detail')}")
        for _ in range(110):
            response = client.get(job)
            response.raise_for_status()
            status = response.json()
            if status["warning_80_percent"]:
                print("Local generation limit at or above 80%.")
            if status["state"] == "completed":
                image = client.get(job+"/image")
                image.raise_for_status()
                with args.out.open("xb") as output:
                    output.write(image.content)
                print(args.out)
                return
            if status["state"] not in ("queued","processing"):
                raise SystemExit(f"{status['state']}: {status['error']}; no resubmission")
            time.sleep(2)
        raise SystemExit("Use --resume with the same ID. No further POST was made.")


if __name__ == "__main__":
    main()
