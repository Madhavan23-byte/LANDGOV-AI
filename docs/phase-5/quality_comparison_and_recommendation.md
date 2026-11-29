# LandGov AI — Module 1 | Phase 5
## Quality Comparison & Recommendation Engine

---

## 1. Principles of Quality Comparison

A common pitfall in automated document processing is the assumption that image enhancement always improves quality. Overprocessing can:
- Thicken character strokes until loop letters (e.g. `o`, `e`, `8`, or Indic ligatures) fuse solid.
- Erode thin stroke serifs until characters fragment.
- Introduce artificial edge artifacts through over-sharpening.

To mitigate these risks, LandGov AI features a quantitative before-and-after evaluation engine that measures whether processing genuinely enhanced legibility, and issues a deterministic routing recommendation (`USE_ENHANCED` vs `KEEP_ORIGINAL`).

---

## 2. Quantitative Metric Definitions

Both raw decomposed rasters and enhanced rasters are evaluated across five objective dimensions:

```mermaid
flowchart LR
    Raster["Raster Image"] --> LapVar["Sharpness: Laplacian Variance Var(ΔI)"]
    Raster --> StdDev["Contrast: Intensity Std. Dev. σ"]
    Raster --> MeanInt["Brightness: Mean Pixel Intensity μ"]
    Raster --> SkewEval["Orientation: Detected Tilt Angle θ"]
    Raster --> NoiseEst["Noise Metric: Median Residual |I - Median(I)|"]
    
    LapVar --> Evaluator["Evaluation Decision Logic"]
    StdDev --> Evaluator
    MeanInt --> Evaluator
    SkewEval --> Evaluator
    NoiseEst --> Evaluator
    
    Evaluator --> Decision["Recommendation: USE_ENHANCED or KEEP_ORIGINAL"]
```

### Metrics Table

| Metric | Mathematical Formulation | Evaluation Purpose | Healthy Range |
| :--- | :--- | :--- | :---: |
| **Blur / Sharpness** | $\text{Var}(\nabla^2 I) = \frac{1}{N} \sum (\Delta I - \mu_{\Delta I})^2$ | Stroke acuity and edge crispness | $100.0 \dots 3000.0$ |
| **Contrast** | $\sigma = \sqrt{\frac{1}{N} \sum (I - \mu)^2}$ | Dynamic range between text ink and parchment | $35.0 \dots 120.0$ |
| **Brightness** | $\mu = \frac{1}{N} \sum I$ | Overall paper illumination | $180.0 \dots 250.0$ |
| **Skew Angle** | $\theta$ from `minAreaRect(findNonZero(text))` | Rotation deviation from true horizontal | $[-1.0^\circ, +1.0^\circ]$ |
| **Noise Metric** | $\frac{1}{N} \sum |I - \text{median\_filter}(I)|$ | High-frequency paper fiber or sensor noise | $< 3.0$ |

---

## 3. Decision Logic & Recommendation Rules

The recommendation engine scores the net delta between before and after states:

### Positive Scoring Rules (+Points)
1. **Skew Reduction**: If initial skew was $> 1.5^\circ$ and absolute skew post-enhancement decreased, award $+2$ points. If final skew is $\le 1.0^\circ$, award $+1$ point.
2. **Contrast Restoration**: If initial contrast was low ($< 30.0$) and improved into the healthy range ($\ge 35.0$), award $+2$ points.
3. **Noise Suppression**: If noise metric decreased without losing edge sharpness, award $+1$ point.

### Hard Safety Bounds (Automatic `KEEP_ORIGINAL`)
Regardless of score, if any of the following critical failures occur, `is_improved` is set to `False` and recommendation defaults to `KEEP_ORIGINAL`:
- **Contrast Collapse**: After contrast $< 10.0$ (indicates document was washed out or converted to blank canvas).
- **Blur Collapse**: After blur score drops below $40.0$ when input was legible ($\ge 60.0$) (indicates excessive smoothing).
- **Blackout**: After brightness $< 20.0$ (indicates severe thresholding failure).

### Output Determination
- **Score $\ge 2$ and no safety trips**:
  `is_improved = True`, `recommendation = "USE_ENHANCED"`
- **Score $< 2$ or safety trip triggered**:
  `is_improved = False`, `recommendation = "KEEP_ORIGINAL"`

---

## 4. Preservation Invariant

When `recommendation == "KEEP_ORIGINAL"`:
1. The raw decomposed page raster in `storage/decomposed/` remains untouched and available.
2. Downstream OCR (Phase 6) inspects the recommendation field and can route the original decomposed image directly into the OCR recognizer, avoiding degraded recognitions caused by overprocessing.
