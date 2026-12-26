# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Tests for the example images and the rules, run on Linux and Windows

### Fixed

- `finetune.py` no longer stops on Windows when its output is redirected to a file

## [1.0.0] - 2026-12-26

### Added

- Trained model in ONNX format with class names and thresholds
- Python module and command line tool
- Browser example with ONNX Runtime Web
- Six labelled example images
- Fine-tuning script for your own images
- Evaluation results, README and model card
