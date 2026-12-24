import argparse
import json
import sys

import httpx

from .api_client import AgentApiClient
from .config import AgentConfig, AgentConfigurationError
from .token_provider import TokenAcquisitionError, TokenProvider


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m agent_service",
        description="Confidential AI agent client using OAuth 2.0 Client Credentials.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    get_parser = subparsers.add_parser(
        "get", help="Call a backend path with a machine access token"
    )
    get_parser.add_argument(
        "path", help="Backend path, for example /api/agent/identity"
    )
    get_parser.add_argument(
        "--expect-status",
        type=int,
        default=200,
        help="Expected HTTP status code (default: 200)",
    )
    probe_parser = subparsers.add_parser(
        "probe-wallet",
        help="Call the wallet resource with a machine token but no delegated user token",
    )
    probe_parser.add_argument(
        "--expect-status",
        type=int,
        default=401,
        help="Expected HTTP status code (default: 401)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = AgentConfig.from_env()
    except AgentConfigurationError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    with httpx.Client(timeout=config.timeout_seconds) as http_client:
        tokens = TokenProvider(
            token_url=config.token_url,
            client_id=config.client_id,
            client_secret=config.client_secret,
            http_client=http_client,
        )
        api = AgentApiClient(
            api_url=(
                config.wallet_resource_url
                if args.command == "probe-wallet"
                else config.api_url
            ),
            tokens=tokens,
            http_client=http_client,
        )
        try:
            if args.command == "probe-wallet":
                result = api.post(
                    "/api/wallet/balance",
                    payload={
                        "task_id": "probe-without-delegated-token",
                        "wallet_id": "wallet-probe-main",
                        "operation": "get_wallet_balance",
                    },
                )
            else:
                result = api.get(args.path)
        except TokenAcquisitionError as exc:
            print(f"Authentication error: {exc}", file=sys.stderr)
            return 3
        except (RuntimeError, ValueError) as exc:
            print(f"Request error: {exc}", file=sys.stderr)
            return 4
    print(f"HTTP {result.status_code}")
    if isinstance(result.body, (dict, list)):
        print(json.dumps(result.body, indent=2))
    else:
        print(result.body)
    print(f"Machine token acquisitions: {tokens.acquisitions}", file=sys.stderr)
    if result.status_code != args.expect_status:
        print(
            f"Expected HTTP {args.expect_status}, received HTTP {result.status_code}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
