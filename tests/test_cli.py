from iconfonter.cli import build_parser


def test_cli_parallel_workers_defaults_to_auto() -> None:
    parser = build_parser()
    args = parser.parse_args(["./icons"])

    assert args.parallel_workers == 0
    assert args.font_container == "ttf"


def test_cli_accepts_parallel_workers_argument() -> None:
    parser = build_parser()
    args = parser.parse_args(["./icons", "--parallel-workers", "0"])

    assert args.parallel_workers == 0


def test_cli_accepts_font_container_argument() -> None:
    parser = build_parser()
    args = parser.parse_args(["./icons", "--font-container", "ttc"])

    assert args.font_container == "ttc"
