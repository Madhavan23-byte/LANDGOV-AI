# LandGov AI — Module 1 | Phase 5
## Preprocessing Algorithms, Methods & Configuration Profiles

---

## 1. Computer Vision Operations

Phase 5 incorporates seven core OpenCV operations engineered to restore damaged or degraded historical documents without introducing distortion.

### 1.1 Rotation Deskewing with Boundary Expansion

When a document page is scanned with tilt angle $\theta$, naive rotation around the image center crops the corners. LandGov AI calculates an expanded bounding box matrix:

```python
rot_mat = cv2.getRotationMatrix2D(center, -angle, 1.0)
cos_val = abs(rot_mat[0, 0])
sin_val = abs(rot_mat[0, 1])
new_w = int((h * sin_val) + (w * cos_val))
new_h = int((h * cos_val) + (w * sin_val))
rot_mat[0, 2] += (new_w / 2.0) - center[0]
rot_mat[1, 2] += (new_h / 2.0) - center[1]

deskewed = cv2.warpAffine(
    image,
    rot_mat,
    (new_w, new_h),
    flags=cv2.INTER_LANCZOS4,
    borderMode=cv2.BORDER_CONSTANT,
    borderValue=(255, 255, 255),
)
```

- High-quality Lanczos interpolation (`INTER_LANCZOS4`) preserves character stroke sharpness.
- Border mode pads the expanded canvas with pure white ($255$), matching clean document paper.

---

### 1.2 Resolution-Aware Noise Reduction

Noise reduction filters are scaled proportionally to resolution ($\text{scale} = \text{DPI} / 300.0$):

1. **Bilateral Filtering (`cv2.bilateralFilter`)**:
   - Smooths paper grain texture while preserving steep gradient edges corresponding to text ink strokes.
   - Spatial and color sigma parameters ($\sigma_{\text{color}} = 50.0$, $\sigma_{\text{space}} = 50.0 \cdot \text{scale}$).
2. **Fast Non-Local Means (`cv2.fastNlMeansDenoising`)**:
   - Exploits image redundancy by averaging similar patches across the scan.
   - Recommended for high-resolution noisy scans with significant paper fiber artifacts.
3. **Median Filtering (`cv2.medianBlur`)**:
   - Highly effective at suppressing salt-and-pepper noise, scanner dust, and ink speckles.

---

### 1.3 Morphological Background Illumination Correction

Parchment documents frequently exhibit non-uniform illumination due to aging, page curvature, or scanner light falloff.

```python
ksize = max(25, int(41 * (dpi / 300.0))) | 1
kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (ksize, ksize))

# Background estimation via morphological dilation
background = cv2.morphologyEx(gray, cv2.MORPH_DILATE, kernel)
background = cv2.medianBlur(background, 21)

# Division normalization
normalized = np.clip(
    (gray.astype(np.float32) / np.maximum(background, 1).astype(np.float32)) * 255.0,
    0,
    255,
).astype(np.uint8)
```

This divides out low-frequency shading variations while leaving high-frequency text characters intact.

---

### 1.4 Contrast Limited Adaptive Histogram Equalization (CLAHE)

Standard global histogram equalization over-amplifies noise in flat areas. CLAHE operates on localized tiles ($8 \times 8$ grid) and clips local histograms at a user-defined threshold (`clip_limit = 2.0` to `3.5`):

$$s_k = \sum_{j=0}^k \frac{n_j}{N}$$

Faded handwritten ink is elevated from low contrast into crisp, legible strokes.

---

### 1.5 Resolution-Aware Binarization

When binary output is requested for downstream OCR:
1. **Otsu's Global Thresholding**: Minimizes intra-class intensity variance for bimodal text/background distributions.
2. **Adaptive Gaussian Thresholding**: Computes local thresholds over a resolution-scaled sliding window:
   $$\text{block\_size} = \max(11, \text{int}(25 \cdot \text{scale})) \mid 1$$
3. **Sauvola Local Thresholding**: Uses local mean $m(x,y)$ and standard deviation $s(x,y)$ with dynamic range parameter $R = 128.0$:
   $$T(x,y) = m(x,y) \cdot \left(1 + k \cdot \left(\frac{s(x,y)}{R} - 1\right)\right)$$

---

### 1.6 High-Saturation Stamp & Color Preservation

Revenue stamps, seals, and registrar signatures in India use colored inks (red, violet, blue, green):

1. The document is converted to HSV color space.
2. Official stamps are isolated by filtering high saturation ($S > 55$) and moderate brightness ($V > 45$).
3. The stamp mask is dilated by $3 \times 3$ ellipse kernel to cover stroke edges.
4. The enhanced/binarized text layer is generated in grayscale, converted to 3-channel BGR, and original high-saturation stamp pixels are composited directly onto it.

Result: Crisp, pure white background with black enhanced text, accompanied by vivid, unaltered official stamps and seals.

---

## 2. Preprocessing Configuration Profiles

| Profile Name | Degradation Target | Deskew | Denoise | Illum. Flattening | CLAHE Clip | Sharpen | Binarize | Stamp Preserve |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`STANDARD`** | Balanced general records | Yes | Bilateral | Yes | 2.0 | No | No | Auto |
| **`FADED`** | Faint handwritten ink / aged paper | Yes | Bilateral | Yes | 3.5 | Yes (USM) | No | Auto |
| **`NOISY`** | Scanner dust, grain, speckles | Yes | Median | No | 1.8 | No | Morph Open | Auto |
| **`SKEWED`** | Crooked scans ($|\theta| > 2^\circ$) | Yes | None | No | 1.5 | No | No | No |
| **`LOW_CONTRAST`**| Washed out paper / low dynamic range | Yes | Bilateral | Yes | 3.0 | No | No | Auto |
| **`STAMP_PRESERVING`**| Revenue stamps and registrar seals | Yes | Bilateral | Yes | 2.0 | No | No | **Strict Color** |
| **`BINARIZED`** | Pure black & white for OCR | Yes | Bilateral | Yes | 2.0 | No | **Otsu/Adapt** | Auto |
| **`CUSTOM`** | User-defined parameters | Param | Param | Param | Param | Param | Param | Param |
