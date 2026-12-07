"""PyCharm entry point: overlay, ROI editor, VisionWorker and health supervision."""
import sys


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if "--diagnostic-report" in args:
        from diagnostic_report import main as diagnostic_main
        return diagnostic_main(args)
    if "--tls-check" in args:
        from self_check import main as self_check_main
        return self_check_main(args)
    if "--self-check" in args:
        from self_check import main as self_check_main
        return self_check_main(args)
    if "--release-check" in args:
        from release_checks import main as check_main
        return check_main(args)
    from ui.overlay import main as overlay_main
    return overlay_main(["--with-vision", *args])

if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    raise SystemExit(main())
