"""KYC layer: document completeness, field validation and multi-document applications.

Sits on top of the image-quality pipeline (app/pipeline.py), never inside it:

    image -> [quality gate: blur, glare, boundary, OCR ...]   (existing)
          -> identify -> extract fields -> validate fields  (per document)
          -> workflow requirements + cross-document checks (per application)

Document types and workflows are JSON configuration (config/), so adding a
document type does not touch the OCR or decision code.
"""
