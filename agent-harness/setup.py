#!/usr/bin/env python3
from pathlib import Path
from setuptools import find_namespace_packages, setup

README = Path(__file__).parent / "README.md"

setup(
    name="cli-anything-muse",
    version="0.1.0",
    description="CLI harness for Meta's Muse agent (muse.ai), driven through a real browser session",
    long_description=README.read_text(encoding="utf-8") if README.exists() else "",
    long_description_content_type="text/markdown",
    license="MIT",
    packages=find_namespace_packages(include=["cli_anything.*"]),
    python_requires=">=3.10",
    install_requires=["click>=8.1,<9.0", "playwright>=1.45,<2.0", "prompt_toolkit>=3.0"],
    extras_require={"dev": ["pytest>=7"]},
    entry_points={"console_scripts": ["cli-anything-muse=cli_anything.muse.muse_cli:main"]},
    package_data={"cli_anything.muse": ["skills/*.md", "tests/*.html", "tests/*.md"]},
    include_package_data=True,
    zip_safe=False,
    keywords="cli muse meta ai-agent browser-automation orca claude-code",
)
