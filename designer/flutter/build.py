"""Build local hug studio bundles with a pre-cached Flutter SDK and Pub cache."""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = "hug_studio_flutter"
PUBSPEC = f"""name: {APP}
publish_to: none
environment:
  sdk: ^3.14.0
dependencies:
  flutter:
    sdk: flutter
  material_ui: ^1.1.0
  http: ^1.6.0
dev_dependencies:
  flutter_test:
    sdk: flutter
flutter:
  uses-material-design: true
  assets:
    - fonts/Roboto_LICENSE.txt
  fonts:
    - family: Roboto
      fonts:
        - asset: fonts/Roboto-Regular.ttf
        - asset: fonts/Roboto-Medium.ttf
          weight: 500
        - asset: fonts/Roboto-Bold.ttf
          weight: 700
"""
INDEX = """<!doctype html>
<html lang="en">
<head>
  <base href="$FLUTTER_BASE_HREF">
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>hug studio</title>
</head>
<body><script src="flutter_bootstrap.js" async></script></body>
</html>
"""


def build(project, output, controls, platform):
    binary = shutil.which("flutter")
    if not binary:
        raise SystemExit("Put the pre-cached Flutter SDK on PATH.")
    sdk = Path(binary).resolve().parents[1]
    fonts = sdk / "bin/cache/artifacts/material_fonts"
    # Pub operates offline. Keep any attempted SDK fetch local and fail closed
    # when the selected Flutter target has not already been cached.
    env = dict(
        os.environ,
        CI="true",
        FLUTTER_SUPPRESS_ANALYTICS="true",
        DART_SUPPRESS_ANALYTICS="true",
        FLUTTER_ROOT=str(sdk),
    )
    for key in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        env[key] = "http://127.0.0.1:0"
    env["NO_PROXY"] = env["no_proxy"] = "localhost,127.0.0.1,::1"

    def flutter(*args):
        subprocess.run(
            [binary, "--no-version-check", *args],
            cwd=project,
            env=env,
            check=True,
        )

    flutter("create", "--no-pub", "--platforms=linux,web", f"--project-name={APP}", ".")
    # No demo widgets, starter tests, template dependencies or launcher branding.
    (project / "pubspec.yaml").write_text(PUBSPEC, encoding="utf-8")
    (project / "analysis_options.yaml").unlink(missing_ok=True)
    (project / "test/widget_test.dart").unlink(missing_ok=True)
    shutil.copytree(HERE / "lib", project / "lib", dirs_exist_ok=True)
    shutil.copyfile(controls, project / "lib/controls.dart")
    shutil.copyfile(controls.with_name("pipe.dart"), project / "lib/pipe.dart")
    (project / "fonts").mkdir()
    for font in (
        "Roboto-Regular.ttf",
        "Roboto-Medium.ttf",
        "Roboto-Bold.ttf",
        "Roboto_LICENSE.txt",
    ):
        shutil.copyfile(fonts / font, project / "fonts" / font)
    flutter("pub", "get", "--offline")
    if (HERE / "test").is_dir():
        shutil.copytree(HERE / "test", project / "test", dirs_exist_ok=True)
        if any((project / "test").rglob("*_test.dart")):
            flutter("analyze", "--no-pub", "lib", "test")
            flutter("test", "--no-pub")

    if platform in ("linux", "both"):
        # Leave the GTK application ID and executable name unchanged.
        runner = project / "linux/runner/my_application.cc"
        runner.write_text(
            runner.read_text(encoding="utf-8").replace(
                f'gtk_window_set_title(window, "{APP}");',
                'gtk_window_set_title(window, "hug studio");',
            ),
            encoding="utf-8",
        )
        flutter("build", "linux", "--release", "--no-pub")
        (bundle,) = (project / "build/linux").glob("*/release/bundle")
        shutil.copytree(bundle, output / "linux")
    if platform in ("web", "both"):
        (project / "web/index.html").write_text(INDEX, encoding="utf-8")
        flutter(
            "build",
            "web",
            "--release",
            "--no-pub",
            "--no-web-resources-cdn",
            "--pwa-strategy=none",
            "--csp",
            "--no-wasm-dry-run",
        )
        shutil.copytree(
            project / "build/web",
            output / "web",
            ignore=shutil.ignore_patterns(
                "flutter_service_worker.js", "manifest.json", "icons", "favicon.png"
            ),
        )
    for script in ("launch.py", "web_host.py"):
        if (HERE / script).is_file():
            shutil.copy2(HERE / script, output / script)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", required=True, type=Path, help="New or empty output directory"
    )
    parser.add_argument(
        "--controls", required=True, type=Path, help="Hug's Flutter controls.dart"
    )
    parser.add_argument("--platform", choices=("linux", "web", "both"), default="both")
    args = parser.parse_args()
    if not (HERE / "lib/main.dart").is_file():
        parser.error("The studio lib/main.dart source is missing.")
    if (
        not args.controls.is_file()
        or not args.controls.with_name("pipe.dart").is_file()
    ):
        parser.error(
            "Provide Hug's controls.dart with pipe.dart in the same directory."
        )
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        parser.error("Choose a new or empty --out directory.")
    with tempfile.TemporaryDirectory(prefix="studio-shell-", dir=out.parent) as temp:
        project = Path(temp) / APP
        project.mkdir()
        build(project, out, args.controls.resolve(), args.platform)


if __name__ == "__main__":
    main()
