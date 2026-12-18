"""Strict photo-of-photo gate: fail-open / env-gated / positive-fail only."""

from __future__ import annotations

import os

import pytest

from additional_asset.core import config
from additional_asset.integration import RECAPTURE_MESSAGE, to_integration_response
from additional_asset.integration import SERVICE_ADDITIONAL, SERVICE_VALIDATION
from additional_asset.services.recapture_check import (
    RecaptureFinding,
    apply_recapture_strict,
    cues_strong_enough,
    recapture_evidence,
    start_recapture_if_enabled,
)


def test_config_defaults_off(monkeypatch):
    monkeypatch.delenv("RECAPTURE_DETECTION_ENABLED", raising=False)
    monkeypatch.delenv("RECAPTURE_ENFORCE", raising=False)
    monkeypatch.delenv("RECAPTURE_MIN_CONFIDENCE", raising=False)
    assert config.recapture_detection_enabled() is False
    assert config.recapture_enforce() is False
    assert config.recapture_min_confidence() == pytest.approx(0.95)


def test_config_azure_switches(monkeypatch):
    monkeypatch.setenv("RECAPTURE_DETECTION_ENABLED", "true")
    monkeypatch.setenv("RECAPTURE_ENFORCE", "1")
    monkeypatch.setenv("RECAPTURE_MIN_CONFIDENCE", "0.9")
    assert config.recapture_detection_enabled() is True
    assert config.recapture_enforce() is True
    assert config.recapture_min_confidence() == pytest.approx(0.9)


def test_start_skipped_when_disabled(monkeypatch):
    monkeypatch.setenv("RECAPTURE_DETECTION_ENABLED", "false")
    assert start_recapture_if_enabled("model", asset_b64="abc", barcode_b64=None) is None


def test_cues_strong_enough():
    assert cues_strong_enough(("screen_bezel",)) is True
    assert cues_strong_enough(("moire_pixel_grid", "screen_glow")) is True
    assert cues_strong_enough(("moire_pixel_grid",)) is False
    assert cues_strong_enough(()) is False


def test_evidence_fail_open_low_confidence():
    findings = {
        "asset": RecaptureFinding(
            recaptured=True,
            cues=("screen_bezel",),
            confidence=0.5,
            reason="maybe",
        )
    }
    assert recapture_evidence(findings, min_confidence=0.95) is None


def test_evidence_fail_open_weak_cues():
    findings = {
        "asset": RecaptureFinding(
            recaptured=True,
            cues=("moire_pixel_grid",),
            confidence=0.99,
            reason="grid",
        )
    }
    assert recapture_evidence(findings, min_confidence=0.95) is None


def test_evidence_positive_fail():
    findings = {
        "asset": RecaptureFinding(
            recaptured=True,
            cues=("screen_bezel", "device_ui"),
            confidence=0.97,
            reason="phone screen",
        )
    }
    cues = recapture_evidence(findings, min_confidence=0.95)
    assert cues == ("screen_bezel", "device_ui")


def test_apply_enforce_false_log_only():
    output = {"imageReadability": "Y", "detectedAsset": "Chair"}
    findings = {
        "asset": RecaptureFinding(
            recaptured=True,
            cues=("held_in_hand",),
            confidence=0.99,
            reason="hand holding phone",
        )
    }
    assert (
        apply_recapture_strict(
            output, findings, enforce=False, min_confidence=0.95, request_id="t"
        )
        is False
    )
    assert output["imageReadability"] == "Y"
    assert "_recaptured" not in output
    assert "_recapture" in output


def test_apply_enforce_true_sets_e():
    output = {"imageReadability": "Y", "detectedAsset": "Chair"}
    findings = {
        "asset": RecaptureFinding(
            recaptured=True,
            cues=("picture_in_scene",),
            confidence=0.99,
            reason="photo on desk",
        )
    }
    assert (
        apply_recapture_strict(
            output, findings, enforce=True, min_confidence=0.95, request_id="t"
        )
        is True
    )
    assert output["imageReadability"] == "E"
    assert output["_recaptured"] == ["picture_in_scene"]


def test_apply_empty_findings_no_fail():
    output = {"imageReadability": "Y"}
    assert apply_recapture_strict(output, {}, enforce=True, min_confidence=0.95) is False
    assert apply_recapture_strict(output, None, enforce=True, min_confidence=0.95) is False
    assert output["imageReadability"] == "Y"


def test_msg_recapture_vcr():
    body = to_integration_response(
        SERVICE_VALIDATION,
        {
            "DetectedAsset": "Dell monitor",
            "ImageAnalysis": "A monitor on a phone screen.",
            "ImageReadability": "E",
            "_Recaptured": ["screen_bezel"],
            "_MsgAssetSideCheck": True,
        },
        http_status=200,
    )
    assert body["msg"] == RECAPTURE_MESSAGE
    assert "Asset is not visible" not in (body["msg"] or "")


def test_msg_recapture_aa():
    body = to_integration_response(
        SERVICE_ADDITIONAL,
        {
            "AssetName": "Chair",
            "ImageAnalysis": "Chair shown on a laptop.",
            "ImageReadability": "E",
            "_Recaptured": ["device_ui"],
        },
        http_status=200,
    )
    assert body["msg"] == RECAPTURE_MESSAGE
