from iconfonter.cli import build_parser


def test_cli_accepts_parallel_workers_argument() -> None:
    parser = build_parser()
    args = parser.parse_args(["./icons", "--parallel-workers", "0"])

    assert args.parallel_workers == 0
