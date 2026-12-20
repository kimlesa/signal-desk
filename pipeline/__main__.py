import argparse
import sys
import uuid

from pipeline import steps


def main():
    parser = argparse.ArgumentParser(description="Signal Desk release pipeline")
    parser.add_argument("step", choices=["run", "prepare", "evaluate", "validate",
                                        "publish", "rollback"])
    parser.add_argument("--variant", choices=["baseline", "candidate", "degraded"],
                        default="candidate")
    parser.add_argument("--run-key", default=None)
    args = parser.parse_args()
    key = args.run_key or f"{args.variant}-{uuid.uuid4().hex[:8]}"
    if args.step != "run" and not args.run_key:
        parser.error("--run-key is required for individual steps")
    try:
        if args.step == "run":
            steps.prepare(key, args.variant)
            for name in ["evaluate", "validate", "publish"]:
                getattr(steps, name)(key)
        elif args.step == "prepare":
            steps.prepare(key, args.variant)
        else:
            getattr(steps, args.step)(key)
    except (ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
